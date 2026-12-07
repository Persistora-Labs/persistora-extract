"""Regression tests for the beta security review: Host allow-list (DNS rebinding), cross-origin
writes, auth turned on by API keys, streaming body limit, failed-auth rate limit, provider proxies,
ZIP/text limits in office parsers, /metrics auth, log redaction, model names in URLs, CORS PATCH
and short bootstrap keys."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from persistora_extract.config import Settings
from persistora_extract.errors import InvalidRequest, ProviderError
from tests.conftest import make_client, upload

KEY = "acme-key-0123456789abcdef"


def err(resp):
    body = resp.json()
    assert set(body) == {"error"}, body
    assert body["error"]["request_id"] == resp.headers["x-request-id"]
    return body["error"]


def base_settings(tmp_path, **kw) -> Settings:
    values = dict(
        data_dir=tmp_path / "data",
        isolation="thread",
        rate_limit_per_minute=10_000,
        cors_origins="",
        _env_file=None,
    )
    values.update(kw)
    return Settings(**values)


# --- 3. Provider requests never use an environment proxy --------------------------------------


class _Recorder(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802 - http.server API
        length = int(self.headers.get("content-length") or 0)
        self.server.seen.append((self.path, self.rfile.read(length)))  # type: ignore[attr-defined]
        body = json.dumps(
            {"model": "m", "message": {"content": json.dumps({"invoice_number": "INV-1"})}}
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def _server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Recorder)
    srv.seen = []  # type: ignore[attr-defined]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_provider_requests_ignore_proxy_environment(monkeypatch):
    from persistora_extract.providers import get_provider

    target, proxy = _server(), _server()
    try:
        proxy_url = f"http://127.0.0.1:{proxy.server_address[1]}"
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            monkeypatch.setenv(name, proxy_url)
        for name in ("NO_PROXY", "no_proxy"):
            monkeypatch.delenv(name, raising=False)
        s = Settings(
            ollama_base_url=f"http://127.0.0.1:{target.server_address[1]}",
            provider_max_retries=0,
            provider_timeout_seconds=10,
            _env_file=None,
        )
        provider = get_provider("ollama", s)
        try:
            out = provider.generate_json("system", "document text", {"type": "object"})
        finally:
            provider.close()
        assert out.data == {"invoice_number": "INV-1"}
        assert proxy.seen == []  # nothing went through the proxy
        assert [p for p, _ in target.seen] == ["/api/chat"] and b"document text" in target.seen[0][1]
    finally:
        target.shutdown()
        proxy.shutdown()


# --- 7. Model names that end up in a URL path -------------------------------------------------


def test_model_names_cannot_change_provider_urls(tmp_path):
    from persistora_extract.providers import get_provider

    s = Settings(gemini_api_key="AIzaTESTKEY12345678901234567890123", local_only=False, _env_file=None)
    for model in ("../../v1/files", "gemini?alt=x", "a b", "gemini#x", "x%2F..", "m" * 200):
        with pytest.raises(InvalidRequest):
            get_provider("gemini", s, model=model)
    seen = []
    transport = httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(400, json={}))
    p = get_provider("gemini", s, model="gemini-3.5-flash-lite", transport=transport)
    with pytest.raises(ProviderError):
        p.generate_json("s", "u", {"type": "object"})
    assert seen[0].url.path == "/v1beta/models/gemini-3.5-flash-lite:generateContent"
    # Providers that send the model in the JSON body keep accepting any name.
    local = Settings(openai_compatible_base_url="http://127.0.0.1:9", _env_file=None)
    get_provider("openai_compatible", local, model="@cf/meta/llama 3").close()

    api = base_settings(tmp_path, gemini_api_key="AIzaTESTKEY12345678901234567890123", local_only=False)
    with make_client(api, start_worker=False) as c:
        doc = upload(c, "invoice.txt").json()
        body = {"document_id": doc["id"], "template": "invoice", "provider": "gemini"}
        r = c.post("/v1/extractions", json={**body, "model": "../../v1beta/files"})
        assert r.status_code == 422 and err(r)["code"] == "invalid_request"
        assert c.post("/v1/extractions", json={**body, "model": "gemini-3.5-flash-lite"}).status_code == 202
