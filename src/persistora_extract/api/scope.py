"""Server-side enforcement of roles and client-level access (see access.py) for API routes.

Two kinds of checks, used together with the tenant checks every route already makes:

- ``require(request, permission)``: the caller's role allows the action, else 403
  ``permission_denied`` with what the person cannot do and whom to ask.
- Visibility: a client-limited account sees only its clients' batches, the files and
  extractions uploaded to those batches, and their export records. Anything else answers 404,
  exactly like another firm's data, so its existence is not revealed. ``*_clause`` functions
  give the SQL filter for lists (None when the caller sees every client).
"""

from __future__ import annotations

from fastapi import Request
from sqlalchemy import exists, select

from ..access import DENIED, ROLE_LABELS, Access
from ..db import Batch, BatchItem, Client, Document, ExportRecord, Extraction
from ..errors import Forbidden, NotFound
from .deps import access


def require(request: Request, permission: str) -> Access:
    acc = access(request)
    if not acc.can(permission):
        label = ROLE_LABELS.get(acc.role, acc.role)
        raise Forbidden(
            f"Your role ({label}) cannot {DENIED.get(permission, permission)}.",
            details={"role": acc.role, "permission": permission},
        )
    return acc


def require_all_clients(request: Request, what: str) -> Access:
    """For work that belongs to no client (files outside a batch, batches without a client,
    new clients): only accounts with every client."""
    acc = access(request)
    if not acc.all_clients:
        raise Forbidden(
            f"Your access is limited to some clients, so you cannot {what}. "
            "Work inside a batch of one of your clients, or ask your firm's owner for access to every client.",
            details={"role": acc.role, "permission": "all_clients"},
            code="client_access_required",
        )
    return acc


def check_client(request: Request, c: Client) -> Client:
    if not access(request).sees_client(c.id):
        raise NotFound("Client not found")
    return c


def check_batch(request: Request, b: Batch) -> Batch:
    if not access(request).sees_client(b.client_id):
        raise NotFound("Batch not found")
    return b


def _visible_docs(ids: frozenset[str]):
    """Documents uploaded to a batch of one of these clients."""
    return (
        select(BatchItem.document_id)
        .join(Batch, Batch.id == BatchItem.batch_id)
        .where(Batch.client_id.in_(list(ids)), BatchItem.document_id.is_not(None))
    )


def document_clause(request: Request):
    acc = access(request)
    return None if acc.client_ids is None else Document.id.in_(_visible_docs(acc.client_ids))


def extraction_clause(request: Request):
    acc = access(request)
    return None if acc.client_ids is None else Extraction.document_id.in_(_visible_docs(acc.client_ids))


def batch_clause(request: Request):
    acc = access(request)
    return None if acc.client_ids is None else Batch.client_id.in_(list(acc.client_ids))


def client_clause(request: Request):
    acc = access(request)
    return None if acc.client_ids is None else Client.id.in_(list(acc.client_ids))


def export_clause(request: Request):
    acc = access(request)
    return None if acc.client_ids is None else ExportRecord.client_id.in_(list(acc.client_ids))


def document_visible(request: Request, s, document_id: str) -> bool:
    acc = access(request)
    if acc.client_ids is None:
        return True
    return bool(
        s.scalar(
            select(
                exists().where(
                    BatchItem.document_id == document_id,
                    BatchItem.batch_id == Batch.id,
                    Batch.client_id.in_(list(acc.client_ids)),
                )
            )
        )
    )


def check_document(request: Request, s, doc: Document) -> Document:
    if not document_visible(request, s, doc.id):
        raise NotFound("Document not found")
    return doc


def check_extraction(request: Request, s, e: Extraction) -> Extraction:
    if not document_visible(request, s, e.document_id):
        raise NotFound("Extraction not found")
    return e


def check_export(request: Request, rec: ExportRecord) -> ExportRecord:
    if not access(request).sees_client(rec.client_id):
        raise NotFound("Export not found")
    return rec
