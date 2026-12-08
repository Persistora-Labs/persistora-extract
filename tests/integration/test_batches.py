"""Batches over the API: upload many files, queue order, retry one failed file, resume, tenants."""

import time

from sqlalchemy import update

from persistora_extract.api import workspace
from persistora_extract.config import Settings
from persistora_extract.db import Extraction
from tests.conftest import load_fixture, make_client

DEMO = "invoice_missed_tax.pdf"  # fictional invoice; the tax is missed, so its review raises issues
CLEAN = "invoice.pdf"  # fictional invoice that passes every check


def add(client, batch_id: str, name: str, data: bytes | None = None, headers: dict | None = None):
    data = data if data is not None else load_fixture(name)
    return client.post(f"/v1/batches/{batch_id}/files", files={"file": (name, data)}, headers=headers or {})


def wait_batch(client, batch_id: str, headers: dict | None = None, timeout: float = 180) -> dict:
    end = time.monotonic() + timeout
    while True:
        b = client.get(f"/v1/batches/{batch_id}", headers=headers or {}).json()
        if b["counts"]["processing"] == 0:
            return b
        if time.monotonic() > end:
            raise AssertionError(f"batch still processing: {b['counts']}")
        time.sleep(0.1)


def by_name(batch: dict) -> dict[str, dict]:
    return {i["filename"]: i for i in batch["items"]}


def test_batch_queue_retry_and_resume(settings):
    with make_client(settings) as client:
        r = client.post("/v1/batches", json={"name": "Juniper Street Bakery, November"})
        assert r.status_code == 201, r.text
        bid = r.json()["id"]
        assert r.json()["files"] == 0

        assert add(client, bid, DEMO).status_code == 201
        assert add(client, bid, CLEAN).status_code == 201
        broken = add(client, bid, "truncated.pdf")  # accepted as a PDF, fails to parse
        assert broken.status_code == 201
        rejected = add(client, bid, "program.exe")  # refused at upload, still listed
        assert rejected.status_code == 201 and rejected.json()["state"] == "rejected"
        assert rejected.json()["error"]["code"] == "unsupported_file_type"
        assert rejected.json()["can_retry"] is False

        # The same content twice is one item: it can never be exported twice.
        dup = add(client, bid, DEMO, headers={})
        assert dup.status_code == 200 and dup.headers["Batch-Duplicate"] == "true"

        b = wait_batch(client, bid)
        assert b["counts"] == {
            "files": 4,
            "processing": 0,
            "failed": 2,
            "removed": 0,
            "approved": 0,
            "not_approved": 2,
            "with_issues": 1,
            "duplicates": 0,
        }
        # Queue order: the invoice with issues first, then failed files, then the clean one.
        assert [i["filename"] for i in b["items"]] == [DEMO, "truncated.pdf", "program.exe", CLEAN]
        assert [i["queue"] for i in b["items"]] == ["check", "failed", "failed", "ready"]
        items = by_name(b)
        assert items[DEMO]["issue_counts"]["warning"] >= 1
        assert items[CLEAN]["issues"] == [] and items[CLEAN]["state"] == "not_reviewed"
        assert items["truncated.pdf"]["state"] == "failed" and items["truncated.pdf"]["can_retry"] is True
        assert b["next_item_id"] == items[DEMO]["id"]

        # A processed file cannot be retried, and neither can a file refused at upload.
        r = client.post(f"/v1/batches/{bid}/items/{items[CLEAN]['id']}/retry")
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_retryable"
        r = client.post(f"/v1/batches/{bid}/items/{items['program.exe']['id']}/retry")
        assert r.status_code == 409

        # Retrying the failed file processes only that file again.
        before = {i["id"]: i["extraction_id"] for i in b["items"]}
        r = client.post(f"/v1/batches/{bid}/items/{items['truncated.pdf']['id']}/retry")
        assert r.status_code == 200, r.text
        assert r.json()["retries"] == 1 and r.json()["extraction_id"] != before[items["truncated.pdf"]["id"]]
        b = wait_batch(client, bid)
        after = {i["id"]: i["extraction_id"] for i in b["items"]}
        changed = [k for k in before if before[k] != after[k]]
        assert changed == [items["truncated.pdf"]["id"]]
        assert by_name(b)["truncated.pdf"]["state"] == "failed"  # the file is still unreadable

        # Approve the clean invoice through the single-invoice review: it moves to the end.
        clean_ext = items[CLEAN]["extraction_id"]
        r = client.post(f"/v1/extractions/{clean_ext}/review/approve", json={"reviewer": "Dana"})
        assert r.status_code == 200, r.text
        b = client.get(f"/v1/batches/{bid}").json()
        assert b["items"][-1]["filename"] == CLEAN and b["items"][-1]["state"] == "approved"
        assert b["counts"]["approved"] == 1 and b["counts"]["not_approved"] == 1

        # Remember where the reviewer was.
        r = client.put(f"/v1/batches/{bid}/position", json={"item_id": items[DEMO]["id"]})
        assert r.status_code == 200 and r.json()["last_item_id"] == items[DEMO]["id"]

    # A restart (a new app on the same data) keeps the batch, the approval and the place.
    with make_client(settings) as client:
        b = client.get(f"/v1/batches/{bid}").json()
        assert b["last_item_id"] == items[DEMO]["id"]
        assert by_name(b)[CLEAN]["state"] == "approved"
        assert [x["name"] for x in client.get("/v1/batches").json()["data"]] == [
            "Juniper Street Bakery, November"
        ]


def test_retry_after_a_transient_failure_succeeds(settings):
    """A file that failed for a reason outside the file (here: marked failed as a worker crash
    or timeout would) is processed again on retry and becomes reviewable."""
    with make_client(settings) as client:
        bid = client.post("/v1/batches", json={"name": "retry"}).json()["id"]
        item = add(client, bid, CLEAN).json()
        wait_batch(client, bid)
        Session = client.app.state.persistora.Session
        with Session() as s:
            e = s.get(Extraction, item["extraction_id"])
            e.status, e.error_code, e.error_message = (
                "failed",
                "processing_timeout",
                "Processing exceeded the job timeout",
            )
            s.commit()
        assert client.get(f"/v1/batches/{bid}").json()["items"][0]["state"] == "failed"
        r = client.post(f"/v1/batches/{bid}/items/{item['id']}/retry")
        assert r.status_code == 200
        b = wait_batch(client, bid)
        [it] = b["items"]
        assert it["state"] == "not_reviewed" and it["retries"] == 1
        assert it["values"]["total_amount"] is not None
        assert "currency" in it["values"]  # the list shows the total with its currency
        # The failed attempt is kept.
        r = client.get(f"/v1/extractions/{item['extraction_id']}")
        assert r.status_code == 200 and r.json()["status"] == "failed"


def test_batches_stay_inside_their_tenant(tmp_path):
    s = Settings(
        data_dir=tmp_path,
        auth_enabled=True,
        api_keys="acme:key-acme-123456,globex:key-globex-123456",
        isolation="thread",
        worker_threads=1,
        poll_interval_seconds=0.05,
        rate_limit_per_minute=10_000,
        cors_origins="",
        _env_file=None,
    )
    acme = {"Authorization": "Bearer key-acme-123456"}
    globex = {"Authorization": "Bearer key-globex-123456"}
    with make_client(s) as client:
        bid = client.post("/v1/batches", json={"name": "acme"}, headers=acme).json()["id"]
        item = add(client, bid, CLEAN, headers=acme).json()
        assert client.get("/v1/batches", headers=globex).json()["data"] == []
        assert client.get(f"/v1/batches/{bid}", headers=globex).status_code == 404
        assert add(client, bid, CLEAN, headers=globex).status_code == 404
        assert client.post(f"/v1/batches/{bid}/items/{item['id']}/retry", headers=globex).status_code == 404
        r = client.put(f"/v1/batches/{bid}/position", json={"item_id": item["id"]}, headers=globex)
        assert r.status_code == 404
        # The item's extraction is acme's too.
        assert client.get(f"/v1/extractions/{item['extraction_id']}", headers=globex).status_code == 404
        # globex cannot point its own batch at acme's item.
        gb = client.post("/v1/batches", json={"name": "globex"}, headers=globex).json()["id"]
        r = client.put(f"/v1/batches/{gb}/position", json={"item_id": item["id"]}, headers=globex)
        assert r.status_code == 404
        assert wait_batch(client, bid, headers=acme)["counts"]["files"] == 1


def test_batch_template_must_have_a_review_screen(client):
    r = client.post("/v1/batches", json={"name": "receipts", "template": "receipt"})
    assert r.status_code == 422


def test_an_invoice_finishing_while_the_batch_is_read_is_never_shown_without_its_duplicate_check(
    settings, monkeypatch
):
    """The worker can finish an extraction while GET /v1/batches/{id} is being answered. The
    invoice then shows as still processing, never as processed with no duplicate summary."""
    with make_client(settings) as client:
        bid = client.post("/v1/batches", json={"name": "November"}).json()["id"]
        ext = add(client, bid, CLEAN).json()["extraction_id"]
        assert wait_batch(client, bid)["items"][0]["duplicates"] is not None
        sessions = client.app.state.persistora.Session
        with sessions() as s:
            s.execute(update(Extraction).where(Extraction.id == ext).values(status="running"))
            s.commit()

        real = workspace.duplicate_matches

        def finishes_during_the_read(s, tenant, batch):
            matches = real(s, tenant, batch)
            # The worker commits the finished extraction right after the duplicate check read.
            with sessions() as other:
                other.execute(update(Extraction).where(Extraction.id == ext).values(status="succeeded"))
                other.commit()
            return matches

        monkeypatch.setattr(workspace, "duplicate_matches", finishes_during_the_read)
        item = client.get(f"/v1/batches/{bid}").json()["items"][0]
        assert item["state"] == "processing" or item["duplicates"] is not None, item
        monkeypatch.undo()
        item = client.get(f"/v1/batches/{bid}").json()["items"][0]
        assert item["state"] != "processing" and item["duplicates"] is not None, item
