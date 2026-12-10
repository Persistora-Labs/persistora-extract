"""Client API (/v1/clients): one workspace per client of a bookkeeping firm.

A client groups the batches of one of the firm's clients. It lives inside the tenant of the API
key that created it; every route checks the tenant, so another tenant's client answers 404.
Inside a firm, a staff account limited to some clients (access.py) sees only those: the others
answer 404 too. API keys and staff with every client see all of the firm's clients.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError

from ..db import Batch, Client, as_utc, utcnow
from ..errors import Conflict, InvalidRequest, NotFound
from . import scope
from .deps import decode_cursor, encode_cursor, get_tenant, state
from .schemas import ClientCreate, ClientUpdate, ErrorResponse, Page

router = APIRouter(
    prefix="/v1",
    tags=["clients"],
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)


def name_key(name: str) -> str:
    """The name as compared for uniqueness: spaces collapsed, case folded."""
    return " ".join(name.split()).casefold()[:200]


def get_client(s, tenant: str, client_id: str) -> Client:
    c = s.get(Client, client_id)
    if c is None or c.tenant_id != tenant:
        raise NotFound("Client not found")
    return c


def client_out(c: Client, batches: int) -> dict[str, Any]:
    return {
        "object": "client",
        "id": c.id,
        "name": c.name,
        "accounting_system": c.accounting_system,
        "default_currency": c.default_currency,
        "batches": batches,
        "created_at": as_utc(c.created_at).isoformat(),  # type: ignore[union-attr]
        "updated_at": as_utc(c.updated_at).isoformat(),  # type: ignore[union-attr]
    }


def _batch_counts(s, tenant: str, ids: list[str]) -> dict[str, int]:
    if not ids:
        return {}
    return dict(
        s.execute(
            select(Batch.client_id, func.count())
            .where(Batch.tenant_id == tenant, Batch.client_id.in_(ids))
            .group_by(Batch.client_id)
        ).all()
    )


def _name_taken(s, tenant: str, key: str, other_than: str | None = None) -> Client | None:
    q = select(Client).where(Client.tenant_id == tenant, Client.name_key == key)
    if other_than:
        q = q.where(Client.id != other_than)
    return s.scalars(q).first()


def _exists(existing: Client) -> Conflict:
    return Conflict(
        f"A client named '{existing.name}' already exists",
        code="client_exists",
        details={"client_id": existing.id},
    )


@router.post(
    "/clients", status_code=201, responses={409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}
)
def create_client(
    request: Request, response: Response, body: ClientCreate, tenant: str = Depends(get_tenant)
):
    """Create a client. Names are unique inside the tenant (ignoring case and extra spaces).
    Owners and approvers with every client only."""
    scope.require(request, "client.manage")
    scope.require_all_clients(request, "create clients")
    with state(request).Session() as s:
        key = name_key(body.name)
        existing = _name_taken(s, tenant, key)
        if existing is not None:
            raise _exists(existing)
        c = Client(
            tenant_id=tenant,
            name=body.name,
            name_key=key,
            accounting_system=body.accounting_system,
            default_currency=body.default_currency,
        )
        s.add(c)
        try:
            s.commit()
        except IntegrityError:  # created concurrently
            s.rollback()
            existing = _name_taken(s, tenant, key)
            if existing is None:
                raise
            raise _exists(existing) from None
        response.headers["Location"] = f"/v1/clients/{c.id}"
        return client_out(c, 0)


@router.get("/clients", response_model=Page)
def list_clients(
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    cursor: str | None = None,
    tenant: str = Depends(get_tenant),
):
    """The tenant's clients, newest first, each with its number of batches."""
    with state(request).Session() as s:
        q = select(Client).where(Client.tenant_id == tenant)
        visible = scope.client_clause(request)
        if visible is not None:
            q = q.where(visible)
        if cursor:
            ts, ident = decode_cursor(cursor)
            q = q.where(or_(Client.created_at < ts, and_(Client.created_at == ts, Client.id < ident)))
        rows = list(s.scalars(q.order_by(Client.created_at.desc(), Client.id.desc()).limit(limit + 1)).all())
        has_more = len(rows) > limit
        rows = rows[:limit]
        counts = _batch_counts(s, tenant, [c.id for c in rows])
        nxt = encode_cursor(as_utc(rows[-1].created_at), rows[-1].id) if has_more and rows else None  # type: ignore[arg-type]
        return Page(
            data=[client_out(c, counts.get(c.id, 0)) for c in rows], has_more=has_more, next_cursor=nxt
        )


@router.get("/clients/{client_id}")
def read_client(request: Request, client_id: str, tenant: str = Depends(get_tenant)):
    """One client. Its batches: GET /v1/batches?client_id=..."""
    with state(request).Session() as s:
        c = scope.check_client(request, get_client(s, tenant, client_id))
        return client_out(c, _batch_counts(s, tenant, [c.id]).get(c.id, 0))


@router.patch(
    "/clients/{client_id}", responses={409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}
)
def update_client(request: Request, client_id: str, body: ClientUpdate, tenant: str = Depends(get_tenant)):
    """Change a client's name, accounting system or default currency. Only the fields sent change;
    null clears the accounting system or the default currency. Batches stay with the client."""
    sent = body.model_fields_set
    scope.require(request, "client.manage")
    with state(request).Session() as s:
        c = scope.check_client(request, get_client(s, tenant, client_id))
        if "name" in sent:
            if body.name is None or not body.name.strip():
                raise InvalidRequest("A client needs a name", details={"field": "name"})
            key = name_key(body.name)
            existing = _name_taken(s, tenant, key, other_than=c.id)
            if existing is not None:
                raise _exists(existing)
            c.name, c.name_key = body.name.strip(), key
        if "accounting_system" in sent:
            c.accounting_system = body.accounting_system
        if "default_currency" in sent:
            c.default_currency = body.default_currency
        c.updated_at = utcnow()
        try:
            s.commit()
        except IntegrityError:
            s.rollback()
            existing = _name_taken(s, tenant, name_key(body.name or ""), other_than=client_id)
            if existing is None:
                raise
            raise _exists(existing) from None
        return client_out(c, _batch_counts(s, tenant, [c.id]).get(c.id, 0))


@router.delete("/clients/{client_id}", status_code=204, responses={409: {"model": ErrorResponse}})
def delete_client(request: Request, client_id: str, tenant: str = Depends(get_tenant)):
    """Delete a client that has no batches. A client with batches answers 409 ``client_has_batches``:
    delete its batches first (DELETE /v1/batches/{id}), or move them to another client."""
    scope.require(request, "client.manage")
    with state(request).Session() as s:
        c = scope.check_client(request, get_client(s, tenant, client_id))
        n = _batch_counts(s, tenant, [c.id]).get(c.id, 0)
        if n:
            raise Conflict(
                f"The client has {n} batch{'es' if n != 1 else ''}: delete or move them first",
                code="client_has_batches",
                details={"batches": n},
            )
        s.delete(c)
        s.commit()
    return Response(status_code=204)
