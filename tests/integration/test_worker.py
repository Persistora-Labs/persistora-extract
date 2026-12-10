"""Durable job lifecycle: isolation, timeouts, retries, cancellation, recovery, retention."""

import json
import time
from datetime import timedelta

import httpx
import pytest

from persistora_extract.config import Settings
from persistora_extract.db import Document, Extraction, make_engine, make_session_factory, migrate, utcnow
from persistora_extract.pipeline import ExtractionSpec
from persistora_extract.storage import LocalStorage, document_key
from persistora_extract.worker import JobWorker, wait_for_job
from tests.conftest import fresh_test_database, load_fixture

_engines: list = []


@pytest.fixture(autouse=True)
def _dispose_engines():
    yield
    while _engines:
        _engines.pop().dispose()


def _engine(url: str):
    engine = make_engine(url)
    _engines.append(engine)
    return engine


def setup(tmp_path, **kw):
    base = dict(
        data_dir=tmp_path,
        database_url=fresh_test_database(),
        isolation="thread",
        worker_threads=1,
        poll_interval_seconds=0.05,
        _env_file=None,
    )
    base.update(kw)
    s = Settings(**base)
    url = s.resolved_database_url
    migrate(url)
    Session = make_session_factory(_engine(url))
    storage = LocalStorage(tmp_path / "files")
    return s, Session, storage


def add_job(Session, storage, name="invoice.pdf", spec=None, tenant="default", **job_kw) -> tuple[str, str]:
    data = load_fixture(name)
    spec = spec or ExtractionSpec.build(template="invoice")
    with Session() as s:
        doc = Document(
            tenant_id=tenant,
            filename=name,
            media_type="application/pdf",
            file_type=name.rsplit(".", 1)[-1],
            size_bytes=len(data),
            sha256="0" * 64,
            storage_key="",
        )
        s.add(doc)
        s.flush()
        doc.storage_key = document_key(tenant, doc.id)
        storage.put(doc.storage_key, data)
        job = Extraction(
            tenant_id=tenant,
            document_id=doc.id,
            spec=spec.to_dict(),
            mode=spec.mode,
            template=spec.template,
            provider=spec.provider,
            model=spec.model,
            **job_kw,
        )
        s.add(job)
        s.commit()
        return doc.id, job.id


@pytest.mark.slow
def test_process_isolation_runs_job_in_child(tmp_path):
    s, Session, storage = setup(tmp_path, isolation="process")
    doc_id, job_id = add_job(Session, storage)
    w = JobWorker(s, Session, storage)
    w.start()
    try:
        job = wait_for_job(Session, job_id, timeout=120)
    finally:
        w.stop()
    assert job.status == "succeeded", (job.error_code, job.error_message)
    assert job.result["data"]["invoice_number"]
    assert storage.exists(document_key("default", doc_id, "page-1.png"))


@pytest.mark.slow
def test_process_timeout_kills_child(tmp_path):
    # OCR of a scanned page takes seconds; a 1s timeout must kill the child and fail the job.
    s, Session, storage = setup(tmp_path, isolation="process", job_timeout_seconds=1)
    _, job_id = add_job(Session, storage, "invoice_scanned.pdf")
    w = JobWorker(s, Session, storage)
    w.start()
    try:
        job = wait_for_job(Session, job_id, timeout=60)
    finally:
        w.stop()
    assert job.status == "failed" and job.error_code == "processing_timeout"
    assert job.attempts == 1  # timeouts are not retried


def test_claim_is_atomic(tmp_path):
    s, Session, storage = setup(tmp_path)
    _, job_id = add_job(Session, storage)
    a, b = JobWorker(s, Session, storage), JobWorker(s, Session, storage)
    assert a.claim_next() == job_id
    assert b.claim_next() is None
    with Session() as ses:
        job = ses.get(Extraction, job_id)
        assert job.status == "running" and job.attempts == 1


def test_retry_with_backoff_then_success(tmp_path, monkeypatch):
    """A flaky local AI provider (fake HTTP transport) fails twice with 503 then succeeds."""
    s, Session, storage = setup(tmp_path, provider_max_retries=0)
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503, json={"error": "busy"})
        envelope = {"data": {"invoice_number": "INV-1"}, "evidence": []}
        return httpx.Response(200, json={"message": {"content": json.dumps(envelope)}})

    import persistora_extract.pipeline as pipeline
    from persistora_extract import providers

    real = providers.get_provider
    monkeypatch.setattr(
        pipeline,
        "get_provider",
        lambda name, settings, **kw: real(
            name,
            settings,
            transport=httpx.MockTransport(handler),
            **{k: v for k, v in kw.items() if k != "transport"},
        ),
    )
    spec = ExtractionSpec.build(
        schema={"type": "object", "properties": {"invoice_number": {"type": "string"}}}, provider="ollama"
    )
    _, job_id = add_job(Session, storage, "invoice.txt", spec=spec, max_attempts=3)
    w = JobWorker(s, Session, storage)
    for attempt in range(1, 4):
        assert w.claim_next() == job_id
        w.run_job(job_id)
        with Session() as ses:
            job = ses.get(Extraction, job_id)
            if attempt < 3:
                assert job.status == "queued" and job.error_code == "provider_error"
                assert job.next_attempt_at is not None
                job.next_attempt_at = None  # skip the backoff wait in the test
                ses.commit()
    with Session() as ses:
        job = ses.get(Extraction, job_id)
        assert job.status == "succeeded" and job.attempts == 3
        assert job.result["data"]["invoice_number"] == "INV-1"
        assert job.result["extraction"]["mode"] == "local_ai"


def test_retries_exhausted(tmp_path, monkeypatch):
    s, Session, storage = setup(tmp_path, provider_max_retries=0)
    import persistora_extract.pipeline as pipeline
    from persistora_extract import providers

    real = providers.get_provider
    t = httpx.MockTransport(lambda r: httpx.Response(500, text="down"))
    monkeypatch.setattr(
        pipeline, "get_provider", lambda name, settings, **kw: real(name, settings, transport=t)
    )
    spec = ExtractionSpec.build(
        schema={"type": "object", "properties": {"a": {"type": "string"}}}, provider="ollama"
    )
    _, job_id = add_job(Session, storage, "invoice.txt", spec=spec, max_attempts=2)
    w = JobWorker(s, Session, storage)
    for _ in range(2):
        with Session() as ses:
            ses.get(Extraction, job_id).next_attempt_at = None
            ses.commit()
        assert w.claim_next() == job_id
        w.run_job(job_id)
    with Session() as ses:
        job = ses.get(Extraction, job_id)
        assert job.status == "failed" and job.error_code == "provider_error" and job.attempts == 2


def test_cancel_running_job_in_thread_mode(tmp_path):
    s, Session, storage = setup(tmp_path)
    _, job_id = add_job(Session, storage)
    w = JobWorker(s, Session, storage)
    assert w.claim_next() == job_id
    with Session() as ses:
        ses.get(Extraction, job_id).cancel_requested = True
        ses.commit()
    w.run_job(job_id)
    with Session() as ses:
        job = ses.get(Extraction, job_id)
        assert job.status == "cancelled" and job.result is None


def test_stale_jobs_are_recovered(tmp_path):
    s, Session, storage = setup(tmp_path)
    _, job_id = add_job(Session, storage, max_attempts=2)
    _, dead_id = add_job(Session, storage, max_attempts=1)
    w = JobWorker(s, Session, storage)
    assert w.claim_next() == job_id and w.claim_next() == dead_id
    with Session() as ses:
        for jid in (job_id, dead_id):
            ses.get(Extraction, jid).heartbeat_at = utcnow() - timedelta(hours=1)
        ses.commit()
    assert w.recover_stale_jobs(stale_after=60) == 2
    with Session() as ses:
        assert ses.get(Extraction, job_id).status == "queued"
        dead = ses.get(Extraction, dead_id)
        assert dead.status == "failed" and dead.error_code == "worker_lost"


def test_a_job_interrupted_by_a_restart_is_requeued_within_minutes(tmp_path):
    """In process isolation heartbeats come every second while a job runs: a job silent for over
    two minutes has lost its worker (a crash or restart) and is requeued, whatever the job
    timeout; a live one is not."""
    s, Session, storage = setup(tmp_path, isolation="process", job_timeout_seconds=300)
    _, lost_id = add_job(Session, storage)
    _, live_id = add_job(Session, storage)
    w = JobWorker(s, Session, storage)
    assert w.claim_next() == lost_id and w.claim_next() == live_id
    with Session() as ses:
        ses.get(Extraction, lost_id).heartbeat_at = utcnow() - timedelta(seconds=150)
        ses.get(Extraction, live_id).heartbeat_at = utcnow() - timedelta(seconds=30)
        ses.commit()
    assert w.recover_stale_jobs() == 1
    with Session() as ses:
        assert ses.get(Extraction, lost_id).status == "queued"
        assert ses.get(Extraction, live_id).status == "running"
    # Thread mode heartbeats once a stage: a job is not taken from its worker before 1.5 timeouts.
    t = JobWorker(setup(tmp_path / "t", job_timeout_seconds=300)[0], Session, storage)
    with Session() as ses:
        ses.get(Extraction, live_id).heartbeat_at = utcnow() - timedelta(seconds=400)
        ses.commit()
    assert t.recover_stale_jobs() == 0


def test_jobs_survive_restart(tmp_path):
    s, Session, storage = setup(tmp_path)
    _, job_id = add_job(Session, storage)
    # New engine/session factory = a "restarted" process using the same database.
    Session2 = make_session_factory(_engine(s.resolved_database_url))
    w = JobWorker(s, Session2, storage)
    w.start()
    try:
        assert wait_for_job(Session2, job_id, timeout=60).status == "succeeded"
    finally:
        w.stop()


def test_retention_deletes_expired_documents(tmp_path):
    s, Session, storage = setup(tmp_path, retention_hours=1)
    doc_id, job_id = add_job(Session, storage)
    with Session() as ses:
        ses.get(Document, doc_id).created_at = utcnow() - timedelta(hours=2)
        ses.commit()
    w = JobWorker(s, Session, storage)
    assert w.apply_retention() == 1
    with Session() as ses:
        assert ses.get(Document, doc_id) is None and ses.get(Extraction, job_id) is None
    assert not storage.exists(document_key("default", doc_id))


def test_document_deleted_while_running_leaves_no_files(tmp_path):
    s, Session, storage = setup(tmp_path)
    doc_id, job_id = add_job(Session, storage)
    w = JobWorker(s, Session, storage)
    assert w.claim_next() == job_id

    original = w._run_in_thread

    def run_then_delete(*args):
        out = original(*args)
        with Session() as ses:
            ses.delete(ses.get(Extraction, job_id))
            ses.delete(ses.get(Document, doc_id))
            ses.commit()
        storage.delete_prefix(f"default/{doc_id}")
        return out

    w._run_in_thread = run_then_delete
    w.run_job(job_id)
    assert not storage.exists(document_key("default", doc_id, "page-1.png"))


def test_wait_for_job_timeout(tmp_path):
    s, Session, storage = setup(tmp_path)
    _, job_id = add_job(Session, storage)
    t0 = time.monotonic()
    with pytest.raises(TimeoutError):
        wait_for_job(Session, job_id, timeout=0.3)
    assert time.monotonic() - t0 < 5


class _ThreadKiller(BaseException):
    """Not an Exception: the job loop does not catch it, so the job thread ends."""


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")  # on purpose
def test_ready_fails_when_only_the_maintenance_thread_is_alive(settings):
    """Job threads that died (or stopped coming round their loop) process nothing: /ready must
    say not ready even though the maintenance thread is still alive."""
    from tests.conftest import make_client

    with make_client(settings) as c:
        ready = c.get("/ready").json()
        assert ready["status"] == "ready"
        assert ready["checks"]["worker_threads"] == {
            "job_threads": 1,
            "job_threads_alive": 1,
            "job_threads_stalled": 0,
            "maintenance": True,
        }
        worker = c.app.state.persistora.worker

        # A job thread that is alive but stuck (no loop for longer than any job may run).
        name = worker._job_threads[0].name
        real_beat = worker._beats[name]
        worker._beats[name] = time.monotonic() - worker.stall_after_seconds - 5
        original_claim = worker.claim_next
        worker.claim_next = lambda: time.sleep(2)  # hold the loop so the old beat stays
        time.sleep(0.1)
        worker._beats[name] = time.monotonic() - worker.stall_after_seconds - 5
        r = c.get("/ready")
        assert r.status_code == 503
        assert r.json()["checks"]["worker"] is False
        assert r.json()["checks"]["worker_threads"]["job_threads_stalled"] == 1
        worker._beats[name] = real_beat

        # The job thread dies; the maintenance thread lives on.
        def die():
            raise _ThreadKiller

        worker.claim_next = die
        deadline = time.monotonic() + 5
        while worker._job_threads[0].is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not worker._job_threads[0].is_alive()
        assert worker._maintenance.is_alive()
        r = c.get("/ready")
        assert r.status_code == 503
        body = r.json()
        assert body["status"] == "not_ready" and body["checks"]["worker"] is False
        assert body["checks"]["worker_threads"]["job_threads_alive"] == 0
        assert body["checks"]["worker_threads"]["maintenance"] is True
        worker.claim_next = original_claim
