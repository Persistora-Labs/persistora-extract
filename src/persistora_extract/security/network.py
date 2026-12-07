"""Outbound network policy for AI providers.

In local-only mode (the default) every provider request must target a loopback, private or
link-local address. The check runs on each request inside the HTTP client, so redirects or a
misconfigured base URL cannot leak a document to the internet.

In local-only mode provider clients also ignore proxy settings from the environment
(``HTTP_PROXY``, ``HTTPS_PROXY``, ``ALL_PROXY``, the Windows system proxy) and ``.netrc``: the
guard checks the provider's host, so a proxy would otherwise carry document text to a machine the
check never saw. With ``PERSISTORA_LOCAL_ONLY=false`` cloud traffic is allowed, and the proxy
settings are honoured so that networks which require a proxy can still reach a cloud provider.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

import httpx

from ..errors import LocalOnlyViolation


def _is_private_ip(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def is_local_host(host: str) -> bool:
    if not host:
        return False
    host = host.strip("[]")
    if host == "localhost" or host.endswith(".localhost"):
        return True
    if _is_private_ip(host):
        return True
    try:
        infos = socket.getaddrinfo(host, None)
    except (OSError, UnicodeError):
        return False
    addrs = {info[4][0] for info in infos}
    return bool(addrs) and all(_is_private_ip(a.split("%")[0]) for a in addrs)


def is_local_url(url: str) -> bool:
    return is_local_host(urlparse(url).hostname or "")


def local_only_guard(request: httpx.Request) -> None:
    host = request.url.host
    if not is_local_host(host):
        raise LocalOnlyViolation(
            f"Local-only mode blocks outbound requests to '{host}'. "
            "Set PERSISTORA_LOCAL_ONLY=false to allow cloud providers."
        )


def make_http_client(
    *, local_only: bool, timeout: float, transport: httpx.BaseTransport | None = None
) -> httpx.Client:
    hooks = {"request": [local_only_guard]} if local_only else {}
    return httpx.Client(
        timeout=timeout,
        event_hooks=hooks,
        transport=transport,
        follow_redirects=False,
        # Local-only: never route provider traffic through an environment/system proxy.
        trust_env=not local_only,
    )
