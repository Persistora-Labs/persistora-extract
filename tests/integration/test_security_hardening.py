"""Regression tests for the beta security review: Host allow-list (DNS rebinding), cross-origin
writes, auth turned on by API keys, streaming body limit, failed-auth rate limit, provider proxies,
ZIP/text limits in office parsers, /metrics auth, log redaction, model names in URLs, CORS PATCH
and short bootstrap keys."""

from __future__ import annotations

import io
import json
import logging
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from persistora_extract.config import Settings
from persistora_extract.errors import InvalidRequest, LimitExceeded, ProviderError
from tests.conftest import load_fixture, make_client, upload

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


# --- 1a. API keys turn authentication on -----------------------------------------------------


def test_api_keys_turn_authentication_on_unless_explicitly_off(tmp_path, monkeypatch, caplog):
    for name in ("PERSISTORA_AUTH_ENABLED", "PERSISTORA_API_KEYS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PERSISTORA_API_KEYS", f"acme:{KEY}")
    s = Settings(data_dir=tmp_path / "a", isolation="thread", cors_origins="", _env_file=None)
    assert s.auth_enabled is True
    assert Settings(api_keys=f"acme:{KEY}", _env_file=None).auth_enabled is True
    assert Settings(_env_file=None).auth_enabled is True  # from the environment
    with make_client(s, start_worker=False) as c:
        assert err(c.get("/v1/documents"))["code"] == "unauthorized"
        r = c.get("/v1/settings", headers={"X-API-Key": KEY})
        assert r.status_code == 200 and r.json()["auth_enabled"] is True

    # An explicit PERSISTORA_AUTH_ENABLED=false keeps authentication off, with a startup warning.
    monkeypatch.setenv("PERSISTORA_AUTH_ENABLED", "false")
    off = Settings(data_dir=tmp_path / "b", isolation="thread", cors_origins="", _env_file=None)
    assert off.auth_enabled is False
    with (
        caplog.at_level(logging.WARNING, logger="persistora_extract.api"),
        make_client(off, start_worker=False) as c,
    ):
        assert c.get("/v1/documents").status_code == 200
    assert any("PERSISTORA_AUTH_ENABLED=false" in r.getMessage() for r in caplog.records)
    assert Settings(api_keys=f"acme:{KEY}", auth_enabled=False, _env_file=None).auth_enabled is False
    monkeypatch.delenv("PERSISTORA_API_KEYS")
    monkeypatch.delenv("PERSISTORA_AUTH_ENABLED")
    assert Settings(_env_file=None).auth_enabled is False  # no keys: local default unchanged


# --- 1b. Host allow-list against DNS rebinding -------------------------------------------------


def test_foreign_host_header_is_refused(client_no_worker):
    c = client_no_worker
    upload(c, "invoice.txt")
    r = c.get("/v1/documents", headers={"Host": "attacker.example"})
    assert r.status_code == 400 and err(r)["code"] == "invalid_host"
    assert "data" not in r.json()
    assert c.get("/", headers={"Host": "attacker.example:8000"}).status_code == 400
    assert c.get("/v1/documents", headers={"Host": "localhost.attacker.example"}).status_code == 400
    for host in ("localhost", "localhost:8000", "127.0.0.1:8000", "[::1]:8000", "LOCALHOST:1"):
        r = c.get("/v1/documents", headers={"Host": host})
        assert r.status_code == 200 and len(r.json()["data"]) == 1, host
    # Probes (Docker HEALTHCHECK, load balancers) answer whatever the Host; they hold no data.
    assert c.get("/health", headers={"Host": "10.0.0.7:8000"}).status_code == 200
    assert c.get("/ready", headers={"Host": "10.0.0.7:8000"}).status_code == 200


def test_allowed_hosts_setting(tmp_path):
    s = base_settings(tmp_path, allowed_hosts="extract.firm.example, *.lan.example")
    with make_client(s, start_worker=False) as c:
        assert c.get("/v1/templates", headers={"Host": "extract.firm.example:443"}).status_code == 200
        assert c.get("/v1/templates", headers={"Host": "pc1.lan.example"}).status_code == 200
        assert c.get("/v1/templates", headers={"Host": "lan.example"}).status_code == 400
        assert c.get("/v1/templates", headers={"Host": "localhost"}).status_code == 400
    s = base_settings(tmp_path, allowed_hosts="*")
    with make_client(s, start_worker=False) as c:
        assert c.get("/v1/templates", headers={"Host": "anything.example"}).status_code == 200


# --- 1c. Cross-origin writes -------------------------------------------------------------------


def test_cross_origin_writes_are_refused(tmp_path):
    s = base_settings(tmp_path, cors_origins="https://ui.firm.example")
    files = {"file": ("a.txt", load_fixture("invoice.txt"))}
    with make_client(s, start_worker=False) as c:
        for origin in ("https://attacker.example", "null", "http://localhost.attacker.example", "file://"):
            r = c.post("/v1/documents", files=files, headers={"Origin": origin})
            assert r.status_code == 403 and err(r)["code"] == "cross_origin_blocked", origin
        r = c.delete("/v1/documents/doc_x", headers={"Origin": "https://attacker.example"})
        assert r.status_code == 403
        assert c.get("/v1/documents").json()["data"] == []
        allowed = [
            {},  # curl, SDK: no Origin
            {"Origin": "http://localhost:8000", "Host": "localhost:8000"},  # same origin (bundled UI)
            {"Origin": "http://localhost:3000"},  # `npm run dev`: hostname on the allow-list
            {"Origin": "https://ui.firm.example"},  # configured CORS origin
        ]
        for headers in allowed:
            assert c.post("/v1/documents", files=files, headers=headers).status_code == 201, headers
        # Reads are not blocked by Origin (the Host check and CORS protect them).
        assert c.get("/v1/templates", headers={"Origin": "https://attacker.example"}).status_code == 200


# --- 1e. serve warnings never stop the server --------------------------------------------------


def test_serve_warns_about_exposure_without_refusing(tmp_path, monkeypatch):
    import uvicorn
    from typer.testing import CliRunner

    from persistora_extract.cli import app
    from persistora_extract.config import get_settings

    for name in ("PERSISTORA_AUTH_ENABLED", "PERSISTORA_API_KEYS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PERSISTORA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PERSISTORA_WORKER_ENABLED", "false")
    monkeypatch.setenv("PERSISTORA_ALLOWED_HOSTS", "localhost,extract.lan")
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: calls.append(kw))
    get_settings.cache_clear()
    try:
        r = CliRunner().invoke(app, ["serve", "--host", "0.0.0.0", "--port", "8123"])
    finally:
        get_settings.cache_clear()
    assert r.exit_code == 0, r.output
    assert calls == [{"host": "0.0.0.0", "port": 8123, "log_level": "info"}]
    assert "non-loopback address" in r.output
    assert "PERSISTORA_ALLOWED_HOSTS accepts extract.lan" in r.output


# --- 2. Streaming body limit and failed-auth rate limit ---------------------------------------


def _chunked_upload(megabytes: int):
    boundary = "XB"

    def gen():
        yield (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="b.txt"\r\n\r\n'
        ).encode()
        for _ in range(megabytes):
            yield b"A" * (1024 * 1024)
        yield f"\r\n--{boundary}--\r\n".encode()

    return gen(), {"Content-Type": f"multipart/form-data; boundary={boundary}"}


@pytest.mark.parametrize("auth", [True, False])
def test_chunked_upload_is_cut_off_at_the_limit(tmp_path, monkeypatch, auth):
    import starlette.datastructures as sd

    spooled = {"bytes": 0}
    original = sd.UploadFile.write

    async def counting(self, data):
        spooled["bytes"] += len(data)
        return await original(self, data)

    monkeypatch.setattr(sd.UploadFile, "write", counting)
    extra = {"api_keys": f"acme:{KEY}"} if auth else {}
    s = base_settings(tmp_path, max_upload_mb=1, **extra)
    with make_client(s, start_worker=False) as c:
        body, headers = _chunked_upload(12)  # no Content-Length: chunked transfer
        r = c.post("/v1/documents", content=body, headers=headers)
        assert r.status_code == 413 and err(r)["code"] == "file_too_large"
    assert spooled["bytes"] <= 3 * 1024 * 1024  # 1 MB limit + 1 MB multipart overhead + one chunk


def test_failed_api_keys_are_rate_limited_per_client(tmp_path):
    s = base_settings(tmp_path, api_keys=f"acme:{KEY}", auth_failures_per_minute=3)
    with make_client(s, start_worker=False) as c:
        codes = [c.get("/v1/documents", headers={"X-API-Key": f"guess-{i}"}).status_code for i in range(3)]
        assert codes == [401, 401, 401]
        r = c.get("/v1/documents", headers={"X-API-Key": "guess-4"})
        assert r.status_code == 429 and err(r)["code"] == "rate_limited"
        assert int(r.headers["retry-after"]) >= 1
        # The budget is checked before the key: a correct guess is not distinguishable now.
        assert c.get("/v1/documents", headers={"X-API-Key": KEY}).status_code == 429
        # Requests without a key are not guesses and are not counted or blocked.
        assert c.get("/v1/documents").status_code == 401


def test_valid_keys_do_not_use_the_failure_budget(tmp_path):
    s = base_settings(tmp_path, api_keys=f"acme:{KEY}", auth_failures_per_minute=2)
    with make_client(s, start_worker=False) as c:
        assert all(c.get("/v1/documents", headers={"X-API-Key": KEY}).status_code == 200 for _ in range(10))
        assert c.get("/v1/documents", headers={"X-API-Key": "wrong"}).status_code == 401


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


def test_proxy_settings_are_honoured_only_when_cloud_providers_are_allowed():
    """Local-only clients ignore proxies (no leak); cloud mode keeps them (corporate networks)."""
    from persistora_extract.security.network import make_http_client

    with make_http_client(local_only=True, timeout=1) as local:
        assert local.trust_env is False
    with make_http_client(local_only=False, timeout=1) as cloud:
        assert cloud.trust_env is True


# --- 4. ZIP expansion and text limits in office parsers --------------------------------------


def _expanding_docx(uncompressed_mb: int) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", b" " * (uncompressed_mb * 1024 * 1024))
    return buf.getvalue()


def test_office_zip_expansion_limit_defaults_to_50_mb():
    from persistora_extract.pipeline import parse_document
    from persistora_extract.security.filetype import detect_file_type

    assert Settings(_env_file=None).max_zip_uncompressed_mb == 50
    data = _expanding_docx(60)
    assert len(data) < 1024 * 1024  # a small upload ...
    with pytest.raises(LimitExceeded):  # ... that would expand to 60 MB
        detect_file_type(data, "x.docx")
    with pytest.raises(LimitExceeded):
        parse_document(data, "x.docx", Settings(_env_file=None))


def _docx_with_text(chars: int) -> bytes:
    import docx

    document = docx.Document()
    for _ in range(chars // 100):
        document.add_paragraph("Lorem ipsum dolor sit amet " * 4)
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def test_docx_text_limit_stops_before_the_full_document_is_built(monkeypatch):
    import docx

    from persistora_extract.parsers import ParseOptions
    from persistora_extract.parsers.office import parse_docx

    data = _docx_with_text(20_000)
    assert len(parse_docx(data, ParseOptions()).pages[0].text) > 10_000

    def no_full_parse(*_a, **_k):
        raise AssertionError("python-docx built the whole document")

    monkeypatch.setattr(docx, "Document", no_full_parse)
    with pytest.raises(LimitExceeded):
        parse_docx(data, ParseOptions(max_text_chars=5_000))
    with pytest.raises(LimitExceeded):  # the archive limit is checked again in the parser
        parse_docx(data, ParseOptions(max_zip_uncompressed=1024))


def test_xlsx_text_limit_stops_while_reading():
    import openpyxl

    from persistora_extract.parsers import ParseOptions
    from persistora_extract.parsers.office import parse_xlsx

    wb = openpyxl.Workbook()
    ws = wb.active
    for i in range(400):
        ws.append([f"row {i} description text", i, "more text in this row"])
    buf = io.BytesIO()
    wb.save(buf)
    data = buf.getvalue()
    assert parse_xlsx(data, ParseOptions()).pages[0].tables
    with pytest.raises(LimitExceeded):
        parse_xlsx(data, ParseOptions(max_text_chars=5_000))


# --- 5. /metrics needs a key when authentication is on ---------------------------------------


def test_metrics_require_auth_when_enabled(tmp_path):
    s = base_settings(tmp_path, api_keys=f"acme:{KEY}")
    with make_client(s, start_worker=False) as c:
        assert err(c.get("/metrics"))["code"] == "unauthorized"
        r = c.get("/metrics", headers={"Authorization": f"Bearer {KEY}"})
        assert r.status_code == 200 and "persistora_http_requests_total" in r.text
        assert c.get("/health").status_code == 200
        assert c.get("/ready").status_code == 200


# --- 6. Log redaction for every logger and handler --------------------------------------------


class _ListHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines: list[str] = []
        self.records: list[logging.LogRecord] = []

    def emit(self, record):
        self.records.append(record)
        self.lines.append(self.format(record))


def test_log_redaction_covers_child_and_uvicorn_loggers():
    from persistora_extract.security.redact import install_log_redaction

    install_log_redaction()
    secret, pex = "sk-ABCDEFGHIJKLMNOPQRSTUV", "pex_ABCDEFGHIJKLMNOPQRSTUV"
    targets = ["persistora_extract.worker", "persistora_extract.api", "uvicorn.error", "uvicorn.access"]
    handlers = {}
    for name in targets:
        handler = _ListHandler()  # added after installation, like uvicorn's handlers
        handler.setFormatter(logging.Formatter("%(name)s %(message)s"))
        logger = logging.getLogger(name)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        handlers[name] = (logger, handler)
    try:
        logging.getLogger("persistora_extract.worker").error("provider failed with %s", secret)
        logging.getLogger("persistora_extract.api").warning(f"key {pex}")
        logging.getLogger("uvicorn.error").info("Authorization: Bearer %s", pex)
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", "/v1/x?api_key=hunter2secret", "1.1", 200
        )
        try:
            raise RuntimeError(f"upstream said {secret}")
        except RuntimeError:
            logging.getLogger("persistora_extract.worker").exception("job crashed")
        output = "\n".join(line for _, h in handlers.values() for line in h.lines)
        for value in (secret, pex, "hunter2secret"):
            assert value not in output
        assert output.count("[REDACTED]") >= 5
        access = handlers["uvicorn.access"][1].records[0]
        assert len(access.args) == 5  # uvicorn's access formatter unpacks the arguments
    finally:
        for logger, handler in handlers.values():
            logger.removeHandler(handler)
            logger.setLevel(logging.NOTSET)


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


# --- 8. CORS preflight for PATCH ---------------------------------------------------------------


def test_cors_preflight_allows_patch(tmp_path):
    s = base_settings(tmp_path, cors_origins="http://localhost:3000")
    with make_client(s, start_worker=False) as c:
        r = c.options(
            "/v1/clients/cl_x",
            headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "PATCH"},
        )
        assert r.status_code == 200
        assert "PATCH" in r.headers["access-control-allow-methods"]


# --- 9. Short bootstrap keys -----------------------------------------------------------------


def test_short_bootstrap_keys_warn_but_work(tmp_path, caplog):
    s = base_settings(tmp_path, api_keys=f"acme:short-key,globex:{KEY}")
    with (
        caplog.at_level(logging.WARNING, logger="persistora_extract.api"),
        make_client(s, start_worker=False) as c,
    ):
        assert c.get("/v1/documents", headers={"X-API-Key": "short-key"}).status_code == 200
    messages = [r.getMessage() for r in caplog.records]
    assert any("'acme'" in m and "16 characters" in m for m in messages), messages
    assert not any("globex" in m for m in messages)
    assert all("short-key" not in m for m in messages)  # the key itself is never logged
