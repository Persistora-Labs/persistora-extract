"""Batch export history: who exported which approved invoices, when, and the file they got.

``POST /v1/batches/{id}/exports`` makes an export and records it; the file is downloaded from
``GET /v1/exports/{id}/download`` (again later, byte for byte, until retention removes the file).
Exporting invoices that an earlier export of the batch already held is refused with 409
``already_exported`` unless ``allow_repeat`` says it is intended, so the same bills are not
imported twice by accident. A retry of the same request (same Idempotency-Key, or the same
person exporting the same file within REPEAT_WINDOW) returns the existing record instead of
making a second one, so refreshes and network retries leave the history as it was.

The older ``GET /v1/batches/{id}/export`` still returns the CSV directly (for scripts) and is
recorded the same way, without the repeat check.

Exporting and downloading need the export permission (owners, approvers, API keys); preparers
get 403. Staff limited to some clients see only their clients' records (others answer 404).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from .. import review
from ..db import Batch, ExportRecord, ReviewEvent, as_utc, utcnow
from ..errors import Conflict, Gone, NotFound
from ..storage import validate_key, validate_tenant
from . import scope, workspace
from .deps import (
    actor,
    decode_cursor,
    encode_cursor,
    find_idempotent,
    get_tenant,
    idempotency_key,
    save_idempotent,
    state,
)
from .schemas import ErrorResponse, Page

router = APIRouter(prefix="/v1", tags=["exports"])

REPEAT_WINDOW = timedelta(minutes=10)


class ExportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: str | None = Field(
        default=None,
        max_length=64,
        description="Omit (or 'approved') for the default approved CSV, 'accounting', or a configured profile",
    )
    allow_repeat: bool = Field(
        default=False,
        description="Export even though an earlier export of this batch already held some of these "
        "invoices (an intended re-export). Without it: 409 already_exported.",
    )


def export_key(tenant: str, export_id: str) -> str:
    return validate_key(f"{validate_tenant(tenant)}/{export_id}/export.csv")


def export_prefix(tenant: str, export_id: str) -> str:
    return f"{validate_tenant(tenant)}/{export_id}"


@dataclass
class Built:
    content: bytes
    filename: str
    profile: str
    rows: int
    excluded: int
    included: list[dict[str, Any]]
    headers: dict[str, str] = field(default_factory=dict)


def build(request: Request, s: Session, tenant: str, b: Batch, profile_name: str | None) -> Built:
    """The CSV a batch export holds now. 409 when nothing can be exported."""
    from .batch_routes import _accounting_plan, _export_plan, _profile

    prof = _profile(request, profile_name)
    if prof is not None:
        aplan = _accounting_plan(s, tenant, b, prof)
        if not aplan.rows:
            raise Conflict(
                "No invoice in this batch can be exported with this profile yet",
                code="nothing_exportable",
                details={"counts": aplan.summary()["counts"], "excluded": aplan.excluded},
            )
        return Built(
            aplan.csv(),
            f"{b.id}-{prof.name}.csv",
            prof.name,
            len(aplan.rows),
            len(aplan.excluded),
            aplan.included,
            {"Export-Profile": prof.name},
        )
    plan = _export_plan(s, tenant, b)
    if not plan.rows:
        raise Conflict(
            "No invoice in this batch is approved yet",
            code="nothing_approved",
            details={"excluded": len(plan.excluded)},
        )
    return Built(
        review.csv_document(plan.header, plan.rows),
        f"{b.id}-approved.csv",
        "approved",
        len(plan.rows),
        len(plan.excluded),
        plan.included,
    )


def _exported_by(rec: ExportRecord) -> dict[str, Any]:
    return {
        "type": rec.actor_type,
        "id": rec.actor_id,
        "name": rec.actor_name,
        "verified": rec.actor_type == "staff",
    }


def previous_exports(s: Session, tenant: str, batch_id: str) -> dict[str, ExportRecord]:
    """extraction id -> the latest export of this batch that held it."""
    latest: dict[str, ExportRecord] = {}
    recs = s.scalars(
        select(ExportRecord)
        .where(ExportRecord.tenant_id == tenant, ExportRecord.batch_id == batch_id)
        .order_by(ExportRecord.created_at, ExportRecord.id)
    ).all()
    for rec in recs:
        for item in rec.items or []:
            latest[item["extraction_id"]] = rec
    return latest


def already_exported(
    s: Session, tenant: str, batch_id: str, included: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The included invoices that an earlier export of the batch already held, with that export."""
    prior = previous_exports(s, tenant, batch_id)
    out = []
    for item in included:
        rec = prior.get(item["extraction_id"])
        if rec is not None:
            out.append(
                {
                    "extraction_id": item["extraction_id"],
                    "item_id": item.get("item_id"),
                    "filename": item.get("filename"),
                    "export_id": rec.id,
                    "exported_at": as_utc(rec.created_at).isoformat(),  # type: ignore[union-attr]
                    "exported_by": _exported_by(rec),
                }
            )
    return out


def _approval_ids(s: Session, extraction_ids: list[str]) -> dict[str, int]:
    if not extraction_ids:
        return {}
    rows = s.execute(
        select(ReviewEvent.extraction_id, func.max(ReviewEvent.id))
        .where(ReviewEvent.extraction_id.in_(extraction_ids), ReviewEvent.kind == "approval")
        .group_by(ReviewEvent.extraction_id)
    ).all()
    return {eid: aid for eid, aid in rows}


def _same_actor(who) -> Any:
    fields = who.event_fields()
    cond = [
        ExportRecord.actor_type.is_(None)
        if fields["actor_type"] is None
        else ExportRecord.actor_type == fields["actor_type"],
        ExportRecord.actor_id.is_(None)
        if fields["actor_id"] is None
        else ExportRecord.actor_id == fields["actor_id"],
    ]
    return and_(*cond)


def record(
    request: Request,
    s: Session,
    tenant: str,
    b: Batch,
    built: Built,
    *,
    source: str,
    allow_repeat: bool,
    downloaded: bool,
) -> tuple[ExportRecord, bool]:
    """Record an export (or find the one this request repeats). (record, created)."""
    st = state(request)
    who = actor(request)
    digest = hashlib.sha256(built.content).hexdigest()
    now = utcnow()
    recent = s.scalars(
        select(ExportRecord)
        .where(
            ExportRecord.tenant_id == tenant,
            ExportRecord.batch_id == b.id,
            ExportRecord.profile == built.profile,
            ExportRecord.sha256 == digest,
            ExportRecord.storage_key.is_not(None),
            ExportRecord.created_at >= now - REPEAT_WINDOW,
            _same_actor(who),
        )
        .order_by(ExportRecord.created_at.desc())
    ).first()
    if recent is not None:  # a refresh or retry of the same export: no second record
        if downloaded:
            _count_download(recent, who.name)
        s.commit()
        return recent, False
    repeated = already_exported(s, tenant, b.id, built.included)
    if repeated and not allow_repeat:
        raise Conflict(
            f"{len(repeated)} of these invoice(s) were already exported from this batch. "
            "Export again only if the earlier file was not imported (allow_repeat).",
            code="already_exported",
            details={"already_exported": repeated},
        )
    approvals = _approval_ids(s, [i["extraction_id"] for i in built.included])
    client = workspace.client_of(s, tenant, b)
    rec = ExportRecord(
        tenant_id=tenant,
        batch_id=b.id,
        batch_name=b.name,
        client_id=client.id if client else None,
        client_name=client.name if client else None,
        profile=built.profile,
        filename=built.filename,
        rows=built.rows,
        excluded=built.excluded,
        sha256=digest,
        size_bytes=len(built.content),
        items=[
            {
                "item_id": i.get("item_id"),
                "extraction_id": i["extraction_id"],
                "filename": i.get("filename"),
                "approval_id": approvals.get(i["extraction_id"]),
            }
            for i in built.included
        ],
        repeated=[r["extraction_id"] for r in repeated],
        actor_name=(who.name or None) if who.type != "local" else None,
        source=source,
        downloads=0,
        created_at=now,
        **who.event_fields(),
    )
    if downloaded:
        _count_download(rec, who.name)
    s.add(rec)
    s.flush()
    key = export_key(tenant, rec.id)
    st.storage.put(key, built.content)
    rec.storage_key = key
    s.commit()
    return rec, True


def _count_download(rec: ExportRecord, name: str | None) -> None:
    rec.downloads = (rec.downloads or 0) + 1
    rec.last_downloaded_at = utcnow()
    rec.last_downloaded_by = (name or None) and name[:200]


def export_out(rec: ExportRecord) -> dict[str, Any]:
    return {
        "object": "export",
        "id": rec.id,
        "batch_id": rec.batch_id,
        "batch_name": rec.batch_name,
        "client_id": rec.client_id,
        "client_name": rec.client_name,
        "profile": rec.profile,
        "filename": rec.filename,
        "rows": rec.rows,
        "excluded": rec.excluded,
        "sha256": rec.sha256,
        "size_bytes": rec.size_bytes,
        "created_at": as_utc(rec.created_at).isoformat(),  # type: ignore[union-attr]
        "exported_by": _exported_by(rec),
        "source": rec.source,
        "items": rec.items or [],
        "repeated": rec.repeated or [],
        "downloads": rec.downloads,
        "last_downloaded_at": as_utc(rec.last_downloaded_at).isoformat() if rec.last_downloaded_at else None,
        "last_downloaded_by": rec.last_downloaded_by,
        "file_available": rec.storage_key is not None,
        "file_purged_at": as_utc(rec.file_purged_at).isoformat() if rec.file_purged_at else None,
        "download_url": f"/v1/exports/{rec.id}/download",
    }


def purge_files(storage, recs: list[ExportRecord]) -> int:
    """Delete the stored files of these exports; the records stay readable."""
    now = utcnow()
    n = 0
    for rec in recs:
        if rec.storage_key is None:
            continue
        storage.delete_prefix(export_prefix(rec.tenant_id, rec.id))
        rec.storage_key = None
        rec.file_purged_at = now
        n += 1
    return n


def _batch(request: Request, s: Session, tenant: str, batch_id: str) -> Batch:
    b = s.get(Batch, batch_id)
    if b is None or b.tenant_id != tenant:
        raise NotFound("Batch not found")
    return scope.check_batch(request, b)


@router.post(
    "/batches/{batch_id}/exports",
    status_code=201,
    responses={409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def create_export(
    request: Request, response: Response, batch_id: str, body: ExportCreate, tenant: str = Depends(get_tenant)
):
    """Export the batch's approved invoices and record who did it. 201 with the export record;
    download the file from ``download_url``. 200 with the existing record for a retry (same
    Idempotency-Key, or the same person and the same file within 10 minutes). 409
    ``already_exported`` when an earlier export of the batch held some of these invoices and
    ``allow_repeat`` is not set; 409 ``nothing_approved`` / ``nothing_exportable`` as for GET .../export."""
    scope.require(request, "export.create")
    st = state(request)
    idem = idempotency_key(request)
    request_hash = hashlib.sha256(
        json.dumps({"batch": batch_id, **body.model_dump()}, sort_keys=True).encode()
    ).hexdigest()
    with st.Session() as s:
        b = _batch(request, s, tenant, batch_id)
        if idem:
            found = find_idempotent(s, tenant, "batch_export", idem, request_hash)
            if found:
                rec = s.get(ExportRecord, found)
                if rec is not None:
                    response.status_code = 200
                    return export_out(rec)
        built = build(request, s, tenant, b, body.profile)
        rec, created = record(
            request, s, tenant, b, built, source="export", allow_repeat=body.allow_repeat, downloaded=False
        )
        if idem:
            save_idempotent(s, tenant, "batch_export", idem, request_hash, rec.id)
            s.commit()
        if not created:
            response.status_code = 200
        return export_out(rec)


@router.get("/exports", response_model=Page)
def list_exports(
    request: Request,
    batch_id: str | None = Query(None, description="Only exports of this batch"),
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = None,
    tenant: str = Depends(get_tenant),
):
    """Export history, newest first: who exported, when, which batch and which invoices."""
    with state(request).Session() as s:
        q = select(ExportRecord).where(ExportRecord.tenant_id == tenant)
        visible = scope.export_clause(request)
        if visible is not None:
            q = q.where(visible)
        if batch_id:
            q = q.where(ExportRecord.batch_id == batch_id)
        if cursor:
            ts, ident = decode_cursor(cursor)
            q = q.where(
                or_(
                    ExportRecord.created_at < ts,
                    and_(ExportRecord.created_at == ts, ExportRecord.id < ident),
                )
            )
        rows = s.scalars(
            q.order_by(ExportRecord.created_at.desc(), ExportRecord.id.desc()).limit(limit + 1)
        ).all()
        more = len(rows) > limit
        rows = rows[:limit]
        nxt = encode_cursor(as_utc(rows[-1].created_at), rows[-1].id) if more and rows else None  # type: ignore[arg-type]
        return {"object": "list", "data": [export_out(r) for r in rows], "has_more": more, "next_cursor": nxt}


def _record(request: Request, s: Session, tenant: str, export_id: str) -> ExportRecord:
    rec = s.get(ExportRecord, export_id)
    if rec is None or rec.tenant_id != tenant:
        raise NotFound("Export not found")
    return scope.check_export(request, rec)


@router.get("/exports/{export_id}", responses={404: {"model": ErrorResponse}})
def get_export(request: Request, export_id: str, tenant: str = Depends(get_tenant)):
    with state(request).Session() as s:
        return export_out(_record(request, s, tenant, export_id))


@router.get(
    "/exports/{export_id}/download",
    responses={
        404: {"model": ErrorResponse},
        410: {"model": ErrorResponse},
        200: {"content": {"text/csv": {}}},
    },
)
def download_export(request: Request, export_id: str, tenant: str = Depends(get_tenant)):
    """The exact file of a past export (re-download). Counted on the record; it does not make a
    new export. 410 export_file_removed once retention or a batch deletion removed the file.
    Preparers cannot download (403 permission_denied)."""
    scope.require(request, "export.create")
    st = state(request)
    with st.Session() as s:
        rec = _record(request, s, tenant, export_id)
        if rec.storage_key is None or not st.storage.exists(rec.storage_key):
            raise Gone(
                "The file of this export was removed (retention or batch deletion); its record is kept",
                code="export_file_removed",
            )
        content = st.storage.get(rec.storage_key)
        _count_download(rec, actor(request).name)
        s.commit()
        headers = {
            "Content-Disposition": f'attachment; filename="{rec.filename}"',
            "Export-Id": rec.id,
            "Batch-Export-Rows": str(rec.rows),
            "Batch-Export-Excluded": str(rec.excluded),
        }
        if rec.profile != "approved":
            headers["Export-Profile"] = rec.profile
        return Response(content=content, media_type="text/csv; charset=utf-8", headers=headers)
