"""Staff sign-in: accept an invitation, sign in and out, and say who is signed in.

Accounts are created by an operator (``persistora-extract staff invite``, for a firm's first
owner) or by the firm's owner (POST /v1/staff). The tokens returned here are sent like API keys
(``Authorization: Bearer``).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import staff as staff_accounts
from ..access import ROLE_LABELS
from ..db import Client, StaffAccount, as_utc
from ..errors import InvalidRequest, NotFound, Unauthorized
from .deps import actor, get_tenant, state

router = APIRouter(prefix="/v1/auth", tags=["auth"])


class SignInIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=staff_accounts.MAX_PASSWORD)


class InvitationIn(BaseModel):
    token: str = Field(min_length=1, max_length=200)


class AcceptInviteIn(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    password: str = Field(max_length=staff_accounts.MAX_PASSWORD)
    display_name: str | None = Field(default=None, max_length=100)


def _staff_out(acct: StaffAccount) -> dict[str, Any]:
    return {
        "id": acct.id,
        "email": acct.email,
        "display_name": acct.display_name,
        "tenant": acct.tenant_id,
        "role": acct.role,
    }


def _signed_in_out(out: staff_accounts.SignedIn) -> dict[str, Any]:
    return {
        "object": "staff_session",
        "token": out.token,
        "expires_at": as_utc(out.session.expires_at).isoformat(),  # type: ignore[union-attr]
        "staff": _staff_out(out.staff),
    }


def _limit(request: Request) -> tuple[Any, str]:
    st = state(request)
    if not st.settings.auth_enabled:
        raise InvalidRequest("This server runs without sign-in (authentication is off)", code="auth_disabled")
    client = request.client.host if request.client else "local"
    limiter = st.auth_failures
    if limiter is not None:
        limiter.check(f"ip:{client}")
    return limiter, f"ip:{client}"


@router.post("/sign-in")
def sign_in(request: Request, body: SignInIn):
    """Sign in with an e-mail address and password. Returns a session token for the
    Authorization header; it lasts PERSISTORA_STAFF_SESSION_HOURS. Wrong attempts count against
    the same per-address budget as wrong API keys."""
    limiter, client = _limit(request)
    st = state(request)
    try:
        out = staff_accounts.sign_in(st.Session, body.email, body.password, st.settings.staff_session_hours)
    except Unauthorized:
        if limiter is not None:
            limiter.record_failure(client)
        raise
    return _signed_in_out(out)


@router.post("/invitation")
def describe_invitation(request: Request, body: InvitationIn):
    """Who an invitation is for (e-mail, name, firm and expiry), to show before a password is
    chosen. The token travels in the body, never in a URL, so it stays out of access logs."""
    limiter, client = _limit(request)
    try:
        acct = staff_accounts.describe_invite(state(request).Session, body.token)
    except NotFound:
        if limiter is not None:
            limiter.record_failure(client)
        raise
    return {
        "object": "staff_invitation",
        "email": acct.email,
        "display_name": acct.display_name,
        "tenant": acct.tenant_id,
        "role": acct.role,
        "role_label": ROLE_LABELS.get(acct.role, acct.role),
        "expires_at": as_utc(acct.invite_expires_at).isoformat(),  # type: ignore[union-attr]
        "password_min_length": staff_accounts.MIN_PASSWORD,
    }


@router.post("/accept-invite")
def accept_invite(request: Request, body: AcceptInviteIn):
    """Choose a password with an invitation token (usable once) and sign in. Any earlier
    sign-in of the account ends."""
    limiter, client = _limit(request)
    st = state(request)
    try:
        out = staff_accounts.accept_invite(
            st.Session, body.token, body.password, st.settings.staff_session_hours, body.display_name
        )
    except NotFound:
        if limiter is not None:
            limiter.record_failure(client)
        raise
    return _signed_in_out(out)


@router.post("/sign-out", status_code=204)
def sign_out(request: Request, _: str = Depends(get_tenant)):
    """End this staff sign-in. With an API key there is nothing to end: 204 all the same."""
    who = actor(request)
    if who.session_id:
        staff_accounts.sign_out(state(request).Session, who.session_id)
    return Response(status_code=204)


@router.get("/me")
def me(request: Request, tenant: str = Depends(get_tenant)):
    """Who this request is from: a signed-in staff account, an API key, or a local install
    without authentication. Approvals, corrections and exports are recorded under this name."""
    who = actor(request)
    acc = who.access
    out: dict[str, Any] = {
        "object": "identity",
        "tenant": tenant,
        "type": who.type,
        "name": who.name,
        # owner / approver / preparer for staff; api_key or local (full workspace access) otherwise
        "role": acc.role,
        "permissions": acc.permissions(),
        "all_clients": acc.all_clients,
        "clients": [],
    }
    if acc.client_ids is not None:
        with state(request).Session() as s:
            rows = s.execute(
                select(Client.id, Client.name)
                .where(Client.id.in_(list(acc.client_ids)), Client.tenant_id == tenant)
                .order_by(Client.name)
            ).all()
        out["clients"] = [{"id": i, "name": n} for i, n in rows]
    if who.is_staff:
        out["staff"] = {"id": who.id, "email": who.email, "display_name": who.name}
        out["session_expires_at"] = as_utc(who.session_expires_at).isoformat()  # type: ignore[union-attr]
    elif who.type == "api_key":
        out["api_key"] = {"id": who.id, "name": who.name}
    return out
