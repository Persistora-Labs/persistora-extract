"""Possible duplicate invoices across a client's batches.

The same file added twice to a batch is already one item (same content hash). This module finds
the harder case: the same invoice arriving twice as different files (a scan and the emailed PDF,
or last month's invoice uploaded again this month).

Two invoices are compared on their reviewed values (corrections included):

- **likely duplicate**: the same supplier and the same invoice number after normalisation
  (case, spaces, punctuation, legal-form words such as "Ltd", leading zeros). It must be
  resolved by a reviewer before the invoice can go into an accounting export. Numbers that are
  only equal once their separators are removed ("2025-11-5" and "2025-1-15") count as the
  same number only when the total or the date is also the same.
- **possible duplicate**: the same invoice number with a different or missing supplier name, and
  the same total or date; or the same supplier, date and total with a different number. Shown
  as a warning only.

Invoice date, currency and total are shown next to each match as supporting signals. Matching
is a heuristic: it misses duplicates whose supplier name or number was read differently and not
corrected, and it can match two genuine invoices. Nothing is ever deleted; a reviewer decides.

Only invoices in the same scope are compared: the batches of one client inside one tenant, or a
single batch that has no client. The caller selects the scope; this module never sees another
tenant's invoices.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

LIKELY = "likely"
POSSIBLE = "possible"

NOT_DUPLICATE = "not_duplicate"
DUPLICATE = "duplicate"
DECISIONS = (NOT_DUPLICATE, DUPLICATE)

# Legal-form words dropped from the end of a supplier name before comparing.
_LEGAL_FORMS = {
    "ab",
    "ag",
    "as",
    "bv",
    "co",
    "company",
    "corp",
    "corporation",
    "gmbh",
    "inc",
    "incorporated",
    "kg",
    "limited",
    "llc",
    "llp",
    "lp",
    "ltd",
    "nv",
    "oy",
    "plc",
    "pty",
    "sa",
    "sarl",
    "sas",
    "spa",
    "srl",
}
_TOTAL_TOLERANCE = 0.005


def normalize_vendor(name: Any) -> str:
    """Supplier name folded for comparison: "Larkspur Paper & Print Co." -> "larkspur paper and print"."""
    if not isinstance(name, str):
        return ""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    text = text.replace("&", " and ")
    words = re.findall(r"[0-9a-z]+", text)
    while words and words[-1] in _LEGAL_FORMS:
        words.pop()
    return " ".join(words)


def normalize_number(number: Any) -> str:
    """Invoice number folded for comparison: "INV-00042" -> "INV42", "2026/0007" -> "20267".

    Case and everything but letters and digits are ignored, and so are leading zeros of each
    run of digits in each segment."""
    if number is None:
        return ""
    text = unicodedata.normalize("NFKC", str(number)).upper()
    segments = [seg for seg in re.split(r"[\W_]+", text) if seg]
    return "".join(re.sub(r"(?<![0-9])0+(?=[0-9])", "", seg) for seg in segments)


def number_parts(number: Any) -> tuple[str, ...]:
    """Invoice number split into its runs of letters and of digits, leading zeros dropped:
    "INV-00042", "inv 42" and "INV00042" -> ("INV", "42"); "2025-11-5" -> ("2025", "11", "5")."""
    if number is None:
        return ()
    text = unicodedata.normalize("NFKC", str(number)).upper()
    return tuple(re.sub(r"^0+(?=[0-9])", "", run) for run in re.findall(r"[0-9]+|[^\W\d_]+", text))


@dataclass
class Invoice:
    """One invoice in the comparison scope, with its reviewed values."""

    extraction_id: str
    item_id: str
    batch_id: str
    batch_name: str
    filename: str
    values: dict[str, Any]
    vendor_key: str = field(init=False)
    number_key: str = field(init=False)
    number_parts: tuple[str, ...] = field(init=False)

    def __post_init__(self) -> None:
        self.vendor_key = normalize_vendor(self.values.get("vendor_name"))
        self.number_key = normalize_number(self.values.get("invoice_number"))
        self.number_parts = number_parts(self.values.get("invoice_number"))

    def ref(self) -> dict[str, Any]:
        return {
            "extraction_id": self.extraction_id,
            "item_id": self.item_id,
            "batch_id": self.batch_id,
            "batch_name": self.batch_name,
            "filename": self.filename,
        }


def _same_total(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return False
    if not isinstance(a, int | float) or not isinstance(b, int | float):
        return False
    return abs(float(a) - float(b)) < _TOTAL_TOLERANCE


def _same_date(a: Invoice, b: Invoice) -> bool:
    return a.values.get("invoice_date") is not None and a.values.get("invoice_date") == b.values.get(
        "invoice_date"
    )


def _same_number(a: Invoice, b: Invoice) -> bool:
    """The same invoice number. Equal only once separators are removed ("2025-11-5" and
    "2025-1-15" are both 2025115) is not enough on its own: the total or the date must match."""
    if not a.number_key or a.number_key != b.number_key:
        return False
    if a.number_parts == b.number_parts:
        return True
    return _same_total(a.values.get("total_amount"), b.values.get("total_amount")) or _same_date(a, b)


def signals(a: Invoice, b: Invoice) -> list[dict[str, Any]]:
    """What the two invoices share, field by field, for the reviewer to judge."""
    out = []
    for name, same in (
        ("vendor_name", bool(a.vendor_key) and a.vendor_key == b.vendor_key),
        ("invoice_number", _same_number(a, b)),
        ("invoice_date", _same_date(a, b)),
        (
            "currency",
            a.values.get("currency") is not None and a.values.get("currency") == b.values.get("currency"),
        ),
        ("total_amount", _same_total(a.values.get("total_amount"), b.values.get("total_amount"))),
    ):
        out.append({"field": name, "same": same, "this": a.values.get(name), "other": b.values.get(name)})
    return out


def classify(a: Invoice, b: Invoice) -> str | None:
    """LIKELY, POSSIBLE or None for a pair of invoices."""
    same_vendor = bool(a.vendor_key) and a.vendor_key == b.vendor_key
    same_number = _same_number(a, b)
    same_total = _same_total(a.values.get("total_amount"), b.values.get("total_amount"))
    same_date = _same_date(a, b)
    if same_vendor and same_number:
        return LIKELY
    if same_number and (same_total or same_date):
        return POSSIBLE
    if same_vendor and same_total and same_date:
        return POSSIBLE
    return None


@dataclass
class Decision:
    """A reviewer's decision about a pair: ``decided_on`` is the invoice it was recorded on;
    with DUPLICATE, that invoice is the duplicate (left out of accounting exports)."""

    decided_on: str
    other: str
    decision: str
    reason: str
    reviewer: str | None
    created_at: str
    event_id: int


def latest_decisions(events: list[Any]) -> dict[frozenset[str], Decision]:
    """The latest decision per pair of extractions, from review events of kind
    ``duplicate_decision`` (any order; the highest event id wins)."""
    out: dict[frozenset[str], Decision] = {}
    for ev in sorted(events, key=lambda e: e.id):
        if ev.kind != "duplicate_decision":
            continue
        payload = ev.new_value or {}
        other = payload.get("other_extraction_id")
        if not other or payload.get("decision") not in DECISIONS:
            continue
        created = ev.created_at.isoformat() if hasattr(ev.created_at, "isoformat") else str(ev.created_at)
        out[frozenset((ev.extraction_id, other))] = Decision(
            decided_on=ev.extraction_id,
            other=other,
            decision=payload["decision"],
            reason=payload.get("reason") or "",
            reviewer=ev.reviewer,
            created_at=created,
            event_id=ev.id,
        )
    return out


def find(
    invoices: list[Invoice], decisions: dict[frozenset[str], Decision]
) -> dict[str, list[dict[str, Any]]]:
    """For every invoice, its matches in the scope, likely ones first.

    Each match: ``level`` (likely or possible), the other invoice, the signals, the reviewer's
    decision if any, and ``resolved``. A likely match without a decision is unresolved.
    """
    by_number: dict[str, list[Invoice]] = {}
    by_vendor: dict[str, list[Invoice]] = {}
    for inv in invoices:
        if inv.number_key:
            by_number.setdefault(inv.number_key, []).append(inv)
        if inv.vendor_key:
            by_vendor.setdefault(inv.vendor_key, []).append(inv)

    out: dict[str, list[dict[str, Any]]] = {inv.extraction_id: [] for inv in invoices}
    seen: set[frozenset[str]] = set()
    for group in [*by_number.values(), *by_vendor.values()]:
        if len(group) < 2:
            continue
        for i, a in enumerate(group):
            for b in group[i + 1 :]:
                pair = frozenset((a.extraction_id, b.extraction_id))
                if a.extraction_id == b.extraction_id or pair in seen:
                    continue
                seen.add(pair)
                level = classify(a, b)
                if level is None:
                    continue
                decision = decisions.get(pair)
                for this, other in ((a, b), (b, a)):
                    out[this.extraction_id].append(_match(level, this, other, decision))
    for matches in out.values():
        matches.sort(key=lambda m: (m["level"] != LIKELY, m["other"]["batch_name"], m["other"]["filename"]))
    return out


def _match(level: str, this: Invoice, other: Invoice, decision: Decision | None) -> dict[str, Any]:
    d = None
    if decision is not None:
        d = {
            "decision": decision.decision,
            "reason": decision.reason,
            "reviewer": decision.reviewer,
            "created_at": decision.created_at,
            # With "duplicate", the invoice the decision was recorded on is the duplicate.
            "duplicate_extraction_id": decision.decided_on if decision.decision == DUPLICATE else None,
        }
    return {
        "level": level,
        "other": other.ref(),
        "signals": signals(this, other),
        "decision": d,
        "resolved": decision is not None,
    }


def summary(extraction_id: str, matches: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts for one invoice: likely and possible matches, unresolved likely ones, and whether a
    reviewer marked this invoice as a duplicate of another."""
    marked = next(
        (
            m["other"]
            for m in matches
            if m["decision"] and m["decision"]["duplicate_extraction_id"] == extraction_id
        ),
        None,
    )
    return {
        "likely": sum(1 for m in matches if m["level"] == LIKELY),
        "possible": sum(1 for m in matches if m["level"] == POSSIBLE),
        "unresolved": sum(1 for m in matches if m["level"] == LIKELY and not m["resolved"]),
        "marked_duplicate_of": marked,
    }
