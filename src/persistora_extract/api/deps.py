"""API dependencies: authentication, tenancy, rate limiting and idempotency."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .. import staff as staff_accounts
from ..access import FULL, LOCAL, Access
from ..config import Settings
from ..db import ApiKey, IdempotencyRecord
from ..errors import Conflict, InvalidRequest, RateLimited, Unauthorized
from ..storage import Storage, validate_tenant

KEY_PREFIX = "pex_"


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def generate_api_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def create_api_key(session_factory: sessionmaker, tenant: str, name: str = "") -> tuple[str, ApiKey]:
    validate_tenant(tenant)
    key = generate_api_key()
    record = ApiKey(tenant_id=tenant, name=name[:200], key_hash=hash_key(key), prefix=key[:8])
    with session_factory() as s:
        s.add(record)
        s.commit()
    return key, record


@dataclass
class AppState:
    settings: Settings
    Session: sessionmaker
    storage: Storage
    rate_limiter: RateLimiter
    bootstrap_hashes: dict[str, str]  # sha256(key) -> tenant
    worker: object | None = None
    export_profiles: dict = field(default_factory=dict)  # name -> accounting.Profile
    auth_failures: FailedAuthLimiter | None = None


class RateLimiter:
    """In-process token bucket per client. For multi-instance deployments use a gateway."""

    def __init__(self, per_minute: int):
        self.capacity = max(1, per_minute)
        self.rate = self.capacity / 60.0
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def check(self, client: str) -> None:
        now = time.monotonic()
        with self._lock:
            tokens, last = self._buckets.get(client, (float(self.capacity), now))
            tokens = min(self.capacity, tokens + (now - last) * self.rate)
            if tokens < 1:
                retry = int((1 - tokens) / self.rate) + 1
                self._buckets[client] = (tokens, now)
                raise RateLimited("Rate limit exceeded", details={"retry_after_seconds": retry})
            self._buckets[client] = (tokens - 1, now)
            if len(self._buckets) > 50_000:  # bound memory
                self._buckets.clear()


class FailedAuthLimiter:
    """Budget of wrong API keys per client IP (token bucket, ``per_minute`` refills per minute).

    The budget is checked *before* a key is verified: once an address has used it up, every
    keyed request from it is refused until tokens refill, so a correct guess cannot be told
    apart from a wrong one. Requests without any key do not count. ``per_minute <= 0`` disables it.
    """

    def __init__(self, per_minute: int):
        self.enabled = per_minute > 0
        self.capacity = float(max(1, per_minute))
        self.rate = self.capacity / 60.0
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def _tokens(self, client: str, now: float) -> float:
        tokens, last = self._buckets.get(client, (self.capacity, now))
        return min(self.capacity, tokens + (now - last) * self.rate)

    def check(self, client: str) -> None:
        if not self.enabled:
            return
        now = time.monotonic()
        with self._lock:
            tokens = self._tokens(client, now)
        if tokens < 1:
            retry = int((1 - tokens) / self.rate) + 1
            raise RateLimited(
                "Too many requests with an invalid API key from this address",
                details={"retry_after_seconds": retry},
            )

    def record_failure(self, client: str) -> None:
        if not self.enabled:
            return
        now = time.monotonic()
        with self._lock:
            if len(self._buckets) > 50_000:  # bound memory
                self._buckets.clear()
            self._buckets[client] = (self._tokens(client, now) - 1, now)


@dataclass(frozen=True)
class Actor:
    """Who is making a request, for attribution of approvals, corrections and exports.

    ``type`` is "staff" (a signed-in staff account: ``id`` its id, ``name`` its display name,
    ``email`` its address), "api_key" (``id`` the key record, or None for a key from
    PERSISTORA_API_KEYS; ``name`` the key's label) or "local" (authentication is off).
    ``session_id`` is the staff session, for signing out.
    """

    type: str
    id: str | None = None
    name: str | None = None
    email: str | None = None
    session_id: str | None = None
    session_expires_at: datetime | None = None
    access: Access = FULL

    @property
    def is_staff(self) -> bool:
        return self.type == "staff"

    def event_fields(self) -> dict[str, str | None]:
        """actor_type and actor_id for a review event or export record (None when local)."""
        if self.type == "local":
            return {"actor_type": None, "actor_id": None}
        return {"actor_type": self.type, "actor_id": self.id}


LOCAL_ACTOR = Actor("local", access=LOCAL)


def actor(request: Request) -> Actor:
    """The caller of a request that went through get_tenant."""
    return getattr(request.state, "actor", LOCAL_ACTOR)


def access(request: Request) -> Access:
    """What the caller of a request that went through get_tenant may do (role and clients)."""
    return actor(request).access


def state(request: Request) -> AppState:
    return request.app.state.persistora


def _bearer(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def _extract_key(request: Request) -> str | None:
    bearer = _bearer(request)
    if bearer:
        return bearer
    return request.headers.get("x-api-key")


def get_tenant(request: Request) -> str:
    st = state(request)
    client = request.client.host if request.client else "local"
    if not st.settings.auth_enabled:
        tenant = "default"
        st.rate_limiter.check(f"ip:{client}")
        request.state.tenant = tenant
        request.state.actor = LOCAL_ACTOR
        return tenant
    key = _extract_key(request)
    # A staff session token is read from the Authorization header only; an API key from either.
    bearer = _bearer(request)
    if not key:
        raise Unauthorized(
            "Missing API key or sign-in. Send 'Authorization: Bearer <key or session token>' or 'X-API-Key'."
        )
    failures = st.auth_failures
    if failures is not None:
        failures.check(f"ip:{client}")
    try:
        if bearer and bearer.startswith(staff_accounts.SESSION_PREFIX):
            tenant, who = _tenant_for_session(st, bearer)
        else:
            tenant, who = _tenant_for_key(st, key)
    except Unauthorized as exc:
        # An ended sign-in is not a guess (session tokens carry 256 random bits): a stale browser
        # tab polling with one must not use up the wrong-key budget of a shared office address.
        if failures is not None and exc.code != "session_expired":
            failures.record_failure(f"ip:{client}")
        raise
    st.rate_limiter.check(f"tenant:{tenant}")
    request.state.tenant = tenant
    request.state.actor = who
    return tenant


def require_auth_if_enabled(request: Request) -> None:
    """For system endpoints (e.g. /metrics): require a valid key when authentication is on."""
    if state(request).settings.auth_enabled:
        get_tenant(request)


def _tenant_for_session(st: AppState, token: str) -> tuple[str, Actor]:
    """The tenant and caller for a staff session token (sent as Authorization: Bearer)."""
    found = staff_accounts.session_for(st.Session, token)
    if found is not None:
        acct, sess, acc = found
        return acct.tenant_id, Actor(
            "staff",
            acct.id,
            acct.display_name,
            acct.email,
            session_id=sess.id,
            session_expires_at=sess.expires_at,
            access=acc,
        )
    raise Unauthorized("Your sign-in has ended. Sign in again.", code="session_expired")


def _tenant_for_key(st: AppState, key: str) -> tuple[str, Actor]:
    """The tenant and caller for an API key (PERSISTORA_API_KEYS or a created key)."""
    digest = hash_key(key)
    tenant = None
    for known, t in st.bootstrap_hashes.items():
        if hmac.compare_digest(known, digest):
            tenant = t
    if tenant is not None:
        return tenant, Actor("api_key", None, f"API key of {tenant}")
    with st.Session() as s:
        rec = s.scalar(select(ApiKey).where(ApiKey.key_hash == digest, ApiKey.revoked_at.is_(None)))
    if rec is None:
        raise Unauthorized("Invalid API key")
    return rec.tenant_id, Actor("api_key", rec.id, rec.name or f"API key {rec.prefix}…")


# --- idempotency ---------------------------------------------------------------------------


def idempotency_key(request: Request) -> str | None:
    key = request.headers.get("idempotency-key")
    if key is None:
        return None
    key = key.strip()
    if not key or len(key) > 255:
        raise InvalidRequest("Idempotency-Key must be 1-255 characters")
    return key


def find_idempotent(s: Session, tenant: str, endpoint: str, key: str, request_hash: str) -> str | None:
    rec = s.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.tenant_id == tenant,
            IdempotencyRecord.endpoint == endpoint,
            IdempotencyRecord.key == key,
        )
    )
    if rec is None:
        return None
    if rec.request_hash != request_hash:
        raise Conflict("Idempotency-Key was already used with a different request body")
    return rec.resource_id


def save_idempotent(
    s: Session, tenant: str, endpoint: str, key: str, request_hash: str, resource_id: str
) -> None:
    s.add(
        IdempotencyRecord(
            tenant_id=tenant, endpoint=endpoint, key=key, request_hash=request_hash, resource_id=resource_id
        )
    )


# --- pagination ----------------------------------------------------------------------------


def encode_cursor(created_at: datetime, ident: str) -> str:
    raw = f"{created_at.isoformat()}|{ident}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        ts, ident = base64.urlsafe_b64decode(padded.encode()).decode().split("|", 1)
        return datetime.fromisoformat(ts), ident
    except Exception as exc:
        raise InvalidRequest("Invalid pagination cursor") from exc
