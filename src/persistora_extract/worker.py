"""Durable background job execution.

Jobs live in the ``extractions`` table, so they survive restarts. Worker threads claim
queued jobs with an atomic conditional UPDATE (safe for several workers and for SQLite and
PostgreSQL). In ``process`` isolation mode (default) every job runs in a fresh child process
that can be killed on timeout or cancellation, which also contains parser crashes and
memory blow-ups caused by hostile documents.
"""

from __future__ import annotations

import logging
import multiprocessing as mp
import os
import socket
import threading
import time
import traceback
from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.orm import sessionmaker

from .config import Settings
from .db import Document, ExportRecord, Extraction, as_utc, utcnow
from .errors import Cancelled, PersistoraError, ProcessingTimeout
from .metrics import EXTRACTION_DURATION, EXTRACTIONS_TOTAL
from .pipeline import ExtractionSpec, run_extraction
from .security.redact import redact
from .storage import LocalStorage, Storage, document_key, document_prefix

log = logging.getLogger(__name__)

PREVIEW_MAX_PAGES = 20
PREVIEW_DPI = 110
RETRYABLE_CODES = {"provider_error", "worker_crashed", "internal_error"}


def settings_payload(settings: Settings) -> dict[str, Any]:
    """Serialise settings for a child process, including secret values."""
    out: dict[str, Any] = {}
    for name in Settings.model_fields:
        value = getattr(settings, name)
        if hasattr(value, "get_secret_value"):
            value = value.get_secret_value()
        elif hasattr(value, "__fspath__"):
            value = os.fspath(value)
        out[name] = value
    return out


def _apply_child_limits(memory_mb: int) -> None:
    if memory_mb <= 0:
        return
    try:
        import resource  # POSIX only

        limit = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    except (ImportError, ValueError, OSError):  # pragma: no cover - platform dependent
        pass


def render_previews(data: bytes, file_type: str, max_pixels: int) -> list[bytes]:
    if file_type == "pdf":
        import pypdfium2 as pdfium

        from .parsers.pdf import render_page_png

        pdf = pdfium.PdfDocument(data)
        n = min(len(pdf), PREVIEW_MAX_PAGES)
        pdf.close()
        return [render_page_png(data, i + 1, PREVIEW_DPI, max_pixels) for i in range(n)]
    if file_type in ("png", "jpeg"):
        from .parsers.image import image_to_png

        return [image_to_png(data, max_pixels)]
    return []


def execute_job(
    data: bytes, filename: str, file_type: str, spec_dict: dict, settings: Settings, progress, cancel_check
):
    spec = ExtractionSpec.from_dict(spec_dict)
    result = run_extraction(data, filename, spec, settings, progress=progress, cancel_check=cancel_check)
    previews: list[bytes] = []
    try:
        progress("rendering_previews")
        previews = render_previews(data, file_type, min(settings.max_image_pixels, 20_000_000))
    except Exception as exc:  # previews are best effort
        result["warnings"].append(f"Preview rendering failed: {type(exc).__name__}")
    return result, previews


def _child_main(
    conn, data: bytes, filename: str, file_type: str, spec_dict: dict, settings_dict: dict, memory_mb: int
) -> None:
    _apply_child_limits(memory_mb)
    try:
        settings = Settings(**settings_dict)
        result, previews = execute_job(
            data,
            filename,
            file_type,
            spec_dict,
            settings,
            lambda stage: conn.send(("progress", stage)),
            lambda: None,
        )
        conn.send(("result", result, previews))
    except PersistoraError as exc:
        conn.send(("error", {"code": exc.code, "message": exc.message, "retryable": exc.retryable}))
    except MemoryError:
        conn.send(
            (
                "error",
                {
                    "code": "limit_exceeded",
                    "message": "Processing exceeded the memory limit",
                    "retryable": False,
                },
            )
        )
    except Exception as exc:  # pragma: no cover - unexpected crash path
        conn.send(
            (
                "error",
                {
                    "code": "internal_error",
                    "message": f"{type(exc).__name__}: {exc}"[:500],
                    "retryable": True,
                },
            )
        )
    finally:
        conn.close()


class JobWorker:
    def __init__(self, settings: Settings, session_factory: sessionmaker, storage: Storage | None = None):
        self.settings = settings
        self.Session = session_factory
        self.storage = storage or LocalStorage(settings.data_dir / "files")
        self.worker_id = f"{socket.gethostname()[:40]}-{os.getpid()}"
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._job_threads: list[threading.Thread] = []
        self._maintenance: threading.Thread | None = None
        self._beats: dict[str, float] = {}  # job thread name -> last time its loop came round
        self.last_tick = time.monotonic()

    # -- lifecycle --------------------------------------------------------------------------
    def start(self) -> None:
        self.recover_stale_jobs()
        for i in range(max(1, self.settings.worker_threads)):
            t = threading.Thread(target=self._loop, name=f"persistora-worker-{i}", daemon=True)
            self._beats[t.name] = time.monotonic()
            t.start()
            self._threads.append(t)
            self._job_threads.append(t)
        m = threading.Thread(target=self._maintenance_loop, name="persistora-maintenance", daemon=True)
        m.start()
        self._threads.append(m)
        self._maintenance = m

    def stop(self, timeout: float = 10) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout)
        self._threads.clear()
        self._job_threads.clear()
        self._maintenance = None

    @property
    def stall_after_seconds(self) -> float:
        """A job thread that has not come round its loop for this long is stuck: no job runs
        longer than the job timeout, and an idle thread comes round every poll interval."""
        return self.settings.job_timeout_seconds + 60 + self.settings.poll_interval_seconds

    def health(self) -> dict[str, Any]:
        """What readiness reports: job threads started, alive and stuck, and the maintenance thread."""
        now = time.monotonic()
        alive = [t for t in self._job_threads if t.is_alive()]
        stalled = [t for t in alive if now - self._beats.get(t.name, now) > self.stall_after_seconds]
        return {
            "job_threads": len(self._job_threads),
            "job_threads_alive": len(alive),
            "job_threads_stalled": len(stalled),
            "maintenance": bool(self._maintenance is not None and self._maintenance.is_alive()),
        }

    @property
    def alive(self) -> bool:
        """Every job thread is alive and not stuck, and maintenance runs. A worker whose job
        threads died while the maintenance thread lives on processes nothing: not alive."""
        h = self.health()
        return (
            h["job_threads"] > 0
            and h["job_threads_alive"] == h["job_threads"]
            and not h["job_threads_stalled"]
            and h["maintenance"]
        )

    def _loop(self) -> None:
        name = threading.current_thread().name
        while not self._stop.is_set():
            self.last_tick = self._beats[name] = time.monotonic()
            try:
                job_id = self.claim_next()
            except Exception:  # pragma: no cover - db hiccup
                log.exception("claim failed")
                job_id = None
            if job_id is None:
                self._stop.wait(self.settings.poll_interval_seconds)
                continue
            try:
                self.run_job(job_id)
            except Exception:  # pragma: no cover - defensive
                log.error("job %s crashed: %s", job_id, redact(traceback.format_exc()))

    def _maintenance_loop(self) -> None:
        while not self._stop.wait(30):
            try:
                self.recover_stale_jobs()
                self.apply_retention()
            except Exception:  # pragma: no cover
                log.exception("maintenance failed")

    # -- queue operations ---------------------------------------------------------------------
    def claim_next(self) -> str | None:
        now = utcnow()
        with self.Session() as s:
            candidates = s.scalars(
                select(Extraction.id)
                .where(Extraction.status == "queued")
                .where(or_(Extraction.next_attempt_at.is_(None), Extraction.next_attempt_at <= now))
                .order_by(Extraction.created_at)
                .limit(5)
            ).all()
            for job_id in candidates:
                res = s.execute(
                    update(Extraction)
                    .where(Extraction.id == job_id, Extraction.status == "queued")
                    .values(
                        status="running",
                        stage="starting",
                        attempts=Extraction.attempts + 1,
                        started_at=now,
                        heartbeat_at=now,
                        worker_id=self.worker_id,
                    )
                )
                s.commit()
                if res.rowcount == 1:
                    return job_id
        return None

    # In process isolation (the default) a running job's heartbeat is written about every second
    # (``_run_in_process``), so two minutes without one means its worker is gone: the server was
    # killed or restarted mid-batch. The margin covers a slow database write. In thread mode the
    # heartbeat only comes with each stage, which can take long: there, wait 1.5 job timeouts.
    STALE_AFTER_SECONDS = 120.0

    def recover_stale_jobs(self, stale_after: float | None = None) -> int:
        """Requeue jobs whose worker died (no heartbeat), or fail them when out of attempts."""
        if not stale_after:
            stale_after = (
                self.STALE_AFTER_SECONDS
                if self.settings.isolation == "process"
                else max(60.0, self.settings.job_timeout_seconds * 1.5)
            )
        cutoff = utcnow() - timedelta(seconds=stale_after)
        n = 0
        with self.Session() as s:
            jobs = s.scalars(
                select(Extraction).where(Extraction.status == "running", Extraction.heartbeat_at < cutoff)
            ).all()
            for job in jobs:
                n += 1
                if job.attempts >= job.max_attempts:
                    job.status, job.error_code = "failed", "worker_lost"
                    job.error_message = "The worker processing this job stopped responding"
                    job.finished_at = utcnow()
                else:
                    job.status, job.stage = "queued", None
            s.commit()
        return n

    def apply_retention(self) -> int:
        if self.settings.retention_hours <= 0:
            return 0
        cutoff = utcnow() - timedelta(hours=self.settings.retention_hours)
        with self.Session() as s:
            docs = s.scalars(select(Document).where(Document.created_at < cutoff)).all()
            for doc in docs:
                for job in s.scalars(select(Extraction).where(Extraction.document_id == doc.id)).all():
                    s.delete(job)
                s.flush()  # delete children first; the FK cascade would otherwise race the ORM
                self.storage.delete_prefix(document_prefix(doc.tenant_id, doc.id))
                s.delete(doc)
            # Export files hold the same values: removed after the same time. The export
            # history (who exported which invoices, when) stays.
            from .api.export_routes import purge_files

            exports = s.scalars(
                select(ExportRecord).where(
                    ExportRecord.created_at < cutoff, ExportRecord.storage_key.is_not(None)
                )
            ).all()
            purge_files(self.storage, list(exports))
            s.commit()
            return len(docs)

    # -- execution ----------------------------------------------------------------------------
    def _set(self, job_id: str, **values: Any) -> None:
        with self.Session() as s:
            s.execute(update(Extraction).where(Extraction.id == job_id).values(**values))
            s.commit()

    def _cancel_requested(self, job_id: str) -> bool:
        with self.Session() as s:
            return bool(s.scalar(select(Extraction.cancel_requested).where(Extraction.id == job_id)))

    def run_job(self, job_id: str) -> None:
        with self.Session() as s:
            job = s.get(Extraction, job_id)
            if job is None:
                return
            doc = s.get(Document, job.document_id)
            spec_dict, tenant, attempts, max_attempts = (
                job.spec,
                job.tenant_id,
                job.attempts,
                job.max_attempts,
            )
            if job.cancel_requested:
                job.status, job.finished_at = "cancelled", utcnow()
                s.commit()
                return
        if doc is None:
            self._set(
                job_id,
                status="failed",
                error_code="not_found",
                error_message="Document was deleted",
                finished_at=utcnow(),
            )
            return
        started = time.perf_counter()
        try:
            data = self.storage.get(doc.storage_key)
            if self.settings.isolation == "process":
                result, previews = self._run_in_process(job_id, data, doc.filename, doc.file_type, spec_dict)
            else:
                result, previews = self._run_in_thread(job_id, data, doc.filename, doc.file_type, spec_dict)
        except Cancelled:
            self._finish(job_id, "cancelled", started, mode=spec_dict.get("mode"))
            return
        except PersistoraError as exc:
            self._handle_error(
                job_id, exc.code, exc.message, exc.retryable, attempts, max_attempts, started, spec_dict
            )
            return
        except Exception as exc:
            self._handle_error(
                job_id,
                "internal_error",
                f"{type(exc).__name__}",
                True,
                attempts,
                max_attempts,
                started,
                spec_dict,
            )
            return
        with self.Session() as s:
            d = s.get(Document, doc.id)
            job = s.get(Extraction, job_id)
            if d is None or job is None:
                # Deleted while processing: do not resurrect files or results.
                return
            if job.cancel_requested:
                s.rollback()
                self._finish(job_id, "cancelled", started, mode=spec_dict.get("mode"))
                return
            for i, png in enumerate(previews):
                self.storage.put(document_key(tenant, doc.id, f"page-{i + 1}.png"), png)
            d.page_count = result["document"]["page_count"]
            d.preview_pages = len(previews)
            job.result = result
            job.model = (result.get("extraction") or {}).get("model") or job.model
            s.commit()
        self._finish(job_id, "succeeded", started, mode=spec_dict.get("mode"))

    def _finish(self, job_id: str, status: str, started: float, *, mode: str | None, **extra: Any) -> None:
        elapsed = time.perf_counter() - started
        self._set(
            job_id, status=status, stage=None, finished_at=utcnow(), duration_ms=int(elapsed * 1000), **extra
        )
        EXTRACTIONS_TOTAL.labels(status=status, mode=mode or "unknown").inc()
        if status == "succeeded":
            EXTRACTION_DURATION.labels(mode=mode or "unknown").observe(elapsed)

    def _handle_error(
        self, job_id, code, message, retryable, attempts, max_attempts, started, spec_dict
    ) -> None:
        message = redact(message or "")[:1000]
        if (
            (retryable or code in RETRYABLE_CODES)
            and attempts < max_attempts
            and code != "processing_timeout"
        ):
            delay = min(2**attempts, 60)
            self._set(
                job_id,
                status="queued",
                stage=None,
                error_code=code,
                error_message=message,
                next_attempt_at=utcnow() + timedelta(seconds=delay),
            )
            return
        self._finish(
            job_id, "failed", started, mode=spec_dict.get("mode"), error_code=code, error_message=message
        )

    def _run_in_thread(self, job_id, data, filename, file_type, spec_dict):
        deadline = time.monotonic() + self.settings.job_timeout_seconds
        last_check = [0.0]

        def progress(stage: str) -> None:
            self._set(job_id, stage=stage, heartbeat_at=utcnow())

        def cancel_check() -> None:
            now = time.monotonic()
            if now > deadline:
                raise ProcessingTimeout("Processing exceeded the job timeout")
            if now - last_check[0] > 0.2:
                last_check[0] = now
                if self._cancel_requested(job_id):
                    raise Cancelled("Cancelled by request")

        return execute_job(data, filename, file_type, spec_dict, self.settings, progress, cancel_check)

    def _run_in_process(self, job_id, data, filename, file_type, spec_dict):
        ctx = mp.get_context("spawn")
        parent, child = ctx.Pipe(duplex=False)
        proc = ctx.Process(
            target=_child_main,
            args=(
                child,
                data,
                filename,
                file_type,
                spec_dict,
                settings_payload(self.settings),
                self.settings.job_memory_limit_mb,
            ),
            daemon=True,
        )
        proc.start()
        child.close()
        deadline = time.monotonic() + self.settings.job_timeout_seconds
        last_check = 0.0
        try:
            while True:
                if parent.poll(0.2):
                    try:
                        msg = parent.recv()
                    except EOFError:
                        msg = None
                    if msg is None:
                        raise PersistoraError("The worker process exited unexpectedly", code="worker_crashed")
                    if msg[0] == "progress":
                        self._set(job_id, stage=msg[1], heartbeat_at=utcnow())
                        continue
                    if msg[0] == "result":
                        return msg[1], msg[2]
                    err = msg[1]
                    exc = PersistoraError(err["message"], code=err["code"])
                    exc.retryable = bool(err.get("retryable"))
                    raise exc
                if not proc.is_alive() and not parent.poll(0):
                    raise PersistoraError(
                        f"The worker process exited unexpectedly (exit code {proc.exitcode})",
                        code="worker_crashed",
                    )
                now = time.monotonic()
                if now > deadline:
                    raise ProcessingTimeout(
                        f"Processing exceeded the {self.settings.job_timeout_seconds}s job timeout"
                    )
                if now - last_check > 1.0:
                    last_check = now
                    self._set(job_id, heartbeat_at=utcnow())
                    if self._cancel_requested(job_id):
                        raise Cancelled("Cancelled by request")
        finally:
            if proc.is_alive():
                proc.kill()
            proc.join(5)
            parent.close()


def wait_for_job(session_factory: sessionmaker, job_id: str, timeout: float = 60) -> Extraction:
    """Test/CLI helper: poll until the job leaves the queued/running states."""
    end = time.monotonic() + timeout
    while True:
        with session_factory() as s:
            job = s.get(Extraction, job_id)
            if job is not None and job.status in ("succeeded", "failed", "cancelled"):
                return job
        if time.monotonic() > end:
            raise TimeoutError(f"job {job_id} did not finish within {timeout}s")
        time.sleep(0.1)


__all__ = ["JobWorker", "wait_for_job", "as_utc"]
