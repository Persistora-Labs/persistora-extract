"""Batch API (/v1/batches): upload many invoices, review them in queue order, retry failures,
and export the approved ones (the default approved CSV, or an accounting profile).

Every batch, item, document and extraction carries the tenant of the API key that created it,
and every route checks it: a batch never reaches across tenants. A batch may belong to a client
of the same tenant; batches made before clients existed have none and work as before.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .. import accounting, batches, review
from ..db import Batch, BatchItem, Client, Document, ExportRecord, Extraction, ReviewEvent, as_utc, utcnow
from ..errors import Conflict, InvalidRequest, NotFound, PersistoraError
from ..pipeline import ExtractionSpec
from ..security.filetype import detect_file_type
from ..security.limits import check_upload_size, sanitize_filename
from . import scope, workspace
from .client_routes import get_client
from .deps import decode_cursor, encode_cursor, get_tenant, state
from .routes import CHUNK, new_document, remove_documents
from .schemas import BatchCreate, BatchPositionIn, BatchUpdate, ErrorResponse, Page

router = APIRouter(
    prefix="/v1",
    tags=["batches"],
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)


def _batch(s, tenant: str, batch_id: str, request: Request | None = None) -> Batch:
    """The batch, or 404 when it is another tenant's or (with ``request``) outside the caller's
    clients. Every route passes its request."""
    b = s.get(Batch, batch_id)
    if b is None or b.tenant_id != tenant:
        raise NotFound("Batch not found")
    return scope.check_batch(request, b) if request is not None else b


def _item(s, tenant: str, batch: Batch, item_id: str) -> BatchItem:
    it = s.get(BatchItem, item_id)
    if it is None or it.tenant_id != tenant or it.batch_id != batch.id:
        raise NotFound("Batch item not found")
    return it


def _batch_summary(b: Batch, files: int, client: Client | None = None) -> dict[str, Any]:
    return {
        "object": "batch",
        "id": b.id,
        "name": b.name,
        "client_id": b.client_id,
        "client": {"id": client.id, "name": client.name, "default_currency": client.default_currency}
        if client is not None
        else None,
        "template": b.template,
        "files": files,
        "last_item_id": b.last_item_id,
        "created_at": as_utc(b.created_at).isoformat(),  # type: ignore[union-attr]
        "updated_at": as_utc(b.updated_at).isoformat(),  # type: ignore[union-attr]
    }


def _entries(s, tenant: str, batch: Batch) -> list[tuple[BatchItem, Extraction | None, list[ReviewEvent]]]:
    """Every item of the batch in upload order, with its current extraction and review events
    (oldest first), loaded with one query per table."""
    items = list(
        s.scalars(
            select(BatchItem)
            .where(BatchItem.batch_id == batch.id, BatchItem.tenant_id == tenant)
            .order_by(BatchItem.position, BatchItem.created_at)
        ).all()
    )
    ext_ids = [it.extraction_id for it in items if it.extraction_id]
    extractions = {
        e.id: e
        for e in s.scalars(
            select(Extraction).where(Extraction.id.in_(ext_ids), Extraction.tenant_id == tenant)
        ).all()
    }
    events: dict[str, list[ReviewEvent]] = defaultdict(list)
    for ev in s.scalars(
        select(ReviewEvent)
        .where(ReviewEvent.extraction_id.in_(ext_ids), ReviewEvent.tenant_id == tenant)
        .order_by(ReviewEvent.id)
    ).all():
        events[ev.extraction_id].append(ev)
    return [
        (it, extractions.get(it.extraction_id or ""), events.get(it.extraction_id or "", [])) for it in items
    ]


def _entries_and_duplicates(
    s, tenant: str, b: Batch
) -> tuple[list[tuple[BatchItem, Extraction | None, list[ReviewEvent]]], dict[str, dict[str, Any]]]:
    """The batch's items, then the duplicate summaries, in that order.

    The worker can finish an extraction between the two reads. Read the other way round, an
    invoice could show as processed with no duplicate summary, so as ready though it has an
    unresolved likely duplicate. Read in this order, it shows as still processing instead.
    """
    entries = _entries(s, tenant, b)
    return entries, workspace.duplicate_summaries(workspace.duplicate_matches(s, tenant, b))


def batch_out(s, tenant: str, b: Batch) -> dict[str, Any]:
    entries, dups = _entries_and_duplicates(s, tenant, b)
    views = [batches.item_view(it, e, evs, dups.get(it.extraction_id or "")) for it, e, evs in entries]
    out = _batch_summary(b, len(views), workspace.client_of(s, tenant, b))
    out.update(
        counts=batches.counts(views),
        next_item_id=batches.next_to_review(views),
        items=[v.data for v in batches.ordered(views)],
    )
    return out


def _spec_for(template: str) -> dict[str, Any]:
    return ExtractionSpec.build(template=template).to_dict()


def _new_extraction(st, tenant: str, document_id: str, spec: dict[str, Any]) -> Extraction:
    return Extraction(
        tenant_id=tenant,
        document_id=document_id,
        template=spec.get("template"),
        template_version=spec.get("template_version"),
        spec=spec,
        mode=spec.get("mode", "deterministic"),
        provider=spec.get("provider"),
        model=spec.get("model"),
        max_attempts=st.settings.max_attempts,
    )


@router.post("/batches", status_code=201, responses={422: {"model": ErrorResponse}})
def create_batch(request: Request, response: Response, body: BatchCreate, tenant: str = Depends(get_tenant)):
    """Create an empty batch. Add files with POST /v1/batches/{id}/files."""
    if review.review_fields(body.template) is None:
        raise InvalidRequest(
            "Batches support templates with a review screen: invoice", details={"template": body.template}
        )
    with state(request).Session() as s:
        if body.client_id:
            client = scope.check_client(request, get_client(s, tenant, body.client_id))
        else:
            client = None
            scope.require_all_clients(request, "create a batch without a client")
        b = Batch(
            tenant_id=tenant,
            name=body.name.strip(),
            template=body.template,
            client_id=client.id if client else None,
        )
        s.add(b)
        s.commit()
        response.headers["Location"] = f"/v1/batches/{b.id}"
        return _batch_summary(b, 0, client)


@router.get("/batches", response_model=Page)
def list_batches(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = None,
    client_id: str | None = Query(
        None, description="Only this client's batches; 'none' lists the batches without a client"
    ),
    tenant: str = Depends(get_tenant),
):
    with state(request).Session() as s:
        q = select(Batch).where(Batch.tenant_id == tenant)
        visible = scope.batch_clause(request)
        if visible is not None:
            q = q.where(visible)
        if client_id == "none":
            q = q.where(Batch.client_id.is_(None))
        elif client_id:
            q = q.where(Batch.client_id == scope.check_client(request, get_client(s, tenant, client_id)).id)
        if cursor:
            from sqlalchemy import and_, or_

            ts, ident = decode_cursor(cursor)
            q = q.where(or_(Batch.created_at < ts, and_(Batch.created_at == ts, Batch.id < ident)))
        rows = list(s.scalars(q.order_by(Batch.created_at.desc(), Batch.id.desc()).limit(limit + 1)).all())
        has_more = len(rows) > limit
        rows = rows[:limit]
        files = dict(
            s.execute(
                select(BatchItem.batch_id, func.count())
                .where(BatchItem.batch_id.in_([b.id for b in rows]))
                .group_by(BatchItem.batch_id)
            ).all()
        )
        client_ids = {b.client_id for b in rows if b.client_id}
        clients = (
            {
                c.id: c
                for c in s.scalars(
                    select(Client).where(Client.tenant_id == tenant, Client.id.in_(client_ids))
                ).all()
            }
            if client_ids
            else {}
        )
        nxt = encode_cursor(as_utc(rows[-1].created_at), rows[-1].id) if has_more and rows else None  # type: ignore[arg-type]
        return Page(
            data=[_batch_summary(b, files.get(b.id, 0), clients.get(b.client_id or "")) for b in rows],
            has_more=has_more,
            next_cursor=nxt,
        )


@router.get("/batches/{batch_id}")
def get_batch(request: Request, batch_id: str, tenant: str = Depends(get_tenant)):
    """The batch with every file in review-queue order, the counts, and where to continue.
    Each processed invoice carries its possible duplicates in the client's batches (``duplicates``)."""
    with state(request).Session() as s:
        return batch_out(s, tenant, _batch(s, tenant, batch_id, request))


@router.patch("/batches/{batch_id}", responses={422: {"model": ErrorResponse}})
def update_batch(request: Request, batch_id: str, body: BatchUpdate, tenant: str = Depends(get_tenant)):
    """Rename a batch, or put it under a client (null removes the client). Only the fields sent
    change. Its files, reviews and approvals are not touched; duplicate warnings are then looked
    for among the new client's batches."""
    sent = body.model_fields_set
    with state(request).Session() as s:
        b = _batch(s, tenant, batch_id, request)
        if "name" in sent:
            if body.name is None or not body.name.strip():
                raise InvalidRequest("A batch needs a name", details={"field": "name"})
            b.name = body.name.strip()
        if "client_id" in sent and body.client_id != b.client_id:
            scope.require(request, "client.manage")
            if body.client_id:
                b.client_id = scope.check_client(request, get_client(s, tenant, body.client_id)).id
            else:
                scope.require_all_clients(request, "remove a batch from its client")
                b.client_id = None
        b.updated_at = utcnow()
        s.commit()
        return batch_out(s, tenant, b)


@router.delete("/batches/{batch_id}", status_code=204)
def delete_batch(request: Request, batch_id: str, tenant: str = Depends(get_tenant)):
    """Delete a batch with every file uploaded to it: the stored documents, their extractions,
    reviews and approvals. Files still processing are stopped. Other batches are not touched;
    an invoice that was flagged as a duplicate of one of these files no longer is. The files of
    its past exports are removed; the export history keeps their records."""
    from .export_routes import purge_files

    scope.require(request, "delete")
    st = state(request)
    with st.Session() as s:
        b = _batch(s, tenant, batch_id, request)
        items = list(s.scalars(select(BatchItem).where(BatchItem.batch_id == b.id)).all())
        doc_ids = {it.document_id for it in items if it.document_id}
        # A document is only ever uploaded to one batch; keep any another batch still lists.
        shared = set(
            s.scalars(
                select(BatchItem.document_id).where(
                    BatchItem.document_id.in_(doc_ids), BatchItem.batch_id != b.id
                )
            ).all()
        )
        docs = list(
            s.scalars(
                select(Document).where(Document.id.in_(doc_ids - shared), Document.tenant_id == tenant)
            ).all()
        )
        for it in items:
            s.delete(it)
        s.flush()
        remove_documents(st, s, tenant, docs)
        # The export files hold the invoices' values: remove them too. Their records stay in the
        # export history (batch_id becomes empty; the batch name is kept).
        exports = list(
            s.scalars(
                select(ExportRecord).where(ExportRecord.tenant_id == tenant, ExportRecord.batch_id == b.id)
            ).all()
        )
        purge_files(st.storage, exports)
        for rec in exports:
            rec.batch_id = None
        s.flush()
        s.delete(b)
        s.commit()
    return Response(status_code=204)


@router.post(
    "/batches/{batch_id}/files",
    status_code=201,
    responses={409: {"model": ErrorResponse}},
)
async def add_batch_file(
    request: Request,
    response: Response,
    batch_id: str,
    file: UploadFile = File(...),
    tenant: str = Depends(get_tenant),
):
    """Add one file to the batch and queue its extraction.

    A file the server refuses (unsupported type, too large) is still listed in the batch as
    *rejected*, with the reason. The same content added twice returns the existing item
    (status 200, ``Batch-Duplicate: true``), so a file can never be exported twice.
    """
    st = state(request)
    filename = sanitize_filename(file.filename)
    chunks: list[bytes] = []
    total = 0
    error: PersistoraError | None = None
    det = None
    sha: str | None = None
    try:
        while True:
            chunk = await file.read(CHUNK)
            if not chunk:
                break
            total += len(chunk)
            check_upload_size(total, st.settings.max_upload_bytes)
            chunks.append(chunk)
    except PersistoraError as exc:  # too large: the content is not kept, so it has no hash
        error = exc
    if error is None:
        data = b"".join(chunks)
        sha = hashlib.sha256(data).hexdigest()
        try:
            det = detect_file_type(
                data,
                file.filename,
                max_zip_uncompressed=int(st.settings.max_zip_uncompressed_mb * 1024 * 1024),
            )
        except PersistoraError as exc:
            error = exc

    with st.Session() as s:
        b = _batch(s, tenant, batch_id, request)
        if sha is not None:
            existing = s.scalars(
                select(BatchItem).where(BatchItem.batch_id == b.id, BatchItem.sha256 == sha)
            ).first()
            if existing is not None:
                response.status_code = 200
                response.headers["Batch-Duplicate"] = "true"
                return _one_item(s, tenant, b, existing.id)
        position = (s.scalar(select(func.max(BatchItem.position)).where(BatchItem.batch_id == b.id)) or 0) + 1
        item = BatchItem(tenant_id=tenant, batch_id=b.id, position=position, filename=filename, sha256=sha)
        if error is not None:
            item.upload_error_code = error.code
            item.upload_error_message = error.message
        else:
            doc = new_document(st, s, tenant, data, filename, det, sha)  # type: ignore[arg-type]
            job = _new_extraction(st, tenant, doc.id, _spec_for(b.template))
            s.add(job)
            s.flush()
            item.document_id, item.extraction_id = doc.id, job.id
        s.add(item)
        b.updated_at = utcnow()
        try:
            s.commit()
        except IntegrityError:  # the same file was added concurrently
            s.rollback()
            existing = s.scalars(
                select(BatchItem).where(BatchItem.batch_id == b.id, BatchItem.sha256 == sha)
            ).first()
            if existing is None:
                raise
            response.status_code = 200
            response.headers["Batch-Duplicate"] = "true"
            return _one_item(s, tenant, b, existing.id)
        response.headers["Location"] = f"/v1/batches/{b.id}/items/{item.id}"
        return _one_item(s, tenant, b, item.id)


def _one_item(s, tenant: str, b: Batch, item_id: str) -> dict[str, Any]:
    it = _item(s, tenant, b, item_id)
    ext = s.get(Extraction, it.extraction_id) if it.extraction_id else None
    events = (
        list(
            s.scalars(
                select(ReviewEvent).where(ReviewEvent.extraction_id == ext.id).order_by(ReviewEvent.id)
            ).all()
        )
        if ext is not None
        else []
    )
    return batches.item_view(it, ext, events).data


@router.get("/batches/{batch_id}/items/{item_id}")
def get_batch_item(request: Request, batch_id: str, item_id: str, tenant: str = Depends(get_tenant)):
    with state(request).Session() as s:
        return _one_item(s, tenant, _batch(s, tenant, batch_id, request), item_id)


@router.post("/batches/{batch_id}/items/{item_id}/retry", responses={409: {"model": ErrorResponse}})
def retry_batch_item(request: Request, batch_id: str, item_id: str, tenant: str = Depends(get_tenant)):
    """Process one failed file again. Other files are not touched, and a file that was
    processed successfully cannot be retried (its review and approval stay as they are).
    The failed attempt is kept; the item points to the new extraction."""
    st = state(request)
    with st.Session() as s:
        b = _batch(s, tenant, batch_id, request)
        it = _item(s, tenant, b, item_id)
        if it.document_id is None and it.upload_error_code is None:
            # Accepted at upload, but its document was deleted since (DELETE /v1/documents/{id}).
            raise Conflict(
                "This file's document was deleted, so there is nothing to process again. Add the file to the batch again.",
                code="not_retryable",
                details={"error": None},
            )
        if it.document_id is None:
            raise Conflict(
                "This file was not accepted at upload, so there is nothing to process again. Add a readable copy of the file to the batch.",
                code="not_retryable",
                details={"error": it.upload_error_code},
            )
        old = s.get(Extraction, it.extraction_id) if it.extraction_id else None
        if old is not None and old.status not in ("failed", "cancelled"):
            raise Conflict(
                f"Only a failed file can be retried; this one is {old.status}",
                code="not_retryable",
                details={"status": old.status},
            )
        spec = dict(old.spec) if old is not None and old.spec else _spec_for(b.template)
        job = _new_extraction(st, tenant, it.document_id, spec)
        s.add(job)
        s.flush()
        it.extraction_id = job.id
        it.retries = (it.retries or 0) + 1
        it.updated_at = b.updated_at = utcnow()
        s.commit()
        return _one_item(s, tenant, b, it.id)


@router.put("/batches/{batch_id}/position", responses={422: {"model": ErrorResponse}})
def set_batch_position(
    request: Request, batch_id: str, body: BatchPositionIn, tenant: str = Depends(get_tenant)
):
    """Remember the item the reviewer opened last, to resume the batch at the same place."""
    with state(request).Session() as s:
        b = _batch(s, tenant, batch_id, request)
        _item(s, tenant, b, body.item_id)
        b.last_item_id = body.item_id
        s.commit()
        return {"object": "batch_position", "batch_id": b.id, "last_item_id": b.last_item_id}


def _export_plan(s, tenant: str, b: Batch) -> batches.ExportPlan:
    return batches.export_plan(_entries(s, tenant, b), b.template)


def _profile(request: Request, name: str | None) -> accounting.Profile | None:
    """The accounting profile asked for, or None for the default approved CSV."""
    if name is None or name == accounting.APPROVED_PROFILE:
        return None
    profiles = state(request).export_profiles
    if name not in profiles:
        raise InvalidRequest(
            f"Unknown export profile '{name}'",
            code="unknown_export_profile",
            details={"profiles": [accounting.APPROVED_PROFILE, *profiles]},
        )
    return profiles[name]


def _accounting_plan(s, tenant: str, b: Batch, profile: accounting.Profile) -> accounting.AccountingPlan:
    entries, dups = _entries_and_duplicates(s, tenant, b)
    client = workspace.client_of(s, tenant, b)
    meta = {"batch_name": b.name, "client_name": client.name if client else None}
    return accounting.plan(entries, b.template, profile, dups, meta)


PROFILE_QUERY = Query(
    None,
    description="Export profile: omit (or 'approved') for the default approved CSV; 'accounting' for "
    "the generic accounting CSV; or a profile from PERSISTORA_EXPORT_PROFILES_FILE",
)


@router.get("/export-profiles", tags=["batches"])
def list_export_profiles(request: Request, tenant: str = Depends(get_tenant)):
    """The batch export formats: the default approved CSV and every accounting profile, with
    their columns and required values. None is verified against an accounting product."""
    default = {
        "object": "export_profile",
        "name": accounting.APPROVED_PROFILE,
        "label": "Approved invoices CSV (default)",
        "description": "docs/exports/APPROVED_INVOICES_CSV.md: our own columns, one row per approved invoice.",
        "columns": review.approved_csv_header(review.approved_csv_fields("invoice")),
        "required": [],
        "builtin": True,
        "verified_import": False,
    }
    return {
        "object": "list",
        "data": [default, *(p.to_dict() for p in state(request).export_profiles.values())],
        "has_more": False,
        "next_cursor": None,
    }


def _summary_out(b: Batch, plan: batches.ExportPlan) -> dict[str, Any]:
    return {
        "object": "batch_export_summary",
        "batch_id": b.id,
        "rows": len(plan.rows),
        "columns": plan.header,
        "included": plan.included,
        "excluded": plan.excluded,
    }


@router.get("/batches/{batch_id}/export/summary", responses={422: {"model": ErrorResponse}})
def batch_export_summary(
    request: Request, batch_id: str, profile: str | None = PROFILE_QUERY, tenant: str = Depends(get_tenant)
):
    """What the batch export would hold now: the approved invoices (one row each, in upload
    order) and every file left out, with the reason. Nothing is recorded. ``already_exported``
    lists the included invoices that an earlier export of this batch held (who and when).

    With an accounting ``profile``: the counts (total, approved, exportable, excluded), the
    profile and its columns, every reason a file is left out (``reasons``), and every cell
    written with a leading ' against formula injection (``modified_cells``)."""
    from .export_routes import already_exported

    prof = _profile(request, profile)
    with state(request).Session() as s:
        b = _batch(s, tenant, batch_id, request)
        if prof is None:
            out = _summary_out(b, _export_plan(s, tenant, b))
        else:
            out = {
                "object": "batch_export_summary",
                "batch_id": b.id,
                **_accounting_plan(s, tenant, b, prof).summary(),
            }
        out["already_exported"] = already_exported(s, tenant, b.id, out["included"])
        return out


@router.get(
    "/batches/{batch_id}/export",
    responses={
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        200: {"content": {"text/csv": {}}},
    },
)
def export_batch(
    request: Request, batch_id: str, profile: str | None = PROFILE_QUERY, tenant: str = Depends(get_tenant)
):
    """The approved invoices of the batch as one CSV: one row per approved invoice with its
    approved values (docs/exports/APPROVED_INVOICES_CSV.md). Invoices not approved, changed
    after approval, failed or still processing are left out; 409 nothing_approved if none is
    approved.

    With an accounting ``profile`` (docs/exports/ACCOUNTING_CSV.md), approved invoices are also
    left out when a value the profile requires is empty, an amount has more decimals than the
    profile allows, or a likely duplicate is unresolved; 409 nothing_exportable if none is left.

    Every export is recorded in the export history (GET /v1/exports) under the caller's name;
    ``Export-Id`` names the record. This endpoint does not warn about invoices exported before:
    POST /v1/batches/{id}/exports does. Preparers cannot export (403 permission_denied)."""
    from .export_routes import build, record

    scope.require(request, "export.create")
    with state(request).Session() as s:
        b = _batch(s, tenant, batch_id, request)
        built = build(request, s, tenant, b, profile)
        rec, _ = record(request, s, tenant, b, built, source="download", allow_repeat=True, downloaded=True)
        return Response(
            content=built.content,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{built.filename}"',
                "Batch-Export-Rows": str(built.rows),
                "Batch-Export-Excluded": str(built.excluded),
                "Export-Id": rec.id,
                **built.headers,
            },
        )
