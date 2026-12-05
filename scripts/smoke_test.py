"""Smoke-test a running Persistora Extract server (used by CI against the Docker image).

    python scripts/smoke_test.py http://127.0.0.1:8000

Checks readiness, the web UI, a native-PDF extraction and an OCR extraction using the
bundled fictional samples. Standard library only.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request


def call(base: str, method: str, path: str, body: dict | None = None) -> tuple[int, dict | str]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode("utf-8")
            status = r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read().decode("utf-8"), e.code
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        return status, raw


def wait_ready(base: str, timeout: float = 120) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            status, body = call(base, "GET", "/ready")
            if status == 200:
                print("ready:", body)
                return
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            pass
        time.sleep(1)
    raise SystemExit("server did not become ready")


def extract_sample(base: str, sample: str, template: str) -> dict:
    status, doc = call(base, "POST", f"/v1/samples/{sample}")
    assert status == 201, (status, doc)
    status, job = call(base, "POST", "/v1/extractions", {"document_id": doc["id"], "template": template})
    assert status == 202, (status, job)
    end = time.monotonic() + 180
    while True:
        _, job = call(base, "GET", f"/v1/extractions/{job['id']}")
        if job["status"] in ("succeeded", "failed", "cancelled"):
            break
        if time.monotonic() > end:
            raise SystemExit(f"extraction timed out: {job}")
        time.sleep(1)
    assert job["status"] == "succeeded", job
    _, result = call(base, "GET", f"/v1/extractions/{job['id']}/result")
    return result


def main() -> None:
    base = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
    wait_ready(base)
    status, health = call(base, "GET", "/health")
    assert status == 200 and health["status"] == "ok", health
    status, page = call(base, "GET", "/")
    assert status == 200 and "Persistora Extract" in str(page), "web UI not served"
    status, playground = call(base, "GET", "/playground/")
    assert status == 200, "playground page missing"

    native = extract_sample(base, "invoice-classic", "invoice")
    assert native["data"]["invoice_number"], native["data"]
    assert native["validation"]["schema_valid"], native["validation"]
    print("native PDF ok:", native["data"]["invoice_number"], native["data"]["total_amount"])

    scanned = extract_sample(base, "receipt-scanned", "receipt")
    assert scanned["document"]["ocr_used"] is True, scanned["document"]
    assert scanned["data"]["total_amount"] is not None, scanned["data"]
    print("OCR ok:", scanned["data"]["merchant_name"], scanned["data"]["total_amount"])
    print("smoke test passed")


if __name__ == "__main__":
    main()
