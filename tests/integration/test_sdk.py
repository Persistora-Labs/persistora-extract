"""Python SDK against the real API app (in-process transport, and a real server over HTTP)."""

import os
import socket
import subprocess
import sys
import time

import httpx
import pytest
from persistora_extract_sdk import ExtractionFailed, PersistoraAPIError, PersistoraClient

from tests.conftest import FIXTURES, expected, make_client


@pytest.fixture
def sdk(settings):
    with make_client(settings) as tc, PersistoraClient("http://localhost", transport=tc._transport) as c:
        yield c


def test_sdk_end_to_end(sdk, tmp_path):
    truth = expected("invoice.expected.json")
    assert sdk.health()["status"] == "ok"
    assert any(t["name"] == "invoice" for t in sdk.templates())
    result = sdk.extract_file(FIXTURES / "invoice.pdf", template="invoice", timeout=120)
    assert result["data"]["invoice_number"] == truth["invoice_number"]
    ext_id, doc_id = result["id"], result["document_id"]

    corrected = sdk.correct(ext_id, {**result["data"], "po_number": "PO-1"})
    assert corrected["corrected_data"]["po_number"] == "PO-1"
    out = tmp_path / "r.csv"
    sdk.export(ext_id, format="csv", path=out)
    assert "po_number" in out.read_text(encoding="utf-8-sig")
    assert sdk.list_extractions()["data"][0]["id"] == ext_id

    saved = sdk.create_schema(
        "mini", {"type": "object", "properties": {"invoice_number": {"type": "string"}}}
    )
    job = sdk.extract(doc_id, schema_id=saved["id"])
    assert sdk.wait(job["id"], timeout=60)["status"] == "succeeded"

    sdk.delete_document(doc_id)
    with pytest.raises(PersistoraAPIError) as ei:
        sdk.get_document(doc_id)
    assert ei.value.status == 404 and ei.value.code == "not_found" and ei.value.request_id


def test_sdk_failed_extraction_raises(sdk):
    doc = sdk.upload(FIXTURES / "corrupt.pdf")
    job = sdk.extract(doc["id"], template="invoice")
    with pytest.raises(ExtractionFailed) as ei:
        sdk.wait(job["id"], timeout=60)
    assert ei.value.extraction["error"]["code"] == "corrupt_document"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.slow
def test_real_server_via_cli_serve(tmp_path):
    """Start `persistora-extract serve` as a real process (process isolation on) and use the SDK over HTTP."""
    port = _free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("PERSISTORA_")}
    env.update(
        PERSISTORA_DATA_DIR=str(tmp_path / "data"),
        PERSISTORA_AUTH_ENABLED="true",
        PERSISTORA_API_KEYS="ci:ci-key-1234567890",
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "persistora_extract.cli", "serve", "--port", str(port)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                if httpx.get(f"{base}/ready", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if proc.poll() is not None:
                raise AssertionError(proc.stdout.read().decode(errors="replace"))
            time.sleep(0.2)
        else:
            raise AssertionError("server did not become ready")
        with PersistoraClient(base) as anon:
            with pytest.raises(PersistoraAPIError) as ei:
                anon.templates()
            assert ei.value.status == 401
        with PersistoraClient(base, api_key="ci-key-1234567890") as c:
            result = c.extract_file(FIXTURES / "receipt_scanned.jpg", template="receipt", timeout=180)
            truth = expected("receipt.expected.json")
            assert result["document"]["ocr_used"] is True
            assert result["data"]["total_amount"] == truth["total_amount"]
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.mark.parametrize(
    "body",
    [b"[1, 2]", b'"Bad gateway"', b'{"error": "upstream down"}', b"<html>502</html>"],
    ids=["array", "string", "error-not-object", "html"],
)
def test_sdk_error_body_that_is_not_an_api_error(body):
    """A proxy's error page or an unexpected JSON body still raises PersistoraAPIError."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, content=body, headers={"x-request-id": "req_proxy"})

    transport = httpx.MockTransport(handler)
    with (
        PersistoraClient("http://localhost", transport=transport) as c,
        pytest.raises(PersistoraAPIError) as ei,
    ):
        c._request("GET", "/v1/templates")
    assert ei.value.status == 502
    assert ei.value.code == "http_error"
    assert ei.value.request_id == "req_proxy"
