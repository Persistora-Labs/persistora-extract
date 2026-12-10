"""The firm's team (/v1/staff, owners only) and the getting-started checklist (/v1/onboarding).

An owner invites colleagues with a role and clients, sees who has set up their sign-in, sends a
new link when an invitation expired or a password is forgotten, changes a role or the clients,
and disables an account. Everything is limited to the owner's own firm: another firm's account
answers 404. The invitation token is returned once, to the owner who made it, to pass on to the
person; only its hash is stored. Persistora sends no e-mail.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from .. import staff as staff_accounts
from ..access import ROLES
from ..db import (
    Batch,
    BatchItem,
    Client,
    ExportRecord,
    ReviewEvent,
    StaffAccount,
    StaffClientAccess,
    as_utc,
    utcnow,
)
from ..errors import Conflict, InvalidRequest
from . import scope
from .deps import access, actor, get_tenant, state
from .schemas import ErrorResponse

router = APIRouter(
    prefix="/v1",
    tags=["team"],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
    },
)


class StaffInviteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=254)
    display_name: str = Field(min_length=1, max_length=100)
    role: str = Field(description="owner, approver or preparer")
    client_ids: list[str] | None = Field(
        default=None,
        max_length=500,
        description="Limit the person to these clients; omit or [] for every client",
    )
    days: int = Field(default=staff_accounts.INVITE_DAYS, ge=1, le=30)


class StaffUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str | None = None
    all_clients: bool | None = None
    client_ids: list[str] | None = Field(default=None, max_length=500)
    disabled: bool | None = None


class ReinviteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: int = Field(default=staff_accounts.INVITE_DAYS, ge=1, le=30)


def _owner(request: Request) -> None:
    if not state(request).settings.auth_enabled:
        raise InvalidRequest(
            "This server runs without sign-in (authentication is off), so it has no team",
            code="auth_disabled",
        )
    scope.require(request, "staff.manage")


def staff_state(a: StaffAccount) -> str:
    if a.disabled_at:
        return "disabled"
    if a.password_hash:
        return "active"
    expires = as_utc(a.invite_expires_at)
    if expires is not None and expires > utcnow():
        return "invited"
    return "invitation_expired"


def _staff_out(s, a: StaffAccount) -> dict[str, Any]:
    ids = sorted(staff_accounts.client_ids_of(s, a) or [])
    names = dict(s.execute(select(Client.id, Client.name).where(Client.id.in_(ids))).all()) if ids else {}
    return {
        "object": "staff",
        "id": a.id,
        "email": a.email,
        "display_name": a.display_name,
        "role": a.role,
        "all_clients": bool(a.all_clients),
        "clients": [{"id": i, "name": names.get(i)} for i in ids],
        "state": staff_state(a),
        "invite_expires_at": as_utc(a.invite_expires_at).isoformat() if a.invite_expires_at else None,
        "activated_at": as_utc(a.activated_at).isoformat() if a.activated_at else None,
        "last_sign_in_at": as_utc(a.last_sign_in_at).isoformat() if a.last_sign_in_at else None,
        "created_at": as_utc(a.created_at).isoformat(),  # type: ignore[union-attr]
    }


def _invitation_out(request: Request, inv: staff_accounts.Invitation) -> dict[str, Any]:
    path = f"/invite/#token={inv.token}"
    base = state(request).settings.public_url.strip().rstrip("/")
    return {
        "token": inv.token,
        "path": path,
        "url": f"{base}{path}" if base else None,
        "expires_at": as_utc(inv.expires_at).isoformat(),  # type: ignore[union-attr]
    }


def _client_ids(s, tenant: str, ids: list[str] | None) -> list[str]:
    """Client ids of this firm only (a name or another firm's id is refused, not resolved)."""
    out = []
    for cid in ids or []:
        c = s.get(Client, cid)
        if c is None or c.tenant_id != tenant:
            raise InvalidRequest("Unknown client", code="unknown_client", details={"client_id": cid})
        out.append(c.id)
    return out


@router.get("/staff")
def list_team(request: Request, tenant: str = Depends(get_tenant)):
    """The firm's staff accounts with their role, clients and state (active, invited,
    invitation_expired, disabled). Never passwords or tokens."""
    _owner(request)
    with state(request).Session() as s:
        rows = s.scalars(
            select(StaffAccount).where(StaffAccount.tenant_id == tenant).order_by(StaffAccount.created_at)
        ).all()
        return {"object": "list", "data": [_staff_out(s, a) for a in rows], "roles": list(ROLES)}


@router.post("/staff", status_code=201)
def invite_staff(request: Request, body: StaffInviteIn, tenant: str = Depends(get_tenant)):
    """Invite a colleague. Returns the account and, once, its invitation link to pass on to that
    person (it works for ``days`` days, once)."""
    _owner(request)
    with state(request).Session() as s:
        ids = _client_ids(s, tenant, body.client_ids)
    inv = staff_accounts.invite(
        state(request).Session,
        tenant,
        body.email,
        body.display_name,
        body.days,
        role=body.role,
        clients=ids,
        invited_by=actor(request).id,
    )
    with state(request).Session() as s:
        acct = s.get(StaffAccount, inv.staff.id)
        return {**_staff_out(s, acct), "invitation": _invitation_out(request, inv)}


@router.patch("/staff/{staff_id}")
def update_staff(request: Request, staff_id: str, body: StaffUpdateIn, tenant: str = Depends(get_tenant)):
    """Change a colleague's role or clients, or disable / enable the account. Disabling ends
    every sign-in of the account at once. The firm keeps at least one enabled owner (409
    last_owner). Changes apply to the person's next request; no new sign-in is needed."""
    _owner(request)
    st = state(request)
    sent = body.model_fields_set
    if body.all_clients is False and not body.client_ids:
        raise InvalidRequest("Give the person at least one client, or every client", code="no_clients")
    with st.Session() as s:
        ids = _client_ids(s, tenant, body.client_ids) if "client_ids" in sent else None
    if sent & {"role", "all_clients", "client_ids"}:
        staff_accounts.update_access(
            st.Session,
            staff_id,
            tenant=tenant,
            role=body.role if "role" in sent else None,
            clients=ids,
            all_clients=body.all_clients if "all_clients" in sent else (False if ids else None),
        )
    if "disabled" in sent and body.disabled is not None:
        if body.disabled and staff_id == actor(request).id:
            raise Conflict("You cannot disable your own account", code="cannot_disable_self")
        staff_accounts.set_disabled(st.Session, staff_id, body.disabled, tenant=tenant)
    with st.Session() as s:
        acct = s.get(StaffAccount, staff_id)
        return _staff_out(s, acct)


@router.post("/staff/{staff_id}/invitation", status_code=201)
def new_invitation(request: Request, staff_id: str, body: ReinviteIn, tenant: str = Depends(get_tenant)):
    """A new invitation link for a colleague: for an expired invitation, a lost link or a
    forgotten password. The previous link stops working; a current password keeps working until
    the new link is used."""
    _owner(request)
    inv = staff_accounts.reinvite(state(request).Session, staff_id, body.days, tenant=tenant)
    with state(request).Session() as s:
        acct = s.get(StaffAccount, inv.staff.id)
        return {**_staff_out(s, acct), "invitation": _invitation_out(request, inv)}


@router.get("/onboarding")
def onboarding(request: Request, response: Response, tenant: str = Depends(get_tenant)):
    """The getting-started checklist of the firm, from invitation to first export: which steps
    are done, counted inside what the caller may see. Read-only."""
    response.headers["Cache-Control"] = "no-store"
    acc = access(request)
    with state(request).Session() as s:
        staff_q = select(func.count()).select_from(StaffAccount).where(StaffAccount.tenant_id == tenant)
        team = s.scalar(staff_q) or 0
        team_ready = s.scalar(staff_q.where(StaffAccount.password_hash.is_not(None))) or 0

        clients_q = select(func.count()).select_from(Client).where(Client.tenant_id == tenant)
        batches_q = select(Batch.id).where(Batch.tenant_id == tenant)
        if acc.client_ids is not None:
            clients_q = clients_q.where(Client.id.in_(list(acc.client_ids)))
            batches_q = batches_q.where(Batch.client_id.in_(list(acc.client_ids)))
        clients = s.scalar(clients_q) or 0
        batch_ids = batches_q.subquery()
        files = (
            s.scalar(
                select(func.count())
                .select_from(BatchItem)
                .where(BatchItem.batch_id.in_(select(batch_ids.c.id)), BatchItem.document_id.is_not(None))
            )
            or 0
        )
        ext_ids = select(BatchItem.extraction_id).where(BatchItem.batch_id.in_(select(batch_ids.c.id)))
        corrected = (
            s.scalar(
                select(func.count())
                .select_from(ReviewEvent)
                .where(ReviewEvent.extraction_id.in_(ext_ids), ReviewEvent.kind == "correction")
            )
            or 0
        )
        approved = (
            s.scalar(
                select(func.count())
                .select_from(ReviewEvent)
                .where(ReviewEvent.extraction_id.in_(ext_ids), ReviewEvent.kind == "approval")
            )
            or 0
        )
        exports_q = select(func.count()).select_from(ExportRecord).where(ExportRecord.tenant_id == tenant)
        if acc.client_ids is not None:
            exports_q = exports_q.where(ExportRecord.client_id.in_(list(acc.client_ids)))
        exports = s.scalar(exports_q) or 0
        limited = (
            s.scalar(
                select(func.count(func.distinct(StaffClientAccess.staff_id))).where(
                    StaffClientAccess.tenant_id == tenant
                )
            )
            or 0
        )
    steps = [
        {
            "id": "invite_team",
            "title": "Invite a reviewer",
            "done": team >= 2,
            "detail": f"{team} staff account(s), {team_ready} signed in",
            "href": "/team/",
            "who": "owner",
        },
        {
            "id": "add_client",
            "title": "Add a client",
            "done": clients > 0,
            "detail": f"{clients} client(s)",
            "href": "/clients/",
            "who": "owner",
        },
        {
            "id": "upload_batch",
            "title": "Upload a batch of supplier invoices",
            "done": files > 0,
            "detail": f"{files} file(s)",
            "href": "/batches/",
            "who": "any",
        },
        {
            "id": "review",
            "title": "Check the evidence and correct what is wrong",
            "done": corrected > 0 or approved > 0,
            "detail": f"{corrected} correction(s)",
            "href": "/batches/",
            "who": "any",
        },
        {
            "id": "approve",
            "title": "Approve the bills",
            "done": approved > 0,
            "detail": f"{approved} approval(s)",
            "href": "/batches/",
            "who": "approver",
        },
        {
            "id": "export",
            "title": "Export for your accounting system",
            "done": exports > 0,
            "detail": f"{exports} export(s)",
            "href": "/batches/",
            "who": "approver",
        },
    ]
    return {
        "object": "onboarding",
        "steps": steps,
        "done": all(st["done"] for st in steps),
        "team": {"accounts": team, "signed_in": team_ready, "client_limited": limited},
    }
