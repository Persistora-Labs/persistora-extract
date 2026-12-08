"""Batches: many invoices uploaded, reviewed and exported together.

A batch holds items; each item is one uploaded file and its current extraction. This module
holds the pure logic (an item's state, the review queue order, the counts a bookkeeper sees);
the API routes do the storage. Review itself (corrections, approval) is the single-invoice
review in :mod:`persistora_extract.review`, so a batch adds no second way to change a value.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC
from typing import Any

from . import review

# Item states, in the words the batch screen uses.
REJECTED = "rejected"  # refused at upload (unsupported type, too large): no stored file
REMOVED = "removed"  # the document was deleted after upload
PROCESSING = "processing"  # extraction queued or running
FAILED = "failed"  # extraction failed or was cancelled: can be retried
REVIEW_STATES = ("not_reviewed", "in_review", "approved", "changed_after_approval")

# Queue groups: what the reviewer should open first. Invoices with a value that must be fixed,
# then invoices with a missing field or a failed check, then files that failed to process,
# then clean invoices waiting for approval, then files still processing, then approved ones,
# then files whose document was deleted (nothing left to do).
GROUP_BLOCKING = 0
GROUP_CHECK = 1
GROUP_FAILED = 2
GROUP_READY = 3
GROUP_PROCESSING = 4
GROUP_APPROVED = 5
GROUP_REMOVED = 6
GROUP_NAMES = {
    GROUP_BLOCKING: "must_fix",
    GROUP_CHECK: "check",
    GROUP_FAILED: "failed",
    GROUP_READY: "ready",
    GROUP_PROCESSING: "processing",
    GROUP_APPROVED: "approved",
    GROUP_REMOVED: "removed",
}

# Values shown in the batch list next to each file (from the reviewed values).
# Values shown per file in a batch list; currency so that the total is shown with its currency.
LIST_FIELDS = ("vendor_name", "invoice_number", "invoice_date", "total_amount", "currency")


@dataclass
class ItemView:
    """Everything the batch screen shows for one item, and where it sits in the queue."""

    data: dict[str, Any]
    group: int
    position: int

    @property
    def sort_key(self) -> tuple[int, int]:
        return (self.group, self.position)


def item_view(
    item: Any,
    extraction: Any | None,
    events: list[Any],
    dup: dict[str, Any] | None = None,
) -> ItemView:
    """State, issues and values of one batch item.

    ``item`` is a BatchItem, ``extraction`` its current Extraction (or None), ``events`` the
    extraction's review events oldest first, ``dup`` its duplicate summary (duplicates.summary)
    when duplicates were looked for. An invoice with an unresolved likely duplicate is never
    "ready": it goes to the "check" group until a reviewer decides.
    """
    out: dict[str, Any] = {
        "object": "batch_item",
        "id": item.id,
        "position": item.position,
        "filename": item.filename,
        "document_id": item.document_id,
        "extraction_id": item.extraction_id,
        "retries": item.retries or 0,
        "error": None,
        "issues": [],
        "issue_counts": {"blocking": 0, "warning": 0},
        "values": {},
        "can_retry": False,
        "duplicates": dup,
    }
    if item.document_id is None:
        if item.upload_error_code:
            out.update(
                state=REJECTED,
                error={"code": item.upload_error_code, "message": item.upload_error_message or ""},
            )
            return _finish(out, GROUP_FAILED, item.position)
        out.update(state=REMOVED)
        return _finish(out, GROUP_REMOVED, item.position)
    if extraction is None:
        out.update(state=FAILED, error={"code": "no_extraction", "message": "No extraction for this file"})
        out["can_retry"] = True
        return _finish(out, GROUP_FAILED, item.position)
    if extraction.status in ("queued", "running"):
        out.update(state=PROCESSING, stage=extraction.stage)
        return _finish(out, GROUP_PROCESSING, item.position)
    if extraction.status != "succeeded" or not extraction.result:
        out.update(
            state=FAILED,
            error={
                "code": extraction.error_code or extraction.status,
                "message": extraction.error_message or f"Extraction {extraction.status}",
            },
            can_retry=True,
        )
        return _finish(out, GROUP_FAILED, item.position)

    template = extraction.template
    fields = review.review_fields(template) or []
    data = review.current_data(extraction.result, extraction.corrected_data)
    evaluated = review.evaluate(
        extraction.result,
        (extraction.spec or {}).get("rules", []),
        data,
        fields,
        quiet=review.QUIET_WHEN_EMPTY.get(template or "", set()),
    )
    status, _approval = review.review_status(events, review.all_fields(template))
    issues = evaluated["issues"]
    blocking = sum(1 for i in issues if i["severity"] == "blocking")
    warnings = len(issues) - blocking
    out.update(
        state=status,
        issues=[{k: i.get(k) for k in ("severity", "field", "rule", "message")} for i in issues],
        issue_counts={"blocking": blocking, "warning": warnings},
        values={f: data.get(f) for f in LIST_FIELDS if f in fields},
    )
    if status == "approved":
        group = GROUP_APPROVED
    elif blocking:
        group = GROUP_BLOCKING
    elif warnings or (dup and dup.get("unresolved")):
        group = GROUP_CHECK
    else:
        group = GROUP_READY
    return _finish(out, group, item.position)


def _finish(out: dict[str, Any], group: int, position: int) -> ItemView:
    out["queue"] = GROUP_NAMES[group]
    return ItemView(data=out, group=group, position=position)


def ordered(views: list[ItemView]) -> list[ItemView]:
    """Review-queue order: problems first, approved last; upload order within a group."""
    return sorted(views, key=lambda v: v.sort_key)


def counts(views: list[ItemView]) -> dict[str, int]:
    """What the batch header shows, and what an export would include or leave out."""
    states = [v.data["state"] for v in views]
    return {
        "files": len(views),
        "processing": states.count(PROCESSING),
        "failed": sum(1 for s in states if s in (FAILED, REJECTED)),
        "removed": states.count(REMOVED),
        "approved": states.count("approved"),
        "not_approved": sum(1 for s in states if s in REVIEW_STATES and s != "approved"),
        "with_issues": sum(1 for v in views if v.group in (GROUP_BLOCKING, GROUP_CHECK)),
        "duplicates": sum(1 for v in views if (v.data.get("duplicates") or {}).get("unresolved")),
    }


def next_to_review(views: list[ItemView], after: str | None = None) -> str | None:
    """The first item in queue order that still needs a reviewer (not approved, processed).

    With ``after`` (an item id), the first such item other than that one.
    """
    for v in ordered(views):
        if v.group in (GROUP_BLOCKING, GROUP_CHECK, GROUP_READY) and v.data["id"] != after:
            return v.data["id"]
    return None


# Why a file is left out of the batch export, by item state.
EXCLUDED_BECAUSE = {
    "not_reviewed": "not approved yet",
    "in_review": "not approved yet",
    "changed_after_approval": "changed after approval: approve it again",
    PROCESSING: "still processing",
    FAILED: "failed to process",
    REJECTED: "refused at upload",
    REMOVED: "document deleted",
}


@dataclass
class ExportPlan:
    """What a batch export holds: approved rows in upload order, and every file left out."""

    header: list[str]
    rows: list[list[str]]
    included: list[dict[str, Any]]
    excluded: list[dict[str, Any]]


def export_plan(entries: list[tuple[Any, Any | None, list[Any]]], template: str) -> ExportPlan:
    """Rows of the approved CSV for a batch, one per approved invoice.

    ``entries`` are (BatchItem, current Extraction or None, its review events oldest first),
    in upload order. A row holds the values of the item's latest approval (the snapshot taken
    when it was approved), never values edited since. An item has one current extraction (a
    retry replaces it), and a file added twice is one item, so no invoice is in two rows. The
    columns are the published ones (review.APPROVED_CSV_FIELDS), whatever else is reviewed.
    """
    status_fields = review.all_fields(template)
    fields = review.approved_csv_fields(template)
    rows: list[list[str]] = []
    included: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item, extraction, events in entries:
        view = item_view(item, extraction, events)
        state = view.data["state"]
        status, approval = (
            review.review_status(events, status_fields) if state in REVIEW_STATES else (state, None)
        )
        if status != "approved" or approval is None or extraction is None or extraction.id in seen:
            excluded.append(
                {
                    "item_id": item.id,
                    "filename": item.filename,
                    "state": state,
                    "reason": EXCLUDED_BECAUSE.get(state, state),
                }
            )
            continue
        seen.add(extraction.id)
        result = extraction.result or {}
        values = (approval.new_value or {}).get("values") or {}
        original = {f: (result.get("data") or {}).get(f) for f in fields}
        approved_at = approval.created_at
        if approved_at.tzinfo is None:
            approved_at = approved_at.replace(tzinfo=UTC)
        rows.append(
            review.approved_csv_row(
                result.get("schema") or {},
                fields,
                values,
                original,
                approval.reviewer,
                approved_at.isoformat(),
                item.filename,
                extraction.id,
            )
        )
        included.append({"item_id": item.id, "filename": item.filename, "extraction_id": extraction.id})
    return ExportPlan(review.approved_csv_header(fields), rows, included, excluded)
