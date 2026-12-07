"""HTTP request guards that run before routing, authentication and body parsing.

* **Host allow-list.** A web page can point its own hostname at 127.0.0.1 (DNS rebinding) and
  then read the API as "same origin". Requests are answered only when the ``Host`` header names
  an allowed host (default: localhost, 127.0.0.1, [::1]; ports are ignored).
* **Cross-origin writes.** A browser sends a multipart ``POST`` from any site without a CORS
  preflight. Unsafe methods that carry an ``Origin`` header are refused unless the origin is the
  server itself, a configured CORS origin, or a host on the allow-list. ``Origin: null`` is refused.
  Requests without ``Origin`` (curl, SDKs, server-to-server) are not affected.
* **Body limit.** Body bytes are counted as they arrive, so a chunked upload without
  ``Content-Length`` is cut off at the limit instead of being spooled to disk first.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "[::1]")
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# Liveness/readiness probes (Docker HEALTHCHECK, load balancers, Kubernetes) often use an IP
# address as Host. They return no tenant data, so they answer whatever the Host.
HOST_CHECK_EXEMPT_PATHS = frozenset({"/health", "/ready"})


class RequestBodyTooLarge(HTTPException):
    """Raised from ``receive`` once the body passes the limit; rendered as 413 ``file_too_large``."""

    def __init__(self) -> None:
        super().__init__(status_code=413, detail="Request body exceeds the upload limit")


def normalize_host(value: str | None) -> str | None:
    """Lower-case host without port: ``Example.com:8000`` -> ``example.com``, ``[::1]:80`` -> ``[::1]``.

    A bare IPv6 address (only valid in configuration) is bracketed. Returns None when malformed.
    """
    v = (value or "").strip().lower()
    if not v:
        return None
    if v.startswith("["):
        end = v.find("]")
        if end < 0:
            return None
        rest = v[end + 1 :]
        if rest and not (rest.startswith(":") and rest[1:].isdigit()):
            return None
        return v[: end + 1]
    if v.count(":") > 1:
        return f"[{v}]"
    host, sep, port = v.partition(":")
    if sep and not port.isdigit():
        return None
    host = host.rstrip(".")
    return host or None


def parse_host_list(value: str) -> list[str]:
    """Parse ``PERSISTORA_ALLOWED_HOSTS``. ``*`` allows any host; ``*.example.com`` any subdomain."""
    hosts: list[str] = []
    for item in (value or "").split(","):
        item = item.strip()
        if not item:
            continue
        if item == "*":
            hosts.append("*")
            continue
        host = normalize_host(item)
        if host:
            hosts.append(host)
    return hosts


def host_allowed(host: str, allowed: list[str]) -> bool:
    for pattern in allowed:
        if pattern == "*" or host == pattern:
            return True
        if pattern.startswith("*.") and host.endswith(pattern[1:]):
            return True
    return False


def is_loopback_name(host: str) -> bool:
    host = normalize_host(host) or ""
    return host in LOOPBACK_HOSTS or host.endswith(".localhost") or host.startswith("127.")


def origin_allowed(origin: str, host_header: str | None, cors_origins: list[str], allowed: list[str]) -> bool:
    """Whether a state-changing request from ``origin`` may proceed."""
    origin = origin.strip()
    if not origin or origin.lower() == "null":
        return False
    try:
        parts = urlsplit(origin)
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return False
    normalized = origin.rstrip("/").lower()
    cors = [o.rstrip("/").lower() for o in cors_origins]
    if "*" in cors or normalized in cors:
        return True
    netloc = parts.netloc.lower()
    if host_header and netloc == host_header.strip().lower():
        return True  # same origin, e.g. the bundled web UI
    hostname = normalize_host(netloc)
    # "*" in the Host allow-list does not mean "any origin may write"; same-origin still works.
    named = [h for h in allowed if h != "*"]
    return hostname is not None and host_allowed(hostname, named)


def _error(scope: Scope, status: int, code: str, message: str) -> JSONResponse:
    state = scope.get("state")
    request_id = state.get("request_id") if isinstance(state, dict) else None
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "request_id": request_id}},
    )


class RequestGuardMiddleware:
    """ASGI middleware applying the Host allow-list, the cross-origin write check and the body limit."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        allowed_hosts: list[str],
        cors_origins: list[str],
        max_body_bytes: int,
    ) -> None:
        self.app = app
        self.allowed_hosts = allowed_hosts
        self.check_host = "*" not in allowed_hosts
        self.cors_origins = cors_origins
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        host_header = headers.get("host")
        if self.check_host and scope.get("path") not in HOST_CHECK_EXEMPT_PATHS:
            host = normalize_host(host_header)
            if host is None or not host_allowed(host, self.allowed_hosts):
                response = _error(
                    scope,
                    400,
                    "invalid_host",
                    "Host header is not allowed. Add the hostname to PERSISTORA_ALLOWED_HOSTS.",
                )
                await response(scope, receive, send)
                return
        origin = headers.get("origin")
        if (
            origin is not None
            and scope.get("method") in UNSAFE_METHODS
            and not origin_allowed(origin, host_header, self.cors_origins, self.allowed_hosts)
        ):
            response = _error(
                scope,
                403,
                "cross_origin_blocked",
                "Cross-origin request refused. Add the origin to PERSISTORA_CORS_ORIGINS to allow it.",
            )
            await response(scope, receive, send)
            return
        length = headers.get("content-length")
        if length and length.isdigit() and int(length) > self.max_body_bytes:
            response = _error(scope, 413, "file_too_large", "Request body exceeds the upload limit")
            await response(scope, receive, send)
            return

        received = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_body_bytes:
                    raise RequestBodyTooLarge()
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except RequestBodyTooLarge:
            if response_started:
                raise
            response = _error(scope, 413, "file_too_large", "Request body exceeds the upload limit")
            await response(scope, receive, send)
