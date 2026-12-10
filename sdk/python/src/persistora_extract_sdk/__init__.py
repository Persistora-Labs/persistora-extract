"""Python SDK for the Persistora Extract REST API.

Example::

    from persistora_extract_sdk import PersistoraClient

    with PersistoraClient("http://localhost:8000", api_key=None) as client:
        result = client.extract_file("invoice.pdf", template="invoice")
        print(result["data"]["total_amount"])
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, BinaryIO

import httpx

__version__ = "0.1.0rc2"
__all__ = ["PersistoraClient", "PersistoraAPIError", "ExtractionFailed"]

TERMINAL = ("succeeded", "failed", "cancelled")


class PersistoraAPIError(Exception):
    def __init__(
        self, status: int, code: str, message: str, request_id: str | None = None, details: Any = None
    ):
        super().__init__(f"[{status} {code}] {message}")
        self.status = status
        self.code = code
        self.message = message
        self.request_id = request_id
        self.details = details


class ExtractionFailed(Exception):
    def __init__(self, extraction: dict[str, Any]):
        err = extraction.get("error") or {}
        super().__init__(
            f"extraction {extraction.get('id')} {extraction.get('status')}: {err.get('message', '')}"
        )
        self.extraction = extraction


class PersistoraClient:
    """Thin synchronous client. All methods return parsed JSON dictionaries."""

    def __init__(
        self,
        base_url: str = "http://localhost:8000",
        api_key: str | None = None,
        *,
        timeout: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ):
        headers = {"User-Agent": f"persistora-extract-sdk/{__version__}"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout, transport=transport
        )

    def __enter__(self) -> PersistoraClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    # -- low level ------------------------------------------------------------------------------
    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        resp = self._http.request(method, path, **kwargs)
        if resp.status_code >= 400:
            # A proxy or gateway may answer with a body that is not this API's error object.
            try:
                body = resp.json()
            except ValueError:
                body = None
            err = body.get("error") if isinstance(body, dict) else None
            if not isinstance(err, dict):
                err = {}
            raise PersistoraAPIError(
                resp.status_code,
                err.get("code", "http_error"),
                err.get("message", resp.text[:200]),
                err.get("request_id") or resp.headers.get("x-request-id"),
                err.get("details"),
            )
        return resp

    # -- documents ------------------------------------------------------------------------------
    def upload(
        self, file: str | Path | BinaryIO, *, filename: str | None = None, idempotency_key: str | None = None
    ) -> dict[str, Any]:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
        if isinstance(file, str | Path):
            path = Path(file)
            with path.open("rb") as fh:
                files = {"file": (filename or path.name, fh.read())}
        else:
            files = {"file": (filename or getattr(file, "name", "document"), file.read())}
        return self._request("POST", "/v1/documents", files=files, headers=headers).json()

    def get_document(self, document_id: str) -> dict[str, Any]:
        return self._request("GET", f"/v1/documents/{document_id}").json()

    def list_documents(self, limit: int = 20, cursor: str | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        return self._request("GET", "/v1/documents", params=params).json()

    def delete_document(self, document_id: str) -> None:
        self._request("DELETE", f"/v1/documents/{document_id}")

    # -- extractions ----------------------------------------------------------------------------
    def extract(
        self,
        document_id: str,
        *,
        template: str | None = None,
        schema: dict[str, Any] | None = None,
        schema_id: str | None = None,
        rules: list[dict[str, Any]] | None = None,
        mode: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        ocr: str = "auto",
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"document_id": document_id, "ocr": ocr}
        for key, value in (
            ("template", template),
            ("schema", schema),
            ("schema_id", schema_id),
            ("rules", rules),
            ("mode", mode),
            ("provider", provider),
            ("model", model),
        ):
            if value is not None:
                body[key] = value
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
        return self._request("POST", "/v1/extractions", json=body, headers=headers).json()

    def get_extraction(self, extraction_id: str) -> dict[str, Any]:
        return self._request("GET", f"/v1/extractions/{extraction_id}").json()

    def list_extractions(
        self, limit: int = 20, cursor: str | None = None, status: str | None = None
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        if status:
            params["status"] = status
        return self._request("GET", "/v1/extractions", params=params).json()

    def cancel(self, extraction_id: str) -> dict[str, Any]:
        return self._request("POST", f"/v1/extractions/{extraction_id}/cancel").json()

    def wait(self, extraction_id: str, *, timeout: float = 300, poll_interval: float = 0.5) -> dict[str, Any]:
        """Poll until the extraction finishes. Raises TimeoutError or ExtractionFailed."""
        deadline = time.monotonic() + timeout
        while True:
            ext = self.get_extraction(extraction_id)
            if ext["status"] in TERMINAL:
                if ext["status"] != "succeeded":
                    raise ExtractionFailed(ext)
                return ext
            if time.monotonic() > deadline:
                raise TimeoutError(f"extraction {extraction_id} still {ext['status']} after {timeout}s")
            time.sleep(poll_interval)

    def result(self, extraction_id: str) -> dict[str, Any]:
        return self._request("GET", f"/v1/extractions/{extraction_id}/result").json()

    def correct(self, extraction_id: str, data: dict[str, Any]) -> dict[str, Any]:
        return self._request(
            "PUT", f"/v1/extractions/{extraction_id}/corrections", json={"data": data}
        ).json()

    def export(self, extraction_id: str, *, format: str = "json", path: str | Path | None = None) -> bytes:
        content = self._request(
            "GET", f"/v1/extractions/{extraction_id}/export", params={"format": format}
        ).content
        if path is not None:
            Path(path).write_bytes(content)
        return content

    def extract_file(self, file: str | Path, *, timeout: float = 300, **options: Any) -> dict[str, Any]:
        """Upload, extract, wait and return the full result in one call."""
        doc = self.upload(file)
        job = self.extract(doc["id"], **options)
        self.wait(job["id"], timeout=timeout)
        return self.result(job["id"])

    # -- catalog --------------------------------------------------------------------------------
    def templates(self) -> list[dict[str, Any]]:
        return self._request("GET", "/v1/templates").json()["data"]

    def create_schema(
        self, name: str, schema: dict[str, Any], *, description: str = "", rules: list | None = None
    ) -> dict[str, Any]:
        body = {"name": name, "schema": schema, "description": description, "rules": rules or []}
        return self._request("POST", "/v1/schemas", json=body).json()

    def get_schema(self, schema_id: str) -> dict[str, Any]:
        return self._request("GET", f"/v1/schemas/{schema_id}").json()

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health").json()
