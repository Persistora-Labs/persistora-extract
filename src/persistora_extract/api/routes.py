"""Versioned REST API routes (/v1)."""

from __future__ import annotations

import hashlib
import json
from importlib import resources
from typing import Any

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from .. import __version__, accounting, duplicates, review
from ..db import Document, Extraction, ReviewEvent, SavedSchema, as_utc, utcnow
from ..errors import Conflict, InvalidRequest, NotFound
from ..export import to_csv, to_json
from ..metrics import DOCUMENTS_UPLOADED
from ..pipeline import ExtractionSpec
from ..providers import provider_status
from ..security.filetype import detect_file_type
from ..security.limits import check_upload_size, sanitize_filename
from ..storage import document_key, document_prefix
from ..templates import get_template, list_templates
from ..validation import check_user_schema, run_rules, validate_instance
from . import scope, workspace
from .deps import (
    Actor,
    actor,
    decode_cursor,
    encode_cursor,
    find_idempotent,
    get_tenant,
    idempotency_key,
    save_idempotent,
    state,
)
from .schemas import (
    CorrectionIn,
    DocumentOut,
    DuplicateDecisionIn,
    ErrorResponse,
    ExtractionCreate,
    ExtractionOut,
    Page,
    ReviewApproveIn,
    ReviewCorrectionsIn,
    SchemaCreate,
    SchemaOut,
)

router = APIRouter(prefix="/v1", responses={401: {"model": ErrorResponse}, 429: {"model": ErrorResponse}})

CHUNK = 1024 * 1024


# --- serializers ----------------------------------------------------------------------------


def doc_out(d: Document) -> DocumentOut:
    return DocumentOut(
        id=d.id,
        filename=d.filename,
        media_type=d.media_type,
        file_type=d.file_type,
        size_bytes=d.size_bytes,
        sha256=d.sha256,
        page_count=d.page_count,
        preview_pages=d.preview_pages or 0,
        created_at=as_utc(d.created_at),  # type: ignore[arg-type]
        expires_at=as_utc(d.expires_at),
    )


def ext_out(e: Extraction) -> ExtractionOut:
    summary = None
    if e.result:
        v = e.result.get("validation") or {}
        summary = {
            **(v.get("summary") or {}),
            "schema_valid": v.get("schema_valid"),
            "classification": (e.result.get("classification") or {}).get("label"),
            "page_count": (e.result.get("document") or {}).get("page_count"),
            "warnings": len(e.result.get("warnings") or []),
        }
    error = None
    if e.status in ("failed", "queued") and e.error_code:
        error = {"code": e.error_code, "message": e.error_message or ""}
    return ExtractionOut(
        id=e.id,
        document_id=e.document_id,
        status=e.status,  # type: ignore[arg-type]
        stage=e.stage,
        mode=e.mode,
        provider=e.provider,
        model=e.model,
        template=e.template,
        template_version=e.template_version,
        schema_id=e.schema_id,
        attempts=e.attempts,
        max_attempts=e.max_attempts,
        cancel_requested=bool(e.cancel_requested),
        error=error,  # type: ignore[arg-type]
        corrected=e.corrected_data is not None,
        summary=summary,
        created_at=as_utc(e.created_at),  # type: ignore[arg-type]
        started_at=as_utc(e.started_at),
        finished_at=as_utc(e.finished_at),
        duration_ms=e.duration_ms,
    )


def _paginate(rows: list, limit: int) -> tuple[list, bool, str | None]:
    has_more = len(rows) > limit
    rows = rows[:limit]
    cursor = encode_cursor(as_utc(rows[-1].created_at), rows[-1].id) if has_more and rows else None  # type: ignore[arg-type]
    return rows, has_more, cursor


def _cursor_filter(model, cursor: str | None):
    if not cursor:
        return None
    ts, ident = decode_cursor(cursor)
    return or_(model.created_at < ts, and_(model.created_at == ts, model.id < ident))


# --- documents ------------------------------------------------------------------------------


@router.post(
    "/documents",
    status_code=201,
    response_model=DocumentOut,
    tags=["documents"],
    responses={413: {"model": ErrorResponse}, 415: {"model": ErrorResponse}},
)
async def upload_document(
    request: Request, response: Response, file: UploadFile = File(...), tenant: str = Depends(get_tenant)
):
    """Upload a document (PDF, PNG, JPEG, DOCX, XLSX, CSV, TXT, HTML). The type is detected from content.
    A file uploaded here belongs to no client: staff limited to some clients upload into a batch."""
    scope.require_all_clients(request, "upload files outside a batch")
    st = state(request)
    max_bytes = st.settings.max_upload_bytes
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(CHUNK)
        if not chunk:
            break
        total += len(chunk)
        check_upload_size(total, max_bytes)
        chunks.append(chunk)
    data = b"".join(chunks)
    det = detect_file_type(
        data, file.filename, max_zip_uncompressed=int(st.settings.max_zip_uncompressed_mb * 1024 * 1024)
    )
    sha = hashlib.sha256(data).hexdigest()
    filename = sanitize_filename(file.filename)
    idem = idempotency_key(request)
    req_hash = hashlib.sha256(f"{sha}|{filename}".encode()).hexdigest()
    with st.Session() as s:
        if idem:
            existing = find_idempotent(s, tenant, "documents", idem, req_hash)
            if existing:
                doc = s.get(Document, existing)
                if doc is not None and doc.tenant_id == tenant:
                    response.status_code = 200
                    response.headers["Idempotent-Replayed"] = "true"
                    return doc_out(doc)
        doc = new_document(st, s, tenant, data, filename, det, sha)
        if idem:
            save_idempotent(s, tenant, "documents", idem, req_hash, doc.id)
        s.commit()
    response.headers["Location"] = f"/v1/documents/{doc.id}"
    return doc_out(doc)


def new_document(st, s, tenant: str, data: bytes, filename: str, det, sha: str) -> Document:
    """Store an accepted upload and add its Document row to the session (not committed)."""
    doc = Document(
        tenant_id=tenant,
        filename=filename,
        media_type=det.media_type,
        file_type=det.file_type.value,
        size_bytes=len(data),
        sha256=sha,
        storage_key="",
    )
    if st.settings.retention_hours > 0:
        from datetime import timedelta

        doc.expires_at = utcnow() + timedelta(hours=st.settings.retention_hours)
    s.add(doc)
    s.flush()
    doc.storage_key = document_key(tenant, doc.id)
    st.storage.put(doc.storage_key, data)
    DOCUMENTS_UPLOADED.labels(file_type=det.file_type.value).inc()
    return doc


def _get_doc(request: Request, tenant: str, document_id: str) -> Document:
    with state(request).Session() as s:
        doc = s.get(Document, document_id)
        if doc is None or doc.tenant_id != tenant:
            raise NotFound("Document not found")
        return scope.check_document(request, s, doc)


@router.get("/documents", response_model=Page, tags=["documents"])
def list_documents(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = None,
    tenant: str = Depends(get_tenant),
):
    with state(request).Session() as s:
        q = select(Document).where(Document.tenant_id == tenant)
        visible = scope.document_clause(request)
        if visible is not None:
            q = q.where(visible)
        f = _cursor_filter(Document, cursor)
        if f is not None:
            q = q.where(f)
        rows = s.scalars(q.order_by(Document.created_at.desc(), Document.id.desc()).limit(limit + 1)).all()
    rows, has_more, nxt = _paginate(list(rows), limit)
    return Page(data=[doc_out(d) for d in rows], has_more=has_more, next_cursor=nxt)


@router.get(
    "/documents/{document_id}",
    response_model=DocumentOut,
    tags=["documents"],
    responses={404: {"model": ErrorResponse}},
)
def get_document(request: Request, document_id: str, tenant: str = Depends(get_tenant)):
    return doc_out(_get_doc(request, tenant, document_id))


@router.get("/documents/{document_id}/content", tags=["documents"], responses={404: {"model": ErrorResponse}})
def get_document_content(request: Request, document_id: str, tenant: str = Depends(get_tenant)):
    """Download the original file. Only PDF/PNG/JPEG are served inline; everything else as attachment."""
    doc = _get_doc(request, tenant, document_id)
    data = state(request).storage.get(doc.storage_key)
    inline = doc.file_type in ("pdf", "png", "jpeg")
    disposition = "inline" if inline else "attachment"
    return Response(
        content=data,
        media_type=doc.media_type if inline else "application/octet-stream",
        headers={
            "Content-Disposition": f'{disposition}; filename="{doc.filename}"',
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, no-store",
        },
    )


@router.get(
    "/documents/{document_id}/pages/{page}/image",
    tags=["documents"],
    responses={404: {"model": ErrorResponse}},
)
def get_page_image(request: Request, document_id: str, page: int, tenant: str = Depends(get_tenant)):
    """PNG preview of a page. Previews are rendered by the isolated worker during extraction."""
    doc = _get_doc(request, tenant, document_id)
    st = state(request)
    key = document_key(tenant, doc.id, f"page-{page}.png")
    if page < 1 or not st.storage.exists(key):
        raise NotFound(
            "Preview not available (run an extraction first, or the page is out of range)",
            code="preview_not_ready",
        )
    return Response(
        content=st.storage.get(key), media_type="image/png", headers={"Cache-Control": "private, max-age=300"}
    )


@router.delete(
    "/documents/{document_id}", status_code=204, tags=["documents"], responses={404: {"model": ErrorResponse}}
)
def delete_document(request: Request, document_id: str, tenant: str = Depends(get_tenant)):
    """Delete a document, its stored files, previews and all extraction results."""
    scope.require(request, "delete")
    st = state(request)
    with st.Session() as s:
        doc = s.get(Document, document_id)
        if doc is None or doc.tenant_id != tenant:
            raise NotFound("Document not found")
        scope.check_document(request, s, doc)
        remove_documents(st, s, tenant, [doc])
    return Response(status_code=204)


def remove_documents(st, s, tenant: str, docs: list[Document]) -> None:
    """Delete documents with their extractions (and so their review history) and stored files.

    Queued or running jobs are asked to stop first. Commits the session.
    """
    if not docs:
        return
    ids = [d.id for d in docs]
    jobs = s.scalars(select(Extraction).where(Extraction.document_id.in_(ids))).all()
    for job in jobs:
        if job.status in ("queued", "running"):
            job.cancel_requested = True
    s.commit()
    for job in jobs:
        s.delete(job)
    s.flush()  # delete children first; the FK cascade would otherwise race the ORM
    for doc in docs:
        st.storage.delete_prefix(document_prefix(tenant, doc.id))
        s.delete(doc)
    s.commit()


# --- extractions ----------------------------------------------------------------------------


def _get_ext(request: Request, tenant: str, extraction_id: str) -> Extraction:
    with state(request).Session() as s:
        e = s.get(Extraction, extraction_id)
        if e is None or e.tenant_id != tenant:
            raise NotFound("Extraction not found")
        return scope.check_extraction(request, s, e)


@router.post(
    "/extractions",
    status_code=202,
    response_model=ExtractionOut,
    tags=["extractions"],
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def create_extraction(
    request: Request, response: Response, body: ExtractionCreate, tenant: str = Depends(get_tenant)
):
    """Queue an asynchronous extraction job. Poll GET /v1/extractions/{id} for status."""
    st = state(request)
    idem = idempotency_key(request)
    req_hash = hashlib.sha256(
        json.dumps(body.model_dump(by_alias=True), sort_keys=True, default=str).encode()
    ).hexdigest()
    with st.Session() as s:
        if idem:
            existing = find_idempotent(s, tenant, "extractions", idem, req_hash)
            if existing:
                e = s.get(Extraction, existing)
                if e is not None:
                    response.status_code = 200
                    response.headers["Idempotent-Replayed"] = "true"
                    return ext_out(e)
        doc = s.get(Document, body.document_id)
        if doc is None or doc.tenant_id != tenant:
            raise NotFound("Document not found")
        scope.check_document(request, s, doc)
        schema = body.json_schema
        rules = body.rules
        if body.schema_id:
            if schema is not None:
                raise InvalidRequest("Provide either schema or schema_id, not both")
            saved = s.get(SavedSchema, body.schema_id)
            if saved is None or saved.tenant_id != tenant:
                raise NotFound("Schema not found")
            schema = saved.json_schema
            rules = rules if rules is not None else saved.rules
        spec = ExtractionSpec.build(
            template=body.template,
            schema=schema,
            rules=rules,
            mode=body.mode,
            provider=body.provider,
            model=body.model,
            ocr=body.ocr,
            max_pages=body.max_pages,
            include_layout=body.include_layout,
        )
        if spec.provider:
            # Fail fast on misconfiguration (unconfigured provider or local-only violation).
            from ..providers import get_provider

            get_provider(spec.provider, st.settings, model=spec.model).close()
        job = Extraction(
            tenant_id=tenant,
            document_id=doc.id,
            schema_id=body.schema_id,
            template=spec.template,
            template_version=spec.template_version,
            spec=spec.to_dict(),
            mode=spec.mode,
            provider=spec.provider,
            model=spec.model,
            max_attempts=st.settings.max_attempts,
        )
        s.add(job)
        s.flush()
        if idem:
            save_idempotent(s, tenant, "extractions", idem, req_hash, job.id)
        try:
            s.commit()
        except IntegrityError:
            # The same Idempotency-Key was committed by a concurrent request: drop this job
            # and replay that request's extraction, as for a later retry.
            s.rollback()
            existing = find_idempotent(s, tenant, "extractions", idem, req_hash) if idem else None
            e = s.get(Extraction, existing) if existing else None
            if e is None:
                raise
            response.status_code = 200
            response.headers["Idempotent-Replayed"] = "true"
            return ext_out(e)
        response.headers["Location"] = f"/v1/extractions/{job.id}"
        return ext_out(job)


@router.get("/extractions", response_model=Page, tags=["extractions"])
def list_extractions(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = None,
    status: str | None = Query(None, pattern="^(queued|running|succeeded|failed|cancelled)$"),
    document_id: str | None = None,
    tenant: str = Depends(get_tenant),
):
    with state(request).Session() as s:
        q = select(Extraction).where(Extraction.tenant_id == tenant)
        visible = scope.extraction_clause(request)
        if visible is not None:
            q = q.where(visible)
        if status:
            q = q.where(Extraction.status == status)
        if document_id:
            q = q.where(Extraction.document_id == document_id)
        f = _cursor_filter(Extraction, cursor)
        if f is not None:
            q = q.where(f)
        rows = s.scalars(
            q.order_by(Extraction.created_at.desc(), Extraction.id.desc()).limit(limit + 1)
        ).all()
        docs = {
            d.id: d
            for d in s.scalars(select(Document).where(Document.id.in_({r.document_id for r in rows}))).all()
        }
    rows, has_more, nxt = _paginate(list(rows), limit)
    data = []
    for r in rows:
        item = ext_out(r).model_dump(mode="json")
        d = docs.get(r.document_id)
        item["document"] = {"filename": d.filename, "file_type": d.file_type} if d else None
        data.append(item)
    return Page(data=data, has_more=has_more, next_cursor=nxt)


@router.get(
    "/extractions/{extraction_id}",
    response_model=ExtractionOut,
    tags=["extractions"],
    responses={404: {"model": ErrorResponse}},
)
def get_extraction(request: Request, extraction_id: str, tenant: str = Depends(get_tenant)):
    e = _get_ext(request, tenant, extraction_id)
    out = ext_out(e)
    with state(request).Session() as s:
        d = s.get(Document, e.document_id)
        # As in the list: the web UI titles a result with the file's name.
        out.document = {"filename": d.filename, "file_type": d.file_type} if d else None
    return out


@router.post(
    "/extractions/{extraction_id}/cancel",
    response_model=ExtractionOut,
    tags=["extractions"],
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def cancel_extraction(request: Request, extraction_id: str, tenant: str = Depends(get_tenant)):
    with state(request).Session() as s:
        e = s.get(Extraction, extraction_id)
        if e is None or e.tenant_id != tenant:
            raise NotFound("Extraction not found")
        scope.check_extraction(request, s, e)
        if e.status in ("succeeded", "failed", "cancelled"):
            raise Conflict(f"Extraction already {e.status}")
        e.cancel_requested = True
        if e.status == "queued":
            e.status, e.finished_at = "cancelled", utcnow()
        s.commit()
        return ext_out(e)


def _result_or_409(e: Extraction) -> dict[str, Any]:
    if e.status != "succeeded" or not e.result:
        raise Conflict(f"Result not available: extraction is {e.status}", code="result_not_ready")
    return e.result


@router.get(
    "/extractions/{extraction_id}/result",
    tags=["extractions"],
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def get_result(request: Request, extraction_id: str, tenant: str = Depends(get_tenant)):
    """Full result: data, per-field evidence/validation/quality, rules, classification, document text.

    ``validation`` is the extractor's check of what it read. When corrections are stored,
    ``corrected_validation`` checks the corrected values (schema and rules), as PUT /corrections
    returned it; otherwise it is null."""
    e = _get_ext(request, tenant, extraction_id)
    result = dict(_result_or_409(e))
    result["id"] = e.id
    result["document_id"] = e.document_id
    result["corrected_data"] = e.corrected_data
    result["corrected_at"] = as_utc(e.corrected_at).isoformat() if e.corrected_at else None
    result["corrected_validation"] = (
        _validate_data(e, result, e.corrected_data) if e.corrected_data is not None else None
    )
    return result


def _validate_data(e: Extraction, result: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """Schema validation and rules for ``data`` (corrected values), as the extractor ran them."""
    errors = validate_instance(result.get("schema") or {}, data)
    rules = run_rules((e.spec or {}).get("rules", []), data)
    return {"schema_valid": not errors, "errors": errors, "rules": rules}


@router.put(
    "/extractions/{extraction_id}/corrections",
    tags=["extractions"],
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def put_corrections(
    request: Request, extraction_id: str, body: CorrectionIn, tenant: str = Depends(get_tenant)
):
    """Store human-corrected data next to the original result (the original is kept)."""
    with state(request).Session() as s:
        _lock_review(s, tenant, extraction_id)
        e = s.get(Extraction, extraction_id)
        if e is None or e.tenant_id != tenant:
            raise NotFound("Extraction not found")
        scope.check_extraction(request, s, e)
        result = _result_or_409(e)
        validation = _validate_data(e, result, body.data)
        # Keep the review history complete: every changed field is logged, and a change to an
        # approved field means the invoice needs approval again.
        before = review.current_data(result, e.corrected_data)
        now = utcnow()
        for field, previous, new in review.changed_top_level(before, body.data):
            s.add(
                ReviewEvent(
                    tenant_id=tenant,
                    extraction_id=e.id,
                    kind="correction",
                    field=field[:255],
                    previous_value=previous,
                    new_value=new,
                    source="corrections_api",
                    created_at=now,
                    **_attribution(request, None),
                )
            )
        e.corrected_data = body.data
        e.corrected_at = now
        s.commit()
        return {
            "id": e.id,
            "corrected_data": body.data,
            "corrected_at": as_utc(e.corrected_at).isoformat(),  # type: ignore[union-attr]
            "validation": validation,
        }


@router.get(
    "/extractions/{extraction_id}/export",
    tags=["extractions"],
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def export_extraction(
    request: Request,
    extraction_id: str,
    format: str = Query("json", pattern="^(json|csv)$"),
    corrected: bool = Query(True, description="Use corrected data when available"),
    tenant: str = Depends(get_tenant),
):
    e = _get_ext(request, tenant, extraction_id)
    result = _result_or_409(e)
    data = e.corrected_data if corrected else None
    if format == "csv":
        body, media = to_csv(result, data), "text/csv; charset=utf-8"
    else:
        body, media = to_json(result, data), "application/json"
    return Response(
        content=body,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{e.id}.{format}"'},
    )


# --- review ---------------------------------------------------------------------------------


def _review_context(
    request: Request, s, tenant: str, extraction_id: str
) -> tuple[Extraction, dict[str, Any], list[str]]:
    e = s.get(Extraction, extraction_id)
    if e is None or e.tenant_id != tenant:
        raise NotFound("Extraction not found")
    scope.check_extraction(request, s, e)
    result = _result_or_409(e)
    fields = review.review_fields(e.template)
    if fields is None:
        raise Conflict(
            "Review is available for extractions with the invoice template", code="review_not_available"
        )
    return e, result, fields


def _lock_review(s, tenant: str, extraction_id: str) -> None:
    """Take the write lock on the extraction before a review write reads anything.

    Every write to an invoice's review (a correction, an entered value, a duplicate decision, an
    approval) starts with this no-op UPDATE of the extraction row, so writes to one invoice run
    one after the other and each reads the values the previous one committed: an approval
    records exactly the values current when it commits. On PostgreSQL it locks the row until
    commit; on SQLite (pysqlite starts the transaction at the first write) it takes the
    database write lock, which other writers wait for (busy_timeout)."""
    s.execute(
        update(Extraction)
        .where(Extraction.id == extraction_id, Extraction.tenant_id == tenant)
        .values(tenant_id=Extraction.tenant_id)
        .execution_options(synchronize_session=False)
    )


def _review_version(s, extraction_id: str) -> int:
    """How many review events (corrections, entered values, duplicate decisions, approvals) the
    extraction has: the review's ``version``. It only grows."""
    return s.scalar(
        select(func.count()).select_from(ReviewEvent).where(ReviewEvent.extraction_id == extraction_id)
    )


def _events(s, extraction_id: str) -> list[ReviewEvent]:
    return list(
        s.scalars(
            select(ReviewEvent).where(ReviewEvent.extraction_id == extraction_id).order_by(ReviewEvent.id)
        ).all()
    )


def _attribution(request: Request, typed: str | None, *, required: bool = False) -> dict[str, Any]:
    """reviewer, actor_type and actor_id for a review event. A signed-in staff account is recorded
    under its own name whatever name was sent; an API-key caller's name is the one it sent
    (required for approvals and duplicate decisions), recorded as not verified."""
    who: Actor = actor(request)
    if who.is_staff:
        return {"reviewer": (who.name or "")[:100], **who.event_fields()}
    name = (typed or "").strip() or None
    if required and name is None:
        raise InvalidRequest("A reviewer name is required", code="reviewer_required")
    return {"reviewer": name, **who.event_fields()}


def _event_out(ev: ReviewEvent) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": ev.id,
        "kind": ev.kind,
        "reviewer": ev.reviewer,
        # True only for a signed-in staff account; otherwise the name is what was typed in.
        "reviewer_verified": ev.actor_type == "staff",
        "actor": {"type": ev.actor_type, "id": ev.actor_id} if ev.actor_type else None,
        "source": ev.source,
        "created_at": as_utc(ev.created_at).isoformat(),  # type: ignore[union-attr]
    }
    if ev.kind == "correction":
        out.update(field=ev.field, previous_value=ev.previous_value, new_value=ev.new_value)
    elif ev.kind == "duplicate_decision":
        payload = ev.new_value or {}
        out.update(
            other_extraction_id=payload.get("other_extraction_id"),
            other_filename=payload.get("other_filename"),
            decision=payload.get("decision"),
            reason=payload.get("reason"),
        )
    else:
        out.update(
            values=(ev.new_value or {}).get("values"),
            acknowledged_issues=(ev.new_value or {}).get("acknowledged_issues", []),
        )
    return out


def _current(e: Extraction, result: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """(values read from the document with corrections, values a reviewer entered)."""
    return review.current_data(result, e.corrected_data), dict(e.entered_data or {})


def _placement(s, tenant: str, e: Extraction) -> dict[str, Any]:
    """Where the invoice is (batch, client) and its possible duplicates in the client's batches."""
    found = workspace.item_of_extraction(s, tenant, e.id)
    if found is None:
        return {"batch": None, "client": None, "matches": [], "dup": None}
    item, batch = found
    client = workspace.client_of(s, tenant, batch)
    matches = workspace.duplicate_matches(s, tenant, batch).get(e.id, [])
    return {
        "batch": {"id": batch.id, "name": batch.name, "item_id": item.id},
        "client": {
            "id": client.id,
            "name": client.name,
            "accounting_system": client.accounting_system,
            "default_currency": client.default_currency,
        }
        if client
        else None,
        "matches": matches,
        "dup": duplicates.summary(e.id, matches),
    }


def _review_out(
    s,
    e: Extraction,
    result: dict[str, Any],
    fields: list[str],
    *,
    tenant: str,
    profile: accounting.Profile | None = None,
) -> dict[str, Any]:
    events = _events(s, e.id)
    data, entered = _current(e, result)
    template = e.template
    status, approval = review.review_status(events, review.all_fields(template))
    doc = s.get(Document, e.document_id)
    where = _placement(s, tenant, e)
    profile = profile or accounting.GENERIC
    return {
        "object": "review",
        "extraction_id": e.id,
        "document_id": e.document_id,
        "document": {"filename": doc.filename, "file_type": doc.file_type} if doc else None,
        "template": template,
        "version": len(events),
        "status": status,
        "can_export": status == "approved",
        "approval": _event_out(approval) if approval is not None else None,
        **review.evaluate(
            result,
            (e.spec or {}).get("rules", []),
            data,
            fields,
            quiet=review.QUIET_WHEN_EMPTY.get(template or "", set()),
            entered=entered,
            entered_names=review.entered_fields(template),
        ),
        "batch": where["batch"],
        "client": where["client"],
        "duplicates": where["matches"],
        "duplicate_summary": where["dup"],
        "accounting": accounting.readiness(profile, {**data, **entered}, where["dup"]),
        "history": [_event_out(ev) for ev in events],
    }


def _review_profile(request: Request, name: str | None) -> accounting.Profile | None:
    if name is None:
        return None
    profiles = state(request).export_profiles
    if name not in profiles:
        raise InvalidRequest(
            f"Unknown export profile '{name}'",
            code="unknown_export_profile",
            details={"profiles": list(profiles)},
        )
    return profiles[name]


@router.get(
    "/extractions/{extraction_id}/review",
    tags=["review"],
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def get_review(
    request: Request,
    extraction_id: str,
    profile: str | None = Query(
        None, description="Accounting profile to check readiness against (default: accounting)"
    ),
    tenant: str = Depends(get_tenant),
):
    """Reviewed values (issues first), re-run validation, unresolved issues, approval and history;
    for an invoice in a batch, its possible duplicates and whether it is ready for the accounting
    export."""
    prof = _review_profile(request, profile)
    with state(request).Session() as s:
        e, result, fields = _review_context(request, s, tenant, extraction_id)
        return _review_out(s, e, result, fields, tenant=tenant, profile=prof)


@router.post(
    "/extractions/{extraction_id}/review/corrections",
    tags=["review"],
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def post_review_corrections(
    request: Request, extraction_id: str, body: ReviewCorrectionsIn, tenant: str = Depends(get_tenant)
):
    """Correct reviewed fields, or enter the accounting fields (account_code, tax_code,
    description). Each changed field is logged with its previous value; the extractor's original
    result is kept. Changing any reviewed field of an approved invoice withdraws the approval."""
    with state(request).Session() as s:
        _lock_review(s, tenant, extraction_id)
        e, result, fields = _review_context(request, s, tenant, extraction_id)
        schema = result.get("schema") or {}
        entered_names = review.entered_fields(e.template)
        allowed = [*fields, *entered_names]
        unknown = sorted(set(body.changes) - set(allowed))
        if unknown:
            raise InvalidRequest(
                f"Not a reviewed field: {', '.join(unknown)}", details={"reviewed_fields": allowed}
            )
        try:
            changes = {
                k: review.normalize_entered(k, v)
                if k in entered_names
                else review.normalize_value(schema, k, v)
                for k, v in body.changes.items()
            }
        except review.ReviewValueError as exc:
            raise InvalidRequest(str(exc), code="invalid_value", details={"field": exc.field}) from exc
        data, entered = _current(e, result)
        now = utcnow()
        who = _attribution(request, body.reviewer)
        changed_data = changed_entered = False
        for field, value in changes.items():
            target = entered if field in entered_names else data
            if review.same_value(target.get(field), value):
                continue
            s.add(
                ReviewEvent(
                    tenant_id=tenant,
                    extraction_id=e.id,
                    kind="correction",
                    field=field,
                    previous_value=target.get(field),
                    new_value=value,
                    source="review",
                    created_at=now,
                    **who,
                )
            )
            target[field] = value
            if field in entered_names:
                changed_entered = True
            else:
                changed_data = True
        if changed_data:
            e.corrected_data = data
            e.corrected_at = now
        if changed_entered:
            e.entered_data = {k: v for k, v in entered.items() if v is not None} or None
        s.commit()
        return _review_out(s, e, result, fields, tenant=tenant)


@router.post(
    "/extractions/{extraction_id}/review/approve",
    tags=["review"],
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def approve_review(
    request: Request, extraction_id: str, body: ReviewApproveIn, tenant: str = Depends(get_tenant)
):
    """Approve the reviewed values. Blocking issues (an empty required field, an invalid value)
    prevent approval; warnings (failed rules, empty optional fields) must be acknowledged. The
    approval records every reviewed and entered value.

    With ``expected_version`` (the review ``version`` the reviewer saw), a review that changed since
    is not approved: 409 review_changed. The approval is atomic: it records the values current
    when it commits, and a change that slipped in between makes it fail with review_changed.
    Preparers cannot approve (403 permission_denied)."""
    scope.require(request, "review.approve")
    who = _attribution(request, body.reviewer, required=True)
    with state(request).Session() as s:
        _lock_review(s, tenant, extraction_id)
        e, result, fields = _review_context(request, s, tenant, extraction_id)
        current = _review_out(s, e, result, fields, tenant=tenant)
        version = current["version"]
        if body.expected_version is not None and body.expected_version != version:
            raise _review_changed(version)
        if current["status"] == "approved":
            return current
        blocking = [i for i in current["issues"] if i["severity"] == "blocking"]
        if blocking:
            raise Conflict(
                "Resolve the blocking issues before approving",
                code="review_blocked",
                details={"issues": blocking},
            )
        warnings = [i for i in current["issues"] if i["severity"] == "warning"]
        if warnings and not body.acknowledge_issues:
            raise Conflict(
                f"{len(warnings)} unresolved issue(s): resolve them or approve with acknowledge_issues",
                code="unresolved_issues",
                details={"issues": warnings},
            )
        data, entered = _current(e, result)
        s.add(
            ReviewEvent(
                tenant_id=tenant,
                extraction_id=e.id,
                kind="approval",
                new_value={
                    "values": review.snapshot({**data, **entered}, review.all_fields(e.template)),
                    "acknowledged_issues": warnings,
                },
                source="review",
                created_at=utcnow(),
                **who,
            )
        )
        s.flush()
        # The lock above makes this hold; checked anyway so that a review write that did not
        # take the lock can never leave an approval of values that were not current.
        now = _review_version(s, e.id)
        if now != version + 1:
            s.rollback()
            raise _review_changed(now - 1)
        s.commit()
        return _review_out(s, e, result, fields, tenant=tenant)


def _review_changed(current_version: int) -> Conflict:
    return Conflict(
        "The review changed since it was read: reload it and approve again",
        code="review_changed",
        details={"current_version": current_version},
    )


@router.post(
    "/extractions/{extraction_id}/review/duplicates",
    tags=["review"],
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def decide_duplicate(
    request: Request, extraction_id: str, body: DuplicateDecisionIn, tenant: str = Depends(get_tenant)
):
    """Resolve a possible duplicate: ``not_duplicate`` (both invoices are genuine) or
    ``duplicate`` (this invoice repeats the other one: it is left out of accounting exports;
    nothing is deleted). The decision, the reason and the reviewer are kept in the history; a
    later decision on the same pair replaces it. The other invoice must be a current match."""
    who = _attribution(request, body.reviewer, required=True)
    with state(request).Session() as s:
        _lock_review(s, tenant, extraction_id)
        e, result, fields = _review_context(request, s, tenant, extraction_id)
        where = _placement(s, tenant, e)
        match = next(
            (m for m in where["matches"] if m["other"]["extraction_id"] == body.other_extraction_id), None
        )
        if match is None:
            raise Conflict(
                "That invoice is not a possible duplicate of this one (anymore)",
                code="not_a_duplicate_match",
                details={"other_extraction_id": body.other_extraction_id},
            )
        s.add(
            ReviewEvent(
                tenant_id=tenant,
                extraction_id=e.id,
                kind="duplicate_decision",
                field=body.other_extraction_id,
                new_value={
                    "other_extraction_id": body.other_extraction_id,
                    "other_filename": match["other"]["filename"],
                    "other_batch_id": match["other"]["batch_id"],
                    "decision": body.decision,
                    "reason": body.reason.strip(),
                    "level": match["level"],
                    "signals": match["signals"],
                },
                source="review",
                created_at=utcnow(),
                **who,
            )
        )
        s.commit()
        return _review_out(s, e, result, fields, tenant=tenant)


@router.get(
    "/extractions/{extraction_id}/review/export",
    tags=["review"],
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def export_review(
    request: Request,
    extraction_id: str,
    format: str = Query("csv", pattern="^(csv|json)$"),
    tenant: str = Depends(get_tenant),
):
    """Approved values only: one CSV row per invoice, or JSON with the original values and the
    history. Refused (409 approval_required) until the current values are approved. Preparers
    cannot export (403 permission_denied)."""
    scope.require(request, "export.create")
    with state(request).Session() as s:
        e, result, fields = _review_context(request, s, tenant, extraction_id)
        out = _review_out(s, e, result, fields, tenant=tenant)
        if out["status"] != "approved":
            raise Conflict(
                "Approve the invoice before exporting approved values"
                if out["status"] != "changed_after_approval"
                else "Approved values were changed: approve the invoice again before exporting",
                code="approval_required",
                details={"status": out["status"]},
            )
        approval = out["approval"]
        values = approval["values"]
        filename = (out["document"] or {}).get("filename") or ""
        if format == "csv":
            csv_fields = review.approved_csv_fields(e.template)
            content = review.approved_csv(
                result.get("schema") or {},
                csv_fields,
                values,
                {f: (result.get("data") or {}).get(f) for f in csv_fields},
                approval["reviewer"],
                approval["created_at"],
                filename,
                e.id,
            )
            media = "text/csv; charset=utf-8"
        else:
            payload = {
                "extraction_id": e.id,
                "document": filename,
                "approved_values": values,
                "original_values": {f: (result.get("data") or {}).get(f) for f in fields},
                "approval": approval,
                "history": out["history"],
            }
            content, media = (
                json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"),
                "application/json",
            )
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{e.id}-approved.{format}"'},
    )


@router.delete(
    "/extractions/{extraction_id}",
    status_code=204,
    tags=["extractions"],
    responses={404: {"model": ErrorResponse}},
)
def delete_extraction(request: Request, extraction_id: str, tenant: str = Depends(get_tenant)):
    scope.require(request, "delete")
    with state(request).Session() as s:
        e = s.get(Extraction, extraction_id)
        if e is None or e.tenant_id != tenant:
            raise NotFound("Extraction not found")
        scope.check_extraction(request, s, e)
        if e.status in ("queued", "running"):
            raise Conflict("Cancel the extraction before deleting it")
        s.delete(e)
        s.commit()
    return Response(status_code=204)


# --- templates & schemas ----------------------------------------------------------------------


@router.get("/templates", tags=["templates"])
def templates_index(_: str = Depends(get_tenant)):
    return {"object": "list", "data": list_templates()}


@router.get("/templates/{name}", tags=["templates"], responses={404: {"model": ErrorResponse}})
def template_detail(name: str, _: str = Depends(get_tenant)):
    return get_template(name)


@router.post(
    "/schemas",
    status_code=201,
    response_model=SchemaOut,
    response_model_by_alias=True,
    tags=["schemas"],
    responses={422: {"model": ErrorResponse}},
)
def create_schema(request: Request, body: SchemaCreate, tenant: str = Depends(get_tenant)):
    scope.require(request, "configure")
    scope.require_all_clients(request, "change saved schemas")
    check_user_schema(body.json_schema)
    if not isinstance(body.rules, list):
        raise InvalidRequest("rules must be a list")
    with state(request).Session() as s:
        rec = SavedSchema(
            tenant_id=tenant,
            name=body.name,
            description=body.description,
            json_schema=body.json_schema,
            rules=body.rules,
        )
        s.add(rec)
        s.commit()
        return SchemaOut(
            id=rec.id,
            name=rec.name,
            description=rec.description,
            json_schema=rec.json_schema,
            rules=rec.rules,
            created_at=as_utc(rec.created_at),
        )  # type: ignore[arg-type]


@router.get("/schemas", response_model=Page, tags=["schemas"])
def list_schemas(
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    cursor: str | None = None,
    tenant: str = Depends(get_tenant),
):
    with state(request).Session() as s:
        q = select(SavedSchema).where(SavedSchema.tenant_id == tenant)
        f = _cursor_filter(SavedSchema, cursor)
        if f is not None:
            q = q.where(f)
        rows = s.scalars(
            q.order_by(SavedSchema.created_at.desc(), SavedSchema.id.desc()).limit(limit + 1)
        ).all()
    rows, has_more, nxt = _paginate(list(rows), limit)
    data = [
        SchemaOut(
            id=r.id,
            name=r.name,
            description=r.description,
            json_schema=r.json_schema,
            rules=r.rules,
            created_at=as_utc(r.created_at),
        ).model_dump(by_alias=True, mode="json")  # type: ignore[arg-type]
        for r in rows
    ]
    return Page(data=data, has_more=has_more, next_cursor=nxt)


@router.get(
    "/schemas/{schema_id}",
    response_model=SchemaOut,
    response_model_by_alias=True,
    tags=["schemas"],
    responses={404: {"model": ErrorResponse}},
)
def get_schema(request: Request, schema_id: str, tenant: str = Depends(get_tenant)):
    with state(request).Session() as s:
        r = s.get(SavedSchema, schema_id)
        if r is None or r.tenant_id != tenant:
            raise NotFound("Schema not found")
        return SchemaOut(
            id=r.id,
            name=r.name,
            description=r.description,
            json_schema=r.json_schema,
            rules=r.rules,
            created_at=as_utc(r.created_at),
        )  # type: ignore[arg-type]


@router.delete(
    "/schemas/{schema_id}", status_code=204, tags=["schemas"], responses={404: {"model": ErrorResponse}}
)
def delete_schema(request: Request, schema_id: str, tenant: str = Depends(get_tenant)):
    scope.require(request, "configure")
    scope.require_all_clients(request, "change saved schemas")
    with state(request).Session() as s:
        r = s.get(SavedSchema, schema_id)
        if r is None or r.tenant_id != tenant:
            raise NotFound("Schema not found")
        s.delete(r)
        s.commit()
    return Response(status_code=204)


# --- settings, providers, samples ------------------------------------------------------------


@router.get("/public-info", tags=["system"])
def get_public_info(request: Request):
    """What the public home page may say about this server, without an API key: where to request
    a pilot (``PERSISTORA_PILOT_CONTACT``), where to get support (``PERSISTORA_SUPPORT_CONTACT``,
    else the pilot contact), whether workspace pages need a key, the retention period and whether
    cloud AI calls are blocked. Nothing here is secret or per tenant."""
    s = state(request).settings
    return {
        "pilot_contact": s.pilot_contact_href,
        "support_contact": s.support_contact_href,
        "auth_enabled": s.auth_enabled,
        "retention_hours": s.retention_hours,
        "local_only": s.local_only,
    }


@router.get("/settings", tags=["system"])
def get_settings_view(request: Request, _: str = Depends(get_tenant)):
    """Non-secret server configuration, for the web UI's settings page."""
    s = state(request).settings
    return {
        "version": __version__,
        "local_only": s.local_only,
        "auth_enabled": s.auth_enabled,
        "ocr_engine": s.ocr_engine,
        "isolation": s.isolation,
        "retention_hours": s.retention_hours,
        "limits": {
            "max_upload_mb": s.max_upload_mb,
            "max_pages": s.max_pages,
            "max_image_pixels": s.max_image_pixels,
            "job_timeout_seconds": s.job_timeout_seconds,
            "rate_limit_per_minute": s.rate_limit_per_minute,
        },
        "providers": provider_status(s),
    }


@router.get("/providers", tags=["system"])
def list_providers(request: Request, _: str = Depends(get_tenant)):
    return {"object": "list", "data": provider_status(state(request).settings)}


def _samples() -> dict[str, Any]:
    root = resources.files("persistora_extract") / "samples"
    out = {}
    for f in root.iterdir():
        if f.name.endswith((".pdf", ".png", ".jpg")):
            stem = f.name.rsplit(".", 1)[0]
            out[stem] = f
    return out


@router.get("/samples", tags=["system"])
def list_samples(_: str = Depends(get_tenant)):
    """Bundled fictional sample documents for demos."""
    data = []
    for name, f in sorted(_samples().items()):
        template = name.split("-")[0]
        data.append({"name": name, "filename": f.name, "template": template})
    return {"object": "list", "data": data}


@router.post(
    "/samples/{name}",
    status_code=201,
    response_model=DocumentOut,
    tags=["system"],
    responses={404: {"model": ErrorResponse}},
)
def create_sample_document(request: Request, name: str, tenant: str = Depends(get_tenant)):
    """Create a document from a bundled sample (used by the landing-page demo)."""
    scope.require_all_clients(request, "upload files outside a batch")
    samples = _samples()
    if name not in samples:
        raise NotFound("Unknown sample")
    data = samples[name].read_bytes()
    det = detect_file_type(data, samples[name].name)
    st = state(request)
    with st.Session() as s:
        # Stored like an upload, so the retention period (expires_at) applies to it too.
        doc = new_document(st, s, tenant, data, samples[name].name, det, hashlib.sha256(data).hexdigest())
        s.commit()
        return doc_out(doc)
