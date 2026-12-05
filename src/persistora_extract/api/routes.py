"""Versioned REST API routes (/v1)."""

from __future__ import annotations

import hashlib
import json
from importlib import resources
from typing import Any

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from sqlalchemy import and_, or_, select

from .. import __version__
from ..db import Document, Extraction, SavedSchema, as_utc, utcnow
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
from .deps import (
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
    ErrorResponse,
    ExtractionCreate,
    ExtractionOut,
    Page,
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
    """Upload a document (PDF, PNG, JPEG, DOCX, XLSX, CSV, TXT, HTML). The type is detected from content."""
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
        if idem:
            save_idempotent(s, tenant, "documents", idem, req_hash, doc.id)
        s.commit()
    DOCUMENTS_UPLOADED.labels(file_type=det.file_type.value).inc()
    response.headers["Location"] = f"/v1/documents/{doc.id}"
    return doc_out(doc)


def _get_doc(request: Request, tenant: str, document_id: str) -> Document:
    with state(request).Session() as s:
        doc = s.get(Document, document_id)
        if doc is None or doc.tenant_id != tenant:
            raise NotFound("Document not found")
        return doc


@router.get("/documents", response_model=Page, tags=["documents"])
def list_documents(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = None,
    tenant: str = Depends(get_tenant),
):
    with state(request).Session() as s:
        q = select(Document).where(Document.tenant_id == tenant)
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
    st = state(request)
    with st.Session() as s:
        doc = s.get(Document, document_id)
        if doc is None or doc.tenant_id != tenant:
            raise NotFound("Document not found")
        jobs = s.scalars(select(Extraction).where(Extraction.document_id == doc.id)).all()
        for job in jobs:
            if job.status in ("queued", "running"):
                job.cancel_requested = True
        s.commit()
        for job in jobs:
            s.delete(job)
        s.flush()  # delete children first; the FK cascade would otherwise race the ORM
        st.storage.delete_prefix(document_prefix(tenant, doc.id))
        s.delete(doc)
        s.commit()
    return Response(status_code=204)


# --- extractions ----------------------------------------------------------------------------


def _get_ext(request: Request, tenant: str, extraction_id: str) -> Extraction:
    with state(request).Session() as s:
        e = s.get(Extraction, extraction_id)
        if e is None or e.tenant_id != tenant:
            raise NotFound("Extraction not found")
        return e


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
        s.commit()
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
    return ext_out(_get_ext(request, tenant, extraction_id))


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
    """Full result: data, per-field evidence/validation/quality, rules, classification, document text."""
    e = _get_ext(request, tenant, extraction_id)
    result = dict(_result_or_409(e))
    result["id"] = e.id
    result["document_id"] = e.document_id
    result["corrected_data"] = e.corrected_data
    result["corrected_at"] = as_utc(e.corrected_at).isoformat() if e.corrected_at else None
    return result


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
        e = s.get(Extraction, extraction_id)
        if e is None or e.tenant_id != tenant:
            raise NotFound("Extraction not found")
        result = _result_or_409(e)
        schema = result.get("schema") or {}
        errors = validate_instance(schema, body.data)
        rules = run_rules((e.spec or {}).get("rules", []), body.data)
        e.corrected_data = body.data
        e.corrected_at = utcnow()
        s.commit()
        return {
            "id": e.id,
            "corrected_data": body.data,
            "corrected_at": as_utc(e.corrected_at).isoformat(),  # type: ignore[union-attr]
            "validation": {"schema_valid": not errors, "errors": errors, "rules": rules},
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


@router.delete(
    "/extractions/{extraction_id}",
    status_code=204,
    tags=["extractions"],
    responses={404: {"model": ErrorResponse}},
)
def delete_extraction(request: Request, extraction_id: str, tenant: str = Depends(get_tenant)):
    with state(request).Session() as s:
        e = s.get(Extraction, extraction_id)
        if e is None or e.tenant_id != tenant:
            raise NotFound("Extraction not found")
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
    with state(request).Session() as s:
        r = s.get(SavedSchema, schema_id)
        if r is None or r.tenant_id != tenant:
            raise NotFound("Schema not found")
        s.delete(r)
        s.commit()
    return Response(status_code=204)


# --- settings, providers, samples ------------------------------------------------------------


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
    samples = _samples()
    if name not in samples:
        raise NotFound("Unknown sample")
    data = samples[name].read_bytes()
    det = detect_file_type(data, samples[name].name)
    st = state(request)
    with st.Session() as s:
        doc = Document(
            tenant_id=tenant,
            filename=samples[name].name,
            media_type=det.media_type,
            file_type=det.file_type.value,
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            storage_key="",
        )
        s.add(doc)
        s.flush()
        doc.storage_key = document_key(tenant, doc.id)
        st.storage.put(doc.storage_key, data)
        s.commit()
        return doc_out(doc)
