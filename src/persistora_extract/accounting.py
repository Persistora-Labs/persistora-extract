"""Accounting CSV export profiles: approved invoices mapped to the columns an import expects.

The default batch export (docs/exports/APPROVED_INVOICES_CSV.md) is our own format and does not
change. A *profile* maps the same approved values, plus the fields a reviewer types in (account
code, tax code, description), to other column names, a date format and amount decimals, and
says which values must be present. One row per invoice; line items are never invented.

Built in is one profile, ``accounting``: a **generic** accounting CSV. It is not the import format
of QuickBooks Online, Xero or any other product, and no compatibility is claimed. A firm's own
import template is mapped with a profile file (``PERSISTORA_EXPORT_PROFILES_FILE``, JSON, see
docs/exports/ACCOUNTING_CSV.md) and is compatible only once a real import has been checked.

Nothing is changed silently: an amount that does not fit the profile's decimals is not rounded,
the invoice is left out with the reason; text that a spreadsheet would run as a formula gets a
leading ``'`` and every such cell is listed in the export preview.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import UTC, date
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path
from typing import Any

from . import review
from .export import _csv_safe

DEFAULT_PROFILE = "accounting"
APPROVED_PROFILE = "approved"  # the default batch export, selectable by name

# Where a column's value comes from.
INVOICE_SOURCES = (
    "vendor_name",
    "invoice_number",
    "invoice_date",
    "due_date",
    "currency",
    "subtotal",
    "tax",
    "total_amount",
    "account_code",
    "tax_code",
    "description",
)
META_SOURCES = ("document", "extraction_id", "approved_by", "approved_at", "batch_name", "client_name")
SOURCES = (*INVOICE_SOURCES, *META_SOURCES)
AMOUNT_SOURCES = {"subtotal", "tax", "total_amount"}
DATE_SOURCES = {"invoice_date", "due_date"}

LABELS = {
    "vendor_name": "Supplier",
    "invoice_number": "Invoice number",
    "invoice_date": "Invoice date",
    "due_date": "Due date",
    "currency": "Currency",
    "subtotal": "Subtotal",
    "tax": "Tax",
    "total_amount": "Total",
    "account_code": "Account code",
    "tax_code": "Tax code",
    "description": "Description",
    "document": "Document",
    "extraction_id": "Extraction ID",
    "approved_by": "Approved by",
    "approved_at": "Approved at",
    "batch_name": "Batch",
    "client_name": "Client",
}

DATE_FORMATS = {
    "YYYY-MM-DD": "%Y-%m-%d",
    "DD/MM/YYYY": "%d/%m/%Y",
    "MM/DD/YYYY": "%m/%d/%Y",
    "DD.MM.YYYY": "%d.%m.%Y",
    "YYYYMMDD": "%Y%m%d",
}

# ISO 4217 currencies whose minor unit is not two decimals; every other code has two.
CURRENCY_DECIMALS = {
    **dict.fromkeys(
        [
            "BIF",
            "CLP",
            "DJF",
            "GNF",
            "ISK",
            "JPY",
            "KMF",
            "KRW",
            "PYG",
            "RWF",
            "UGX",
            "UYI",
            "VND",
            "VUV",
            "XAF",
            "XOF",
            "XPF",
        ],
        0,
    ),
    **dict.fromkeys(["BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"], 3),
    **dict.fromkeys(["CLF", "UYW"], 4),
}
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


class ProfileError(ValueError):
    """A profile definition is invalid."""


@dataclass(frozen=True)
class Column:
    header: str
    source: str | None = None
    value: str | None = None  # a constant written on every row

    def to_dict(self) -> dict[str, Any]:
        return (
            {"header": self.header, "source": self.source}
            if self.source
            else {
                "header": self.header,
                "value": self.value,
            }
        )


@dataclass(frozen=True)
class Profile:
    name: str
    label: str
    description: str
    columns: tuple[Column, ...]
    required: tuple[str, ...]
    date_format: str = "YYYY-MM-DD"
    amount_decimals: str | int = "currency"  # "currency" (ISO 4217 minor unit) or a fixed number
    bom: bool = False
    compatibility_note: str = ""
    builtin: bool = False
    # Set only from a profile file, after an exported file was imported into the target system
    # (a test company) and reconciled: {"date": "YYYY-MM-DD", "system": "...", "note": "..."}.
    verification: tuple[tuple[str, str], ...] = ()

    @property
    def header(self) -> list[str]:
        return [c.header for c in self.columns]

    @property
    def invoice_sources(self) -> list[str]:
        used = [c.source for c in self.columns if c.source in INVOICE_SOURCES]
        return list(dict.fromkeys([*self.required, *used]))  # type: ignore[list-item]

    def to_dict(self) -> dict[str, Any]:
        return {
            "object": "export_profile",
            "name": self.name,
            "label": self.label,
            "description": self.description,
            "columns": [c.to_dict() for c in self.columns],
            "required": list(self.required),
            "date_format": self.date_format,
            "amount_decimals": self.amount_decimals,
            "bom": self.bom,
            "compatibility_note": self.compatibility_note,
            "builtin": self.builtin,
            "verified_import": bool(self.verification),
            "verification": dict(self.verification) or None,
        }


GENERIC = Profile(
    name=DEFAULT_PROFILE,
    label="Generic accounting CSV",
    description=(
        "One row per approved invoice with the values a bill needs: supplier, invoice number, dates, "
        "currency, amounts, and the account code, tax code and description a reviewer entered. "
        "Dates as YYYY-MM-DD, amounts with the currency's decimals and no thousands separator."
    ),
    columns=tuple(
        Column(h, s)
        for h, s in (
            ("supplier_name", "vendor_name"),
            ("invoice_number", "invoice_number"),
            ("invoice_date", "invoice_date"),
            ("due_date", "due_date"),
            ("currency", "currency"),
            ("subtotal", "subtotal"),
            ("tax_amount", "tax"),
            ("total_amount", "total_amount"),
            ("account_code", "account_code"),
            ("tax_code", "tax_code"),
            ("description", "description"),
            ("source_document", "document"),
            ("extraction_id", "extraction_id"),
        )
    ),
    required=("vendor_name", "invoice_number", "invoice_date", "currency", "total_amount", "account_code"),
    compatibility_note=(
        "Generic format: not the import format of QuickBooks Online, Xero or any other product, and "
        "not verified with any import. Map your accounting system's template with a profile file."
    ),
    builtin=True,
)


def parse_profile(raw: Any) -> Profile:
    """Build a profile from its JSON definition; ProfileError says what is wrong."""
    if not isinstance(raw, dict):
        raise ProfileError("a profile must be a JSON object")
    name = raw.get("name")
    if not isinstance(name, str) or not _NAME.match(name):
        raise ProfileError("'name' must be 1-40 characters: lowercase letters, digits, '_' or '-'")
    if name in (DEFAULT_PROFILE, APPROVED_PROFILE):
        raise ProfileError(f"'{name}' is built in; give the profile another name")
    where = f"profile '{name}'"
    unknown = set(raw) - {
        "name",
        "label",
        "description",
        "columns",
        "required",
        "date_format",
        "amount_decimals",
        "bom",
        "compatibility_note",
        "verified_import",
    }
    if unknown:
        raise ProfileError(f"{where}: unknown keys {sorted(unknown)}")
    columns_raw = raw.get("columns")
    if not isinstance(columns_raw, list) or not columns_raw:
        raise ProfileError(f"{where}: 'columns' must be a non-empty list")
    columns: list[Column] = []
    for i, c in enumerate(columns_raw):
        if not isinstance(c, dict) or not isinstance(c.get("header"), str) or not c["header"].strip():
            raise ProfileError(f"{where}: column {i + 1} needs a 'header'")
        if set(c) - {"header", "source", "value"}:
            raise ProfileError(f"{where}: column {i + 1} has unknown keys")
        if ("source" in c) == ("value" in c):
            raise ProfileError(f"{where}: column '{c['header']}' needs exactly one of 'source' or 'value'")
        if "source" in c and c["source"] not in SOURCES:
            raise ProfileError(
                f"{where}: column '{c['header']}' has unknown source {c['source']!r}; one of {list(SOURCES)}"
            )
        if "value" in c and not isinstance(c["value"], str):
            raise ProfileError(f"{where}: column '{c['header']}' value must be text")
        columns.append(Column(c["header"], c.get("source"), c.get("value")))
    headers = [c.header for c in columns]
    if len(set(headers)) != len(headers):
        raise ProfileError(f"{where}: column headers must be unique")
    required = raw.get("required", [])
    if not isinstance(required, list) or any(r not in INVOICE_SOURCES for r in required):
        raise ProfileError(f"{where}: 'required' must list invoice values from {list(INVOICE_SOURCES)}")
    date_format = raw.get("date_format", "YYYY-MM-DD")
    if date_format not in DATE_FORMATS:
        raise ProfileError(f"{where}: 'date_format' must be one of {list(DATE_FORMATS)}")
    decimals = raw.get("amount_decimals", "currency")
    if decimals != "currency" and (
        isinstance(decimals, bool) or not isinstance(decimals, int) or not 0 <= decimals <= 4
    ):
        raise ProfileError(f"{where}: 'amount_decimals' must be \"currency\" or a number from 0 to 4")
    bom = raw.get("bom", False)
    if not isinstance(bom, bool):
        raise ProfileError(f"{where}: 'bom' must be true or false")
    verification = _parse_verification(raw.get("verified_import"), where)
    texts = {k: raw.get(k, "") for k in ("label", "description", "compatibility_note")}
    if any(not isinstance(v, str) for v in texts.values()):
        raise ProfileError(f"{where}: 'label', 'description' and 'compatibility_note' must be text")
    return Profile(
        name=name,
        label=texts["label"].strip() or name,
        description=texts["description"],
        columns=tuple(columns),
        required=tuple(dict.fromkeys(required)),
        date_format=date_format,
        amount_decimals=decimals,
        bom=bom,
        compatibility_note=texts["compatibility_note"]
        or "Custom mapping. Compatible only once a real import into the target system has been checked.",
        verification=verification,
    )


def _parse_verification(raw: Any, where: str) -> tuple[tuple[str, str], ...]:
    """``verified_import`` of a profile file: absent or null (not verified), or the record of the
    checked import, with the date, the accounting system (product, plan, region) and what was
    checked. A bare ``true`` is refused: a verified import is a dated, described event."""
    if raw is None:
        return ()
    if not isinstance(raw, dict) or set(raw) - {"date", "system", "note"}:
        raise ProfileError(
            f"{where}: 'verified_import' must be an object with 'date', 'system' and 'note', or null"
        )
    values = {k: raw.get(k) for k in ("date", "system", "note")}
    if any(not isinstance(v, str) or not v.strip() for v in values.values()):
        raise ProfileError(f"{where}: 'verified_import' needs non-empty 'date', 'system' and 'note'")
    try:
        date.fromisoformat(values["date"])  # type: ignore[arg-type]
    except ValueError:
        raise ProfileError(f"{where}: 'verified_import.date' must be YYYY-MM-DD") from None
    return tuple((k, values[k].strip()) for k in ("date", "system", "note"))  # type: ignore[union-attr]


def load_profiles(path: Path | None) -> dict[str, Profile]:
    """The built-in profile, plus those defined in ``path`` (``{"profiles": [...]}``)."""
    profiles = {GENERIC.name: GENERIC}
    if path is None:
        return profiles
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProfileError(f"cannot read export profiles from {path}: {exc}") from exc
    items = raw.get("profiles") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        raise ProfileError(f"{path}: expected an object with a 'profiles' list")
    for item in items:
        p = parse_profile(item)
        if p.name in profiles:
            raise ProfileError(f"{path}: profile '{p.name}' is defined twice")
        profiles[p.name] = p
    return profiles


# --- values ----------------------------------------------------------------------------------


class Unexportable(ValueError):
    """A value cannot be written in the profile's format without changing it."""


def decimals_for(profile: Profile, currency: Any) -> int | None:
    """Decimals amounts must have, or None for "as many as the value has (at least two)"."""
    if isinstance(profile.amount_decimals, int):
        return profile.amount_decimals
    if isinstance(currency, str) and _CURRENCY.match(currency):
        return CURRENCY_DECIMALS.get(currency, 2)
    return None


def format_amount(value: Any, places: int | None) -> str:
    """The amount with exactly ``places`` decimals, never rounded: Unexportable if it has more."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise Unexportable("is not a number")
    try:
        d = Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
    except InvalidOperation as exc:  # pragma: no cover - repr of a finite float always parses
        raise Unexportable("is not a number") from exc
    if d == 0:
        d = abs(d)  # "-0.0" is 0
    exponent = d.normalize().as_tuple().exponent
    have = max(0, -exponent) if isinstance(exponent, int) else 0
    if places is None:
        places = max(2, have)
    if have > places:
        raise Unexportable(f"has {have} decimals; this export allows {places}")
    with localcontext() as ctx:
        ctx.prec = 400  # room for every digit of the largest float
        return f"{d.quantize(Decimal(1).scaleb(-places)):f}"


def format_date(value: Any, fmt: str) -> str:
    if not isinstance(value, str):
        raise Unexportable("is not a date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise Unexportable("is not a date") from exc
    return parsed.strftime(DATE_FORMATS[fmt])


def _empty(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def problems(profile: Profile, values: dict[str, Any], *, snapshot: bool = False) -> list[str]:
    """Why these values cannot be exported with the profile (empty when they can).

    With ``snapshot``, ``values`` is an approval; a field missing from it was approved before
    that field was reviewed (an approval from an earlier version), so it must be approved again.
    """
    out: list[str] = []
    for src in profile.invoice_sources:
        label = LABELS[src]
        if snapshot and src not in values:
            out.append(f"{label} was not part of the review when this invoice was approved: approve it again")
            continue
        v = values.get(src)
        if _empty(v):
            if src in profile.required:
                out.append(f"{label} is required by this export and is empty")
            continue
        try:
            if src in AMOUNT_SOURCES:
                format_amount(v, decimals_for(profile, values.get("currency")))
            elif src in DATE_SOURCES:
                format_date(v, profile.date_format)
            elif src == "currency" and not (isinstance(v, str) and _CURRENCY.match(v)):
                raise Unexportable("is not a three-letter ISO 4217 code")
        except Unexportable as exc:
            out.append(f"{label} {v!r} {exc}")
    return out


def duplicate_problems(dup: dict[str, Any] | None) -> list[str]:
    """Exclusion reasons from an invoice's duplicate summary (duplicates.summary)."""
    if not dup:
        return []
    out = []
    marked = dup.get("marked_duplicate_of")
    if marked:
        out.append(f"marked by a reviewer as a duplicate of {marked['filename']} in {marked['batch_name']}")
    if dup.get("unresolved"):
        n = dup["unresolved"]
        out.append(f"{n} likely duplicate{'s' if n != 1 else ''} not resolved: decide on the review screen")
    return out


def readiness(profile: Profile, values: dict[str, Any], dup: dict[str, Any] | None) -> dict[str, Any]:
    """For the review screen: can the current values go into this export once approved?"""
    found = problems(profile, values) + duplicate_problems(dup)
    return {
        "profile": profile.name,
        "label": profile.label,
        "required": list(profile.required),
        "ready": not found,
        "problems": found,
    }


# --- the export ------------------------------------------------------------------------------


@dataclass
class AccountingPlan:
    profile: Profile
    rows: list[list[str]] = field(default_factory=list)
    included: list[dict[str, Any]] = field(default_factory=list)
    excluded: list[dict[str, Any]] = field(default_factory=list)
    modified_cells: list[dict[str, Any]] = field(default_factory=list)
    total: int = 0
    approved: int = 0

    def summary(self) -> dict[str, Any]:
        return {
            "profile": self.profile.to_dict(),
            "columns": self.profile.header,
            "counts": {
                "total": self.total,
                "approved": self.approved,
                "exportable": len(self.rows),
                "excluded": len(self.excluded),
            },
            "rows": len(self.rows),
            "included": self.included,
            "excluded": self.excluded,
            "modified_cells": self.modified_cells,
        }

    def csv(self) -> bytes:
        body = review.csv_document(self.profile.header, self.rows)
        return (b"\xef\xbb\xbf" + body) if self.profile.bom else body


def _cell(text: str) -> tuple[str, bool]:
    safe = _csv_safe(text)
    return safe, safe != text


def build_row(profile: Profile, values: dict[str, Any], meta: dict[str, Any]) -> tuple[list[str], list[str]]:
    """One CSV row, and the headers of cells that were prefixed against formula injection.
    Raises Unexportable if a value does not fit (callers check ``problems`` first)."""
    row: list[str] = []
    prefixed: list[str] = []
    places = decimals_for(profile, values.get("currency"))
    for col in profile.columns:
        if col.source is None:
            text, changed = _cell(col.value or "")
        elif col.source in AMOUNT_SOURCES:
            v = values.get(col.source)
            text, changed = ("" if _empty(v) else format_amount(v, places)), False
        elif col.source in DATE_SOURCES:
            v = values.get(col.source)
            text, changed = ("" if _empty(v) else format_date(v, profile.date_format)), False
        else:
            v = values.get(col.source) if col.source in INVOICE_SOURCES else meta.get(col.source)
            text, changed = _cell("" if v is None else str(v))
        row.append(text)
        if changed:
            prefixed.append(col.header)
    return row, prefixed


def plan(
    entries: list[tuple[Any, Any | None, list[Any]]],
    template: str,
    profile: Profile,
    dup_summaries: dict[str, dict[str, Any]],
    meta: dict[str, Any],
) -> AccountingPlan:
    """Rows of the accounting CSV for a batch: approved invoices whose approved values meet the
    profile and that have no unresolved likely duplicate, in upload order; every other file is
    listed with all its reasons.

    ``entries`` are (BatchItem, current Extraction or None, review events oldest first), in
    upload order. ``meta`` holds ``batch_name`` and ``client_name``.
    """
    from . import batches  # imported here: batches imports review, which this module also uses

    fields = review.all_fields(template)
    out = AccountingPlan(profile=profile)
    for item, extraction, events in entries:
        out.total += 1
        view = batches.item_view(item, extraction, events)
        state = view.data["state"]
        status, approval = (
            review.review_status(events, fields) if state in batches.REVIEW_STATES else (state, None)
        )
        reasons: list[str] = []
        if status != "approved" or approval is None or extraction is None:
            reasons.append(batches.EXCLUDED_BECAUSE.get(state, state))
            # A duplicate decision or warning stays a reason after approval: say it now.
            if extraction is not None:
                reasons += duplicate_problems(dup_summaries.get(extraction.id))
        else:
            out.approved += 1
            values = (approval.new_value or {}).get("values") or {}
            reasons += problems(profile, values, snapshot=True)
            reasons += duplicate_problems(dup_summaries.get(extraction.id))
        if reasons:
            out.excluded.append(
                {
                    "item_id": item.id,
                    "filename": item.filename,
                    "state": state,
                    "reason": "; ".join(reasons),
                    "reasons": reasons,
                }
            )
            continue
        approved_at = approval.created_at
        if approved_at.tzinfo is None:
            approved_at = approved_at.replace(tzinfo=UTC)
        row_meta = {
            **meta,
            "document": item.filename,
            "extraction_id": extraction.id,
            "approved_by": approval.reviewer,
            "approved_at": approved_at.isoformat(),
        }
        row, prefixed = build_row(profile, values, row_meta)
        out.rows.append(row)
        out.included.append({"item_id": item.id, "filename": item.filename, "extraction_id": extraction.id})
        for header in prefixed:
            out.modified_cells.append(
                {
                    "item_id": item.id,
                    "filename": item.filename,
                    "column": header,
                    "note": "starts with = + - @ or a control character, or has a part after a ; a tab "
                    "or a line break that does: written with a leading ' there so a spreadsheet shows "
                    "it instead of running it as a formula",
                }
            )
    return out
