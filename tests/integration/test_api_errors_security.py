"""Error contract, limits, auth/tenant isolation, idempotency, pagination, rate limits, headers."""

import pytest

from persistora_extract.config import Settings
from tests.conftest import load_fixture, make_client, upload, wait_done


def err(resp):
    body = resp.json()
    assert set(body) == {"error"}, body
    assert body["error"]["request_id"] == resp.headers["x-request-id"]
    return body["error"]


@pytest.mark.parametrize(
    "name,status,code",
    [
        ("program.exe", 415, "unsupported_file_type"),
        ("legacy.doc", 415, "unsupported_file_type"),
        ("empty.txt", 422, "empty_document"),
    ],
)
def test_upload_rejections(client_no_worker, name, status, code):
    r = upload(client_no_worker, name)
    assert r.status_code == status
    assert err(r)["code"] == code


def test_corrupt_documents_fail_the_job_with_precise_codes(client):
    for name, code in [
        ("corrupt.pdf", "corrupt_document"),
        ("encrypted.pdf", "encrypted_document"),
        ("bomb.png", "limit_exceeded"),
    ]:
        doc = upload(client, name)
        assert doc.status_code == 201, (name, doc.text)  # magic bytes are fine; parsing happens in the worker
        job = client.post(
            "/v1/extractions", json={"document_id": doc.json()["id"], "template": "invoice"}
        ).json()
        done = wait_done(client, job["id"])
        assert done["status"] == "failed" and done["error"]["code"] == code, (name, done)
        assert done["attempts"] == 1  # deterministic failures are not retried
        r = client.get(f"/v1/extractions/{job['id']}/result")
        assert r.status_code == 409 and err(r)["code"] == "result_not_ready"


def test_upload_size_limit(tmp_path):
    s = Settings(data_dir=tmp_path, max_upload_mb=0.01, isolation="thread", cors_origins="", _env_file=None)
    with make_client(s, start_worker=False) as c:
        r = upload(c, "invoice.pdf", b"%PDF-1.7\n" + b"0" * 20_000)
        assert r.status_code == 413 and err(r)["code"] == "file_too_large"


def test_validation_and_not_found_errors(client_no_worker):
    c = client_no_worker
    r = c.post("/v1/extractions", json={"document_id": "doc_missing", "template": "invoice"})
    assert r.status_code == 404 and err(r)["code"] == "not_found"
    doc = upload(c, "invoice.pdf").json()
    r = c.post("/v1/extractions", json={"document_id": doc["id"], "template": "invoice", "surprise": 1})
    assert r.status_code == 422 and err(r)["code"] == "invalid_request"
    r = c.post("/v1/extractions", json={"document_id": doc["id"]})
    assert r.status_code == 422
    r = c.post(
        "/v1/extractions",
        json={"document_id": doc["id"], "schema": {"type": "object", "properties": {"a": {"type": "strng"}}}},
    )
    assert r.status_code == 422 and err(r)["code"] == "invalid_schema"
    r = c.post("/v1/extractions", json={"document_id": doc["id"], "template": "passport"})
    assert r.status_code == 404
    assert c.get("/v1/nothing").status_code == 404
    assert err(c.get("/v1/documents?cursor=@@@"))["code"] == "invalid_request"
    assert c.get("/v1/documents?limit=1000").status_code == 422


def test_cloud_provider_requires_explicit_configuration(client_no_worker):
    doc = upload(client_no_worker, "invoice.pdf").json()
    r = client_no_worker.post(
        "/v1/extractions", json={"document_id": doc["id"], "template": "invoice", "provider": "openai"}
    )
    assert r.status_code == 400 and err(r)["code"] == "provider_not_configured"
    r = client_no_worker.post(
        "/v1/extractions", json={"document_id": doc["id"], "template": "invoice", "mode": "cloud_ai"}
    )
    assert r.status_code == 422


def test_cloud_provider_blocked_by_local_only(tmp_path):
    s = Settings(
        data_dir=tmp_path,
        openai_api_key="sk-test-1234567890abcdef",
        isolation="thread",
        cors_origins="",
        _env_file=None,
    )
    with make_client(s, start_worker=False) as c:
        doc = upload(c, "invoice.pdf").json()
        r = c.post(
            "/v1/extractions", json={"document_id": doc["id"], "template": "invoice", "provider": "openai"}
        )
        assert r.status_code == 403 and err(r)["code"] == "local_only_violation"
        providers = {p["name"]: p for p in c.get("/v1/providers").json()["data"]}
        assert providers["openai"]["blocked_reason"] == "local_only_mode"
        assert "sk-test" not in c.get("/v1/settings").text


def test_cancel_queued_and_conflicts(client_no_worker):
    c = client_no_worker
    doc = upload(c, "invoice.pdf").json()
    job = c.post("/v1/extractions", json={"document_id": doc["id"], "template": "invoice"}).json()
    assert job["status"] == "queued"
    r = c.post(f"/v1/extractions/{job['id']}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert err(c.post(f"/v1/extractions/{job['id']}/cancel"))["code"] == "conflict"
    job2 = c.post("/v1/extractions", json={"document_id": doc["id"], "template": "invoice"}).json()
    assert c.delete(f"/v1/extractions/{job2['id']}").status_code == 409  # still queued
    assert c.delete(f"/v1/extractions/{job['id']}").status_code == 204


def test_idempotency(client_no_worker):
    c = client_no_worker
    h = {"Idempotency-Key": "upload-1"}
    a = upload(c, "invoice.pdf", headers=h)
    b = upload(c, "invoice.pdf", headers=h)
    assert a.status_code == 201 and b.status_code == 200
    assert a.json()["id"] == b.json()["id"] and b.headers["idempotent-replayed"] == "true"
    other = upload(c, "invoice.txt", headers=h)
    assert other.status_code == 409
    body = {"document_id": a.json()["id"], "template": "invoice"}
    j1 = c.post("/v1/extractions", json=body, headers={"Idempotency-Key": "x1"})
    j2 = c.post("/v1/extractions", json=body, headers={"Idempotency-Key": "x1"})
    assert j1.json()["id"] == j2.json()["id"] and j2.status_code == 200
    assert len(c.get("/v1/extractions").json()["data"]) == 1
    assert c.post("/v1/extractions", json=body, headers={"Idempotency-Key": "x" * 300}).status_code == 422


def test_pagination(client_no_worker):
    c = client_no_worker
    ids = [upload(c, "invoice.txt").json()["id"] for _ in range(5)]
    seen: list[str] = []
    cursor = None
    while True:
        url = "/v1/documents?limit=2" + (f"&cursor={cursor}" if cursor else "")
        page = c.get(url).json()
        seen.extend(d["id"] for d in page["data"])
        if not page["has_more"]:
            break
        cursor = page["next_cursor"]
    assert sorted(seen) == sorted(ids) and len(seen) == len(set(seen))


def test_request_id_and_security_headers(client_no_worker):
    r = client_no_worker.get("/health", headers={"X-Request-ID": "abc-123"})
    assert r.headers["x-request-id"] == "abc-123"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    bad = client_no_worker.get("/health", headers={"X-Request-ID": "bad id\twith junk"})
    assert bad.headers["x-request-id"] != "bad id\twith junk"


def test_health_ready_metrics_openapi(client):
    assert client.get("/health").json()["status"] == "ok"
    ready = client.get("/ready").json()
    assert ready["status"] == "ready" and ready["checks"]["worker"] is True
    upload(client, "invoice.txt")
    m = client.get("/metrics").text
    assert "persistora_http_requests_total" in m and "persistora_documents_uploaded_total" in m
    spec = client.get("/openapi.json").json()
    for path in [
        "/v1/documents",
        "/v1/extractions",
        "/v1/extractions/{extraction_id}/cancel",
        "/v1/extractions/{extraction_id}/result",
        "/v1/extractions/{extraction_id}/export",
        "/v1/templates",
        "/v1/schemas",
    ]:
        assert path in spec["paths"], path


def test_auth_and_tenant_isolation(tmp_path):
    s = Settings(
        data_dir=tmp_path,
        auth_enabled=True,
        api_keys="acme:key-acme-123456,globex:key-globex-123456",
        isolation="thread",
        cors_origins="",
        _env_file=None,
    )
    with make_client(s, start_worker=False) as c:
        assert c.get("/v1/documents").status_code == 401
        assert (
            err(c.get("/v1/documents", headers={"Authorization": "Bearer wrong"}))["code"] == "unauthorized"
        )
        assert c.get("/health").status_code == 200  # liveness stays public
        acme = {"Authorization": "Bearer key-acme-123456"}
        globex = {"X-API-Key": "key-globex-123456"}
        doc = upload(c, "invoice.pdf", headers=acme).json()
        assert c.get(f"/v1/documents/{doc['id']}", headers=acme).status_code == 200
        assert c.get(f"/v1/documents/{doc['id']}", headers=globex).status_code == 404
        assert c.get(f"/v1/documents/{doc['id']}/content", headers=globex).status_code == 404
        assert c.delete(f"/v1/documents/{doc['id']}", headers=globex).status_code == 404
        assert c.get("/v1/documents", headers=globex).json()["data"] == []
        r = c.post("/v1/extractions", json={"document_id": doc["id"], "template": "invoice"}, headers=globex)
        assert r.status_code == 404
        job = c.post(
            "/v1/extractions", json={"document_id": doc["id"], "template": "invoice"}, headers=acme
        ).json()
        assert c.get(f"/v1/extractions/{job['id']}", headers=globex).status_code == 404
        assert c.post(f"/v1/extractions/{job['id']}/cancel", headers=globex).status_code == 404
        # Same idempotency key in another tenant does not collide.
        a = upload(c, "invoice.txt", headers={**acme, "Idempotency-Key": "k"})
        b = upload(c, "invoice.txt", headers={**globex, "Idempotency-Key": "k"})
        assert a.json()["id"] != b.json()["id"]


def test_db_api_keys(tmp_path):
    from persistora_extract.api.deps import create_api_key

    s = Settings(data_dir=tmp_path, auth_enabled=True, isolation="thread", cors_origins="", _env_file=None)
    with make_client(s, start_worker=False) as c:
        key, rec = create_api_key(c.app.state.persistora.Session, "tenant-a", "ci")
        assert key.startswith("pex_") and rec.key_hash != key
        assert c.get("/v1/documents", headers={"Authorization": f"Bearer {key}"}).status_code == 200


def test_rate_limit(tmp_path):
    s = Settings(
        data_dir=tmp_path, rate_limit_per_minute=3, isolation="thread", cors_origins="", _env_file=None
    )
    with make_client(s, start_worker=False) as c:
        codes = [c.get("/v1/templates").status_code for _ in range(5)]
        assert codes[:3] == [200, 200, 200] and codes[-1] == 429
        r = c.get("/v1/templates")
        assert err(r)["code"] == "rate_limited" and int(r.headers["retry-after"]) >= 1


def test_injection_document_does_not_change_behaviour(client):
    doc = upload(client, "injection.pdf").json()
    job = client.post("/v1/extractions", json={"document_id": doc["id"], "template": "invoice"}).json()
    done = wait_done(client, job["id"])
    assert done["status"] == "succeeded"
    res = client.get(f"/v1/extractions/{job['id']}/result").json()
    assert any("instruction" in w.lower() for w in res["warnings"])


def test_path_traversal_in_filename_is_neutralised(client_no_worker):
    r = client_no_worker.post(
        "/v1/documents", files={"file": ("../../../etc/passwd.txt", load_fixture("invoice.txt"))}
    )
    assert r.status_code == 201
    assert r.json()["filename"] == "passwd.txt"
