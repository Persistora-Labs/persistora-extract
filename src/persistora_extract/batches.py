"""Batches: many invoices uploaded, reviewed and exported together.

A batch holds items; each item is one uploaded file and its current extraction. This module
holds the pure logic (an item's state, the review queue order, the counts a bookkeeper sees);
the API routes do the storage. Review itself (corrections, approval) is the single-invoice
review in :mod:`persistora_extract.review`, so a batch adds no second way to change a value.
"""

from __future__ import annotations

from dataclasses import dataclass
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
# then clean invoices waiting for approval, then files still processing, then approved ones.
GROUP_BLOCKING = 0
GROUP_CHECK = 1
GROUP_FAILED = 2
GROUP_READY = 3
GROUP_PROCESSING = 4
GROUP_APPROVED = 5
GROUP_NAMES = {
    GROUP_BLOCKING: "must_fix",
    GROUP_CHECK: "check",
    GROUP_FAILED: "failed",
    GROUP_READY: "ready",
    GROUP_PROCESSING: "processing",
    GROUP_APPROVED: "approved",
}

# Values shown in the batch list next to each file (from the reviewed values).
LIST_FIELDS = ("vendor_name", "invoice_number", "invoice_date", "total_amount")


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
) -> ItemView:
    """State, issues and values of one batch item.

    ``item`` is a BatchItem, ``extraction`` its current Extraction (or None), ``events`` the
    extraction's review events oldest first.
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
    }
    if item.document_id is None:
        if item.upload_error_code:
            out.update(
                state=REJECTED,
                error={"code": item.upload_error_code, "message": item.upload_error_message or ""},
            )
        else:
            out.update(state=REMOVED)
        return _finish(out, GROUP_FAILED, item.position)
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

    fields = review.review_fields(extraction.template) or []
    data = review.current_data(extraction.result, extraction.corrected_data)
    evaluated = review.evaluate(extraction.result, (extraction.spec or {}).get("rules", []), data, fields)
    status, _approval = review.review_status(events, fields)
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
    elif warnings:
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
        "failed": sum(1 for s in states if s in (FAILED, REJECTED, REMOVED)),
        "approved": states.count("approved"),
        "not_approved": sum(1 for s in states if s in REVIEW_STATES and s != "approved"),
        "with_issues": sum(1 for v in views if v.group in (GROUP_BLOCKING, GROUP_CHECK)),
    }


def next_to_review(views: list[ItemView], after: str | None = None) -> str | None:
    """The first item in queue order that still needs a reviewer (not approved, processed).

    With ``after`` (an item id), the first such item other than that one.
    """
    for v in ordered(views):
        if v.group in (GROUP_BLOCKING, GROUP_CHECK, GROUP_READY) and v.data["id"] != after:
            return v.data["id"]
    return None
