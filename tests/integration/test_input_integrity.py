"""Inputs that used to be stored and then break or quietly change what is exported.

Each test here was a confirmed bug: non-finite numbers in corrections, blank reviewer names and
reasons, a blank batch name, amounts too long to store exactly, concurrent repeats of one
Idempotency-Key, and samples without a retention date.
"""

import concurrent.futures as cf

from sqlalchemy import func, select

from persistora_extract.db import Extraction
from tests.conftest import load_fixture, make_client, upload
from tests.integration.test_review import DEMO, extract


def test_non_finite_numbers_in_corrections_are_refused_and_nothing_is_stored(client):
    ext = extract(client)
    before = client.get(f"/v1/extractions/{ext}/result").json()
    # Python's JSON parser accepts these; they cannot be written back as JSON.
    for raw in (
        '{"data": {"total_amount": 1e400}}',
        '{"data": {"total_amount": NaN}}',
        '{"data": {"line_items": [{"amount": -Infinity}]}}',
    ):
        r = client.put(
            f"/v1/extractions/{ext}/corrections", content=raw, headers={"Content-Type": "application/json"}
        )
        assert r.status_code == 422, (raw, r.text)
        assert "finite" in r.text
    # The extraction still answers, unchanged.
    after = client.get(f"/v1/extractions/{ext}/result")
    assert after.status_code == 200
    assert after.json()["corrected_data"] == before["corrected_data"]
    assert client.get(f"/v1/extractions/{ext}/review").status_code == 200
    assert client.get(f"/v1/extractions/{ext}/export?format=json").status_code == 200


def test_finite_corrections_still_work(client):
    ext = extract(client)
    r = client.put(f"/v1/extractions/{ext}/corrections", json={"data": {"total_amount": 702.0}})
    assert r.status_code == 200, r.text
    assert client.get(f"/v1/extractions/{ext}/result").json()["corrected_data"]["total_amount"] == 702.0


def test_an_approval_needs_a_reviewer_name(client):
    ext = extract(client)
    client.post(f"/v1/extractions/{ext}/review/corrections", json={"changes": {"tax": "52.00"}})
    url = f"/v1/extractions/{ext}/review/approve"
    for blank in ("   ", "\t"):
        r = client.post(url, json={"reviewer": blank})
        assert r.status_code == 422, r.text
    assert client.get(f"/v1/extractions/{ext}/review").json()["approval"] is None
    # Surrounding spaces are dropped from a real name.
    r = client.post(url, json={"reviewer": "  Dana  "})
    assert r.status_code == 200, r.text
    assert r.json()["approval"]["reviewer"] == "Dana"


def test_a_duplicate_decision_needs_a_reviewer_and_a_reason(client):
    first, second = extract(client), extract(client)
    url = f"/v1/extractions/{second}/review/duplicates"
    base = {"other_extraction_id": first, "decision": "not_duplicate"}
    for body in (
        {**base, "reason": "   ", "reviewer": "Dana"},
        {**base, "reason": "Two deliveries", "reviewer": " "},
    ):
        r = client.post(url, json=body)
        assert r.status_code == 422, (body, r.text)


def test_a_batch_needs_a_name(client):
    assert client.post("/v1/batches", json={"name": "   "}).status_code == 422
    r = client.post("/v1/batches", json={"name": "  November bills "})
    assert r.status_code == 201 and r.json()["name"] == "November bills"


def test_an_amount_too_long_to_store_exactly_is_refused_not_rounded(client):
    ext = extract(client)
    url = f"/v1/extractions/{ext}/review/corrections"
    r = client.post(url, json={"changes": {"total_amount": "99999999999999.99"}})
    assert r.status_code == 422, r.text
    assert r.json()["error"]["details"]["field"] == "total_amount"
    assert client.get(f"/v1/extractions/{ext}/review").json()["history"] == []
    assert client.post(url, json={"changes": {"total_amount": "1234567.89"}}).status_code == 200


def test_concurrent_requests_with_one_idempotency_key_create_one_extraction(settings):
    with make_client(settings, start_worker=False) as client:
        doc = upload(client, DEMO).json()["id"]
        for attempt in range(3):

            def post(_, key=f"key-{attempt}"):
                r = client.post(
                    "/v1/extractions",
                    json={"document_id": doc, "template": "invoice"},
                    headers={"Idempotency-Key": key},
                )
                return r.status_code, r.json()["id"]

            with cf.ThreadPoolExecutor(8) as pool:
                results = list(pool.map(post, range(8)))
            codes = sorted(code for code, _ in results)
            assert codes.count(202) == 1 and codes.count(200) == 7, codes
            assert len({ext_id for _, ext_id in results}) == 1
        with client.app.state.persistora.Session() as s:
            assert s.scalar(select(func.count()).select_from(Extraction)) == 3


def test_a_sample_document_gets_the_retention_date_of_an_upload(settings):
    settings.retention_hours = 24
    with make_client(settings, start_worker=False) as client:
        sample = client.post("/v1/samples/invoice-classic")
        assert sample.status_code == 201, sample.text
        uploaded = upload(client, DEMO).json()
        assert uploaded["expires_at"] is not None
        assert sample.json()["expires_at"] is not None


def test_retrying_a_file_whose_document_was_deleted_says_so(client):
    bid = client.post("/v1/batches", json={"name": "November"}).json()["id"]
    item = client.post(f"/v1/batches/{bid}/files", files={"file": (DEMO, load_fixture(DEMO))}).json()
    doc = item["document_id"]
    assert client.delete(f"/v1/documents/{doc}").status_code in (200, 204)
    r = client.post(f"/v1/batches/{bid}/items/{item['id']}/retry")
    assert r.status_code == 409
    assert "deleted" in r.json()["error"]["message"]


def test_get_extraction_names_its_document(client):
    ext = extract(client)
    body = client.get(f"/v1/extractions/{ext}").json()
    assert body["document"] == {"filename": DEMO, "file_type": "pdf"}
