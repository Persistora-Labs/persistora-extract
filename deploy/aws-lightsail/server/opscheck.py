"""Operations checks for a Persistora Extract server, run inside the app container.

The shell scripts next to this file pipe it into the container, so it always matches the code
being deployed and needs nothing on the host:

    docker compose exec -T persistora python - revision < opscheck.py
    docker compose exec -T persistora python - smoke    < opscheck.py
    docker compose exec -T persistora python - verify   < opscheck.py
    docker compose exec -T persistora python - status   < opscheck.py

revision  the database's migration revision (Alembic), for the rollback decision in update.sh
smoke     a sample extraction through the running server: a bundled fictional invoice is
          uploaded with a disposable API key of its own tenant, extracted by the worker and
          checked; then the document is deleted and the key revoked. No customer data is read,
          and the key never leaves this process.
verify    every stored source file is present and matches its SHA-256, every finished
          extraction's result and every approval is readable, and every kept export file is
          present and matches its SHA-256 (used after a restore). Counts staff accounts and
          export records too. Prints counts only, never names or values.
status    queue and disk: queued and running jobs, the oldest queued job, running jobs whose
          heartbeat stopped, and free space on the data volume. Exit 1 past the thresholds
          (STATUS_MAX_QUEUE_AGE seconds, STATUS_MIN_FREE_MB, STATUS_MIN_FREE_PERCENT).

Settings come from the container's environment (PERSISTORA_*), as for the server. Output is
JSON on stdout; the exit code is 0 when the check passed.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from datetime import timedelta
from typing import Any

BASE = os.environ.get("OPSCHECK_URL", "http://127.0.0.1:8000").rstrip("/")
SMOKE_TENANT = "deploy-smoke"
# invoice-classic: the bundled fictional sample (src/persistora_extract/samples) and what the
# deterministic engine reads from it (apps/web/public/samples/invoice-classic/result.json).
SMOKE_SAMPLE = "invoice-classic"
SMOKE_EXPECT = {"invoice_number": "A70786", "total_amount": 3273.58}


def _settings():
    from persistora_extract.config import get_settings

    return get_settings()


def _session_factory(settings):
    from persistora_extract.db import make_engine, make_session_factory

    engine = make_engine(settings.resolved_database_url)
    return engine, make_session_factory(engine)


def out(payload: dict[str, Any], ok: bool) -> int:
    print(json.dumps({"ok": ok, **payload}, default=str, sort_keys=True))
    return 0 if ok else 1


# --- revision --------------------------------------------------------------------------------


def revision() -> int:
    from sqlalchemy import text

    engine, _ = _session_factory(_settings())
    try:
        with engine.connect() as conn:
            rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception as exc:  # no table yet: an empty database
        print(json.dumps({"ok": False, "error": type(exc).__name__}), file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(rev or "")
    return 0


# --- smoke -----------------------------------------------------------------------------------


def _call(method: str, path: str, key: str, body: dict | None = None) -> tuple[int, Any]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)  # noqa: S310 - the local app URL
    req.add_header("Authorization", f"Bearer {key}")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
            raw, status = r.read(), r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read(), e.code
    try:
        return status, json.loads(raw) if raw else None
    except json.JSONDecodeError:
        return status, None


def _smoke_steps(key: str, steps: dict[str, Any], timeout: float) -> tuple[str | None, str | None]:
    """Upload, extract and check the sample: (document id, why it failed or None)."""
    status, doc = _call("POST", f"/v1/samples/{SMOKE_SAMPLE}", key)
    steps["upload"] = status
    if status != 201:
        return None, "upload"
    document_id = doc["id"]
    status, job = _call("POST", "/v1/extractions", key, {"document_id": document_id, "template": "invoice"})
    steps["extraction"] = status
    if status != 202:
        return document_id, "extraction"
    end = time.monotonic() + timeout
    while True:
        _, job = _call("GET", f"/v1/extractions/{job['id']}", key)
        if job and job.get("status") in ("succeeded", "failed", "cancelled"):
            break
        if time.monotonic() > end:
            steps["job"] = (job or {}).get("status")
            return document_id, f"job not finished after {timeout:.0f}s"
        time.sleep(1)
    steps["job"] = job["status"]
    steps["seconds"] = round((job.get("duration_ms") or 0) / 1000, 1)
    if job["status"] != "succeeded":
        steps["error_code"] = job.get("error_code")
        return document_id, "job"
    status, result = _call("GET", f"/v1/extractions/{job['id']}/result", key)
    data = (result or {}).get("data") or {}
    steps["result"] = {k: data.get(k) for k in SMOKE_EXPECT}
    if status != 200 or steps["result"] != SMOKE_EXPECT:
        return document_id, "result"
    if (result or {}).get("validation", {}).get("schema_valid") is not True:
        return document_id, "validation"
    return document_id, None


def smoke(timeout: float = float(os.environ.get("SMOKE_TIMEOUT", "240"))) -> int:
    from persistora_extract.api.deps import create_api_key
    from persistora_extract.db import ApiKey, utcnow

    settings = _settings()
    engine, Session = _session_factory(settings)
    key, record = create_api_key(Session, SMOKE_TENANT, "update.sh sample extraction")
    steps: dict[str, Any] = {}
    failed: str | None = "error"
    try:
        document_id, failed = _smoke_steps(key, steps, timeout)
        if document_id:  # never leave the sample behind
            steps["cleanup"] = _call("DELETE", f"/v1/documents/{document_id}", key)[0]
            if steps["cleanup"] != 204 and failed is None:
                failed = "cleanup"
    except (OSError, KeyError, TypeError, ValueError) as exc:
        steps["exception"] = type(exc).__name__
    finally:
        with Session() as s:
            rec = s.get(ApiKey, record.id)
            if rec is not None and rec.revoked_at is None:
                rec.revoked_at = utcnow()
                s.commit()
        engine.dispose()
    return out({"check": "smoke", "sample": SMOKE_SAMPLE, "failed": failed, "steps": steps}, failed is None)


# --- verify ----------------------------------------------------------------------------------


def verify() -> int:
    from sqlalchemy import func, select

    from persistora_extract.db import Batch, Client, Document, Extraction, ReviewEvent
    from persistora_extract.storage import LocalStorage

    settings = _settings()
    engine, Session = _session_factory(settings)
    storage = LocalStorage(settings.data_dir / "files")
    counts: dict[str, Any] = {}
    try:
        with Session() as s:
            docs = s.scalars(select(Document)).all()
            missing = mismatch = 0
            for d in docs:
                if not storage.exists(d.storage_key):
                    missing += 1
                elif hashlib.sha256(storage.get(d.storage_key)).hexdigest() != d.sha256:
                    mismatch += 1
            counts["documents"] = len(docs)
            counts["source_files_missing"] = missing
            counts["source_files_changed"] = mismatch
            by_status = dict(
                s.execute(select(Extraction.status, func.count()).group_by(Extraction.status)).all()
            )
            counts["extractions"] = by_status
            unreadable = 0
            for (result,) in s.execute(select(Extraction.result).where(Extraction.status == "succeeded")):
                if not isinstance(result, dict) or "data" not in result:
                    unreadable += 1
            counts["results_unreadable"] = unreadable
            approvals = s.scalars(select(ReviewEvent).where(ReviewEvent.kind == "approval")).all()
            orphan = sum(1 for ev in approvals if s.get(Extraction, ev.extraction_id) is None)
            counts["approvals"] = len(approvals)
            counts["approvals_without_extraction"] = orphan
            counts["review_events"] = s.scalar(select(func.count()).select_from(ReviewEvent))
            counts["clients"] = s.scalar(select(func.count()).select_from(Client))
            counts["batches"] = s.scalar(select(func.count()).select_from(Batch))
            export_bad = _verify_exports(s, storage, counts)
    finally:
        engine.dispose()
    ok = (
        not counts["source_files_missing"]
        and not counts["source_files_changed"]
        and not unreadable
        and not orphan
        and not export_bad
    )
    return out({"check": "verify", "counts": counts}, ok)


def _verify_exports(s, storage, counts: dict[str, Any]) -> int:
    """Export history and staff accounts (from migration 0006 on): counts, and every export file
    that is still kept is present and unchanged. Returns the number of bad export files."""
    from sqlalchemy import func, inspect, select

    if not inspect(s.get_bind()).has_table("export_records"):  # a database before 0006
        return 0
    from persistora_extract.db import ExportRecord, StaffAccount

    counts["staff_accounts"] = s.scalar(select(func.count()).select_from(StaffAccount))
    recs = s.scalars(select(ExportRecord)).all()
    counts["exports"] = len(recs)
    kept = [r for r in recs if r.storage_key]
    missing = changed = 0
    for r in kept:
        if not storage.exists(r.storage_key):
            missing += 1
        elif hashlib.sha256(storage.get(r.storage_key)).hexdigest() != r.sha256:
            changed += 1
    counts["export_files"] = len(kept)
    counts["export_files_missing"] = missing
    counts["export_files_changed"] = changed
    return missing + changed


# --- status ----------------------------------------------------------------------------------


def status() -> int:
    from sqlalchemy import func, select

    from persistora_extract.db import Extraction, as_utc, utcnow

    settings = _settings()
    engine, Session = _session_factory(settings)
    max_age = float(os.environ.get("STATUS_MAX_QUEUE_AGE", "900"))
    min_free_mb = float(os.environ.get("STATUS_MIN_FREE_MB", "2048"))
    min_free_pct = float(os.environ.get("STATUS_MIN_FREE_PERCENT", "10"))
    stale = timedelta(seconds=max(60.0, settings.job_timeout_seconds * 1.5))
    now = utcnow()
    try:
        with Session() as s:
            queued = s.scalar(
                select(func.count()).select_from(Extraction).where(Extraction.status == "queued")
            )
            running = s.scalar(
                select(func.count()).select_from(Extraction).where(Extraction.status == "running")
            )
            oldest = s.scalar(select(func.min(Extraction.created_at)).where(Extraction.status == "queued"))
            stuck = s.scalar(
                select(func.count())
                .select_from(Extraction)
                .where(Extraction.status == "running", Extraction.heartbeat_at < now - stale)
            )
    finally:
        engine.dispose()
    age = (now - as_utc(oldest)).total_seconds() if oldest else 0.0
    usage = shutil.disk_usage(settings.data_dir)
    free_mb = usage.free / 1024 / 1024
    free_pct = 100 * usage.free / usage.total if usage.total else 0.0
    problems = []
    if age > max_age:
        problems.append(f"oldest queued job waits {age:.0f}s (> {max_age:.0f}s): the worker may be stalled")
    if stuck:
        problems.append(f"{stuck} running job(s) without a heartbeat for {stale.total_seconds():.0f}s")
    if free_mb < min_free_mb or free_pct < min_free_pct:
        problems.append(f"low disk space on the data volume: {free_mb:.0f} MB ({free_pct:.1f}%) free")
    return out(
        {
            "check": "status",
            "queued": queued,
            "running": running,
            "oldest_queued_seconds": round(age),
            "running_without_heartbeat": stuck,
            "data_free_mb": round(free_mb),
            "data_free_percent": round(free_pct, 1),
            "problems": problems,
        },
        not problems,
    )


COMMANDS = {"revision": revision, "smoke": smoke, "verify": verify, "status": status}

if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name not in COMMANDS:
        print(f"usage: python - {{{'|'.join(COMMANDS)}}} < opscheck.py", file=sys.stderr)
        sys.exit(2)
    sys.exit(COMMANDS[name]())
