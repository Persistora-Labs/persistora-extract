"""Where an invoice sits (batch, client) and the invoices it is compared with for duplicates.

Every query filters on the tenant of the API key. A client groups batches inside one tenant; it
is never a security boundary, and no query here can reach another tenant's rows.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from .. import duplicates, review
from ..db import Batch, BatchItem, Client, Extraction, ReviewEvent


def client_of(s, tenant: str, batch: Batch) -> Client | None:
    if not batch.client_id:
        return None
    c = s.get(Client, batch.client_id)
    return c if c is not None and c.tenant_id == tenant else None


def item_of_extraction(s, tenant: str, extraction_id: str) -> tuple[BatchItem, Batch] | None:
    """The batch item whose current extraction this is, with its batch, or None."""
    it = s.scalars(
        select(BatchItem).where(BatchItem.extraction_id == extraction_id, BatchItem.tenant_id == tenant)
    ).first()
    if it is None:
        return None
    b = s.get(Batch, it.batch_id)
    if b is None or b.tenant_id != tenant:
        return None
    return it, b


def scope_batches(s, tenant: str, batch: Batch) -> list[Batch]:
    """The batches whose invoices are compared with this batch's: every batch of the same client,
    or only this batch when it has no client."""
    if not batch.client_id:
        return [batch]
    return list(
        s.scalars(select(Batch).where(Batch.tenant_id == tenant, Batch.client_id == batch.client_id)).all()
    )


def duplicate_matches(s, tenant: str, batch: Batch) -> dict[str, list[dict[str, Any]]]:
    """Possible duplicates for every processed invoice in the batch's scope, by extraction id.

    Loads only the extracted values (``result.data``), the corrections and the reviewers'
    decisions, not whole results.
    """
    scope = scope_batches(s, tenant, batch)
    names = {b.id: b.name for b in scope}
    rows = s.execute(
        select(
            BatchItem.id,
            BatchItem.batch_id,
            BatchItem.filename,
            Extraction.id,
            Extraction.template,
            Extraction.corrected_data,
            Extraction.result["data"],
        )
        .join(Extraction, Extraction.id == BatchItem.extraction_id)
        .where(
            BatchItem.batch_id.in_(list(names)),
            BatchItem.tenant_id == tenant,
            Extraction.tenant_id == tenant,
            Extraction.status == "succeeded",
        )
        .order_by(BatchItem.batch_id, BatchItem.position)
    ).all()
    invoices = []
    for item_id, batch_id, filename, ext_id, template, corrected, data in rows:
        fields = review.review_fields(template) or []
        values = corrected if corrected is not None else (data or {})
        invoices.append(
            duplicates.Invoice(
                extraction_id=ext_id,
                item_id=item_id,
                batch_id=batch_id,
                batch_name=names.get(batch_id, ""),
                filename=filename,
                values={f: values.get(f) for f in fields},
            )
        )
    ids = [inv.extraction_id for inv in invoices]
    events = (
        s.scalars(
            select(ReviewEvent).where(
                ReviewEvent.extraction_id.in_(ids),
                ReviewEvent.tenant_id == tenant,
                ReviewEvent.kind == "duplicate_decision",
            )
        ).all()
        if ids
        else []
    )
    return duplicates.find(invoices, duplicates.latest_decisions(list(events)))


def duplicate_summaries(matches: dict[str, list[dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    return {ext_id: duplicates.summary(ext_id, m) for ext_id, m in matches.items()}
