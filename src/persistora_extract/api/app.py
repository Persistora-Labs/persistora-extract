"""FastAPI application factory."""

from __future__ import annotations

import logging
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import __version__
from ..accounting import load_profiles
from ..config import Settings, get_settings
from ..db import make_engine, make_session_factory, migrate
from ..errors import PersistoraError
from ..metrics import HTTP_LATENCY, HTTP_REQUESTS
from ..security.http_guard import RequestGuardMiddleware
from ..security.redact import install_log_redaction
from ..storage import LocalStorage
from .auth_routes import router as auth_router
from .batch_routes import router as batch_router
from .client_routes import router as client_router
from .deps import AppState, FailedAuthLimiter, RateLimiter, hash_key, require_auth_if_enabled
from .export_routes import router as export_router
from .routes import router
from .staff_routes import router as staff_router

log = logging.getLogger("persistora_extract.api")
_REQUEST_ID_RX = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
# Room for multipart boundaries and part headers on top of the upload limit.
MULTIPART_OVERHEAD_BYTES = 1024 * 1024

DESCRIPTION = """
Privacy-first document intelligence: upload a document, choose a template or JSON Schema,
and receive validated structured data with per-field evidence (page, supporting text,
bounding box), validation status and a heuristic quality indicator.

**Flow:** `POST /v1/documents` → `POST /v1/extractions` → poll `GET /v1/extractions/{id}` →
`GET /v1/extractions/{id}/result` or `/export?format=csv`.

Authentication (when enabled): `Authorization: Bearer <key>` or `X-API-Key: <key>`.
Errors share one shape: `{"error": {"code", "message", "request_id"}}`.
"""


def bundled_web_dir() -> Path | None:
    """The web UI shipped inside release wheels (``persistora_extract/web``), if present."""
    path = Path(__file__).resolve().parent.parent / "web"
    return path if (path / "index.html").is_file() else None


class WebStaticFiles(StaticFiles):
    """Serves the exported web UI.

    Next.js static export writes route-segment prefetch files as ``__next.<route>/<segment>.txt``
    while the client requests ``__next.<route>.<segment>.txt``; map one onto the other.

    Pages and every other file without a content hash in its name are sent with
    ``Cache-Control: no-cache``: the browser revalidates them (ETag, usually a 304) on each visit,
    so after an upgrade nobody keeps the previous version's pages. Without the header browsers
    guess a freshness lifetime from Last-Modified and can show an old page for hours. Files under
    ``_next/static/`` carry a content hash and never change, so they are cached for a year.
    """

    def file_response(self, full_path, stat_result, scope, status_code: int = 200) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        path = self.get_path(scope).replace(os.sep, "/")
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if path.startswith("_next/static/") else "no-cache"
        )
        return response

    def lookup_path(self, path: str):
        full, stat = super().lookup_path(path)
        if stat is None:
            head, name = os.path.split(path)  # Starlette passes OS-specific separators
            if name.startswith("__next.") and name.endswith(".txt") and name.count(".") >= 3:
                parts = name[: -len(".txt")].split(".")
                mapped = os.path.join(f"{parts[0]}.{parts[1]}", *parts[2:-1], parts[-1] + ".txt")
                return super().lookup_path(os.path.join(head, mapped) if head else mapped)
        return full, stat


def _error(
    status: int, code: str, message: str, request: Request, details=None, headers=None
) -> JSONResponse:
    body = {
        "error": {"code": code, "message": message, "request_id": getattr(request.state, "request_id", None)}
    }
    if details:
        body["error"]["details"] = details
    return JSONResponse(status_code=status, content=body, headers=headers)


def create_app(settings: Settings | None = None, *, start_worker: bool | None = None) -> FastAPI:
    settings = settings or get_settings()
    install_log_redaction()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    # A broken profile file stops the server here, with the reason, instead of at export time.
    export_profiles = load_profiles(settings.export_profiles_file)
    url = settings.resolved_database_url
    migrate(url)
    engine = make_engine(url)
    Session = make_session_factory(engine)
    storage = LocalStorage(settings.data_dir / "files")
    app_state = AppState(
        settings=settings,
        Session=Session,
        storage=storage,
        rate_limiter=RateLimiter(settings.rate_limit_per_minute),
        bootstrap_hashes={hash_key(k): t for t, k in settings.bootstrap_keys()},
        export_profiles=export_profiles,
        auth_failures=FailedAuthLimiter(settings.auth_failures_per_minute),
    )
    for warning in settings.security_warnings():
        log.warning(warning)
    run_worker = settings.worker_enabled if start_worker is None else start_worker

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        worker = None
        if run_worker:
            from ..worker import JobWorker

            worker = JobWorker(settings, Session, storage)
            worker.start()
            app_state.worker = worker
        try:
            yield
        finally:
            if worker is not None:
                worker.stop()
            engine.dispose()

    app = FastAPI(
        title="Persistora Extract API",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
        license_info={"name": "Apache-2.0", "url": "https://www.apache.org/licenses/LICENSE-2.0"},
    )
    app.state.persistora = app_state

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "X-API-Key", "Content-Type", "Idempotency-Key", "X-Request-ID"],
            expose_headers=[
                "X-Request-ID",
                "Location",
                "Idempotent-Replayed",
                "Retry-After",
                "Batch-Duplicate",
            ],
        )

    # Host allow-list, cross-origin write check and streaming body limit. Added after CORS and
    # before request_context, so it runs inside request_context (request ID, security headers).
    app.add_middleware(
        RequestGuardMiddleware,
        allowed_hosts=settings.allowed_host_list,
        cors_origins=settings.cors_origin_list,
        max_body_bytes=settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES,
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id", "")
        request.state.request_id = rid if _REQUEST_ID_RX.match(rid) else uuid.uuid4().hex
        started = time.perf_counter()
        response = await call_next(request)
        route = request.scope.get("route")
        route_path = getattr(route, "path", "unmatched")
        HTTP_REQUESTS.labels(request.method, route_path, str(response.status_code)).inc()
        HTTP_LATENCY.labels(request.method, route_path).observe(time.perf_counter() - started)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if not request.url.path.startswith(("/docs", "/redoc")):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                "script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'",
            )
        return response

    @app.exception_handler(PersistoraError)
    async def persistora_error(request: Request, exc: PersistoraError):
        headers = None
        if exc.code == "rate_limited":
            headers = {"Retry-After": str(exc.details.get("retry_after_seconds", 1))}
        return _error(exc.status_code, exc.code, exc.message, request, exc.details or None, headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        errs = [
            {"loc": [str(p) for p in e.get("loc", [])], "message": e.get("msg", "")}
            for e in exc.errors()[:20]
        ]
        return _error(422, "invalid_request", "Request validation failed", request, {"errors": errs})

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = {404: "not_found", 405: "method_not_allowed", 413: "file_too_large"}.get(
            exc.status_code, "http_error"
        )
        return _error(exc.status_code, code, str(exc.detail), request)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # pragma: no cover - safety net
        log.exception("unhandled error")
        return _error(500, "internal_error", "Internal server error", request)

    @app.get("/health", tags=["system"])
    def health():
        """Liveness: the process is up."""
        return {"status": "ok", "version": __version__}

    @app.get("/ready", tags=["system"])
    def ready():
        """Readiness: database reachable, storage writable, worker running (if enabled).

        The worker counts as running only when every job thread is alive and coming round its
        loop and the maintenance thread is alive (``worker_threads`` gives the counts)."""
        checks: dict[str, object] = {"database": False, "storage": False, "worker": None}
        try:
            with Session() as s:
                s.execute(text("SELECT 1"))
            checks["database"] = True
        except Exception:
            checks["database"] = False
        checks["storage"] = storage.check_writable()
        if run_worker:
            w = app_state.worker
            checks["worker"] = bool(w is not None and w.alive)  # type: ignore[attr-defined]
            if w is not None:
                checks["worker_threads"] = w.health()  # type: ignore[attr-defined]
        ok = checks["database"] and checks["storage"] and checks["worker"] is not False
        return JSONResponse(
            status_code=200 if ok else 503,
            content={"status": "ready" if ok else "not_ready", "checks": checks},
        )

    @app.get("/metrics", tags=["system"], include_in_schema=True)
    def metrics(_: None = Depends(require_auth_if_enabled)):
        """Prometheus metrics. Needs an API key when authentication is on."""
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    app.include_router(router)
    app.include_router(batch_router)
    app.include_router(client_router)
    app.include_router(auth_router)
    app.include_router(export_router)
    app.include_router(staff_router)

    web_dir = settings.web_dir or bundled_web_dir()
    if web_dir and Path(web_dir).is_dir():
        app.mount("/", WebStaticFiles(directory=str(web_dir), html=True), name="web")
    else:

        @app.get("/", include_in_schema=False)
        def root():
            return {
                "name": "Persistora Extract",
                "version": __version__,
                "docs": "/docs",
                "health": "/health",
            }

    return app
