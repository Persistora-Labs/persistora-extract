"""Human review of an extraction: corrections with history, re-validation and approval.

The extractor's result is never changed. The reviewed values live next to it (the
extraction's ``corrected_data``), and every change and approval is appended to the
``review_events`` table. This module holds the pure logic; the API routes do the storage.
"""

from __future__ import annotations

import copy
import math
import re
from datetime import date
from decimal import Decimal
from typing import Any

from .export import _csv_safe, csv_text, decimal_text
from .validation import run_rules, validate_instance

# Fields read from the document that a reviewer checks and approves, per template, in the order a
# bookkeeper reads them. Only these and the entered fields below are editable on the review screen.
REVIEW_FIELDS: dict[str, list[str]] = {
    "invoice": [
        "vendor_name",
        "invoice_number",
        "invoice_date",
        "due_date",
        "currency",
        "subtotal",
        "tax",
        "total_amount",
    ],
}

# Reviewed fields that many invoices do not print. Empty, they raise no issue and do not hold up
# approval; an export profile that needs them says so (see accounting.py).
QUIET_WHEN_EMPTY: dict[str, set[str]] = {"invoice": {"due_date", "currency"}}

# Values a reviewer types in that the document does not carry: accounting codes and a
# description. Never filled in by the extractor or guessed; stored in ``entered_data``.
ENTERED_FIELDS: dict[str, list[str]] = {"invoice": ["account_code", "tax_code", "description"]}
ENTERED_MAX = {"account_code": 100, "tax_code": 100, "description": 500}

# Columns of the approved CSV (docs/exports/APPROVED_INVOICES_CSV.md): published, so unchanged
# when more fields became reviewable.
APPROVED_CSV_FIELDS: dict[str, list[str]] = {
    "invoice": ["vendor_name", "invoice_number", "invoice_date", "subtotal", "tax", "total_amount"],
}
APPROVED_CSV_META = ["corrected_fields", "approved_by", "approved_at", "document", "extraction_id"]

MAX_TEXT = 500
MAX_DECIMALS = 4  # an amount a reviewer enters keeps every decimal; more than this is refused
_PLAIN_NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")


class ReviewValueError(ValueError):
    """A submitted value does not fit the field's type."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


def review_fields(template: str | None) -> list[str] | None:
    """Fields read from the document that are reviewed, or None if the template has no review."""
    return REVIEW_FIELDS.get(template or "")


def entered_fields(template: str | None) -> list[str]:
    """Fields only a reviewer fills in (account code, tax code, description)."""
    return list(ENTERED_FIELDS.get(template or "", []))


def all_fields(template: str | None) -> list[str]:
    """Every reviewed field: a correction to any of them withdraws an approval, and an approval
    records all of them."""
    return [*(review_fields(template) or []), *entered_fields(template)]


def approved_csv_fields(template: str | None) -> list[str]:
    return list(APPROVED_CSV_FIELDS.get(template or "", review_fields(template) or []))


def normalize_entered(field: str, value: Any) -> str | None:
    """Check one value a reviewer typed into an entered field. Empty means "none" (None)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        raise ReviewValueError(field, f"'{field}' must be text")
    text = value.strip()
    limit = ENTERED_MAX.get(field, MAX_TEXT)
    if len(text) > limit:
        raise ReviewValueError(field, f"'{field}' is longer than {limit} characters")
    return text


def _field_schema(schema: dict, field: str) -> dict:
    return (schema.get("properties") or {}).get(field) or {}


def _type_of(sub: dict) -> str:
    t = sub.get("type", "string")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), "string")
    return t


def field_kind(schema: dict, field: str) -> str:
    """'number', 'date' or 'text': how the review screen edits and the CSV prints the field."""
    sub = _field_schema(schema, field)
    if _type_of(sub) in ("number", "integer"):
        return "number"
    if sub.get("format") == "date":
        return "date"
    return "text"


def normalize_value(schema: dict, field: str, value: Any) -> Any:
    """Check and normalise one submitted value. Empty means "not on the invoice" (None)."""
    kind = field_kind(schema, field)
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if kind == "number":
        if isinstance(value, bool):
            raise ReviewValueError(field, f"'{field}' must be a number")
        if isinstance(value, str):
            text = value.strip()
            if not _PLAIN_NUMBER.match(text):
                raise ReviewValueError(field, f"'{field}' must be a number such as 52.00 (no separators)")
            exact = Decimal(text)
        elif isinstance(value, int | float) and math.isfinite(value):
            exact = Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
        else:
            raise ReviewValueError(field, f"'{field}' must be a number")
        exponent = exact.normalize().as_tuple().exponent
        if isinstance(exponent, int) and -exponent > MAX_DECIMALS:
            # Never rounded silently: 12.34567 is refused, not stored as 12.3457.
            raise ReviewValueError(
                field, f"'{field}' has more than {MAX_DECIMALS} decimals; enter at most {MAX_DECIMALS}"
            )
        stored = float(exact) + 0.0  # + 0.0: "-0" is 0
        if Decimal(repr(stored)) != exact:
            # Too many significant digits for the stored number (about 15): 99999999999999.99
            # would come back as ...98. Refuse rather than change the amount.
            raise ReviewValueError(field, f"'{field}' has too many digits to store exactly")
        return stored
    if not isinstance(value, str):
        raise ReviewValueError(field, f"'{field}' must be text")
    text = value.strip()
    if kind == "date":
        try:
            parsed = date.fromisoformat(text) if len(text) == 10 else None
        except ValueError:
            parsed = None
        if parsed is None:
            raise ReviewValueError(field, f"'{field}' must be a date as YYYY-MM-DD")
        return parsed.isoformat()
    if len(text) > MAX_TEXT:
        raise ReviewValueError(field, f"'{field}' is longer than {MAX_TEXT} characters")
    pattern = _field_schema(schema, field).get("pattern")
    if pattern and not re.search(pattern, text):
        if re.search(pattern, text.upper()):  # "usd" for a currency code
            return text.upper()
        if pattern == "^[A-Z]{3}$":
            raise ReviewValueError(field, f"'{field}' must be a three-letter ISO 4217 code such as USD")
        raise ReviewValueError(field, f"'{field}' does not have the expected format ({pattern})")
    return text


def same_value(a: Any, b: Any) -> bool:
    if isinstance(a, int | float) and isinstance(b, int | float) and not isinstance(a, bool):
        return abs(float(a) - float(b)) < 1e-9
    return a == b


def current_data(result: dict, corrected: dict | None) -> dict:
    """The values under review: the corrections if any were saved, else the extractor's."""
    return copy.deepcopy(corrected if corrected is not None else result.get("data") or {})


def changed_top_level(before: dict, after: dict) -> list[tuple[str, Any, Any]]:
    """(field, previous, new) for every top-level key whose value differs."""
    keys = list(dict.fromkeys([*before.keys(), *after.keys()]))
    return [(k, before.get(k), after.get(k)) for k in keys if not same_value(before.get(k), after.get(k))]


def _covers(rule_field: str, path: str) -> bool:
    return rule_field == path or path.startswith(rule_field + "[") or path.startswith(rule_field + ".")


def evaluate(
    result: dict,
    rules: list[dict],
    data: dict,
    fields: list[str],
    *,
    quiet: set[str] | frozenset[str] | None = None,
    entered: dict | None = None,
    entered_names: list[str] | tuple[str, ...] = (),
) -> dict[str, Any]:
    """Re-run schema validation and the template's rules on the reviewed values.

    Returns the per-field view (issues first), the rule results and the unresolved issues.
    ``blocking`` issues prevent approval; ``warning`` issues must be acknowledged. A field the
    extractor doubted (its ``review`` reasons: two candidate suppliers, a tax rate without an
    amount) has status ``check`` until a reviewer changes the value.

    Fields in ``quiet`` may be empty without an issue (status ``empty``); by default, those of the
    template whose reviewed fields ``fields`` are (QUIET_WHEN_EMPTY). ``entered_names`` are
    the fields only a reviewer fills in (``entered`` holds their values); they come last, with
    status ``entered`` or ``empty``, and raise no issue here: an export profile that needs them
    checks them (accounting.py).

    Every field says where its value came from (``value_source``): ``extracted`` (as read from
    the document), ``corrected`` (a reviewer changed what was read), ``entered`` (typed in by a
    reviewer; the document does not carry it) or ``empty``.
    """
    if quiet is None:
        quiet = {
            f for t, names in QUIET_WHEN_EMPTY.items() if REVIEW_FIELDS.get(t) == list(fields) for f in names
        }
    schema = result.get("schema") or {}
    required = set(schema.get("required") or [])
    errors = validate_instance(schema, data)
    rule_results = run_rules(rules, data)
    original = result.get("data") or {}
    extracted = {f["path"]: f for f in result.get("fields", [])}
    failed_rules = [r for r in rule_results if r["status"] == "failed"]

    view = []
    for order, name in enumerate(fields):
        value = data.get(name)
        f = extracted.get(name) or {}
        messages = [e["message"] for e in errors if e["path"] == name]
        rule_msgs = [
            f"{r.get('description') or r['id']}: {r.get('message')}"
            for r in failed_rules
            if any(_covers(rf, name) for rf in r.get("fields", []))
        ]
        corrected = not same_value(value, original.get(name))
        # The extractor's doubts apply to its own value: a correction settles them.
        doubts = [] if corrected else [str(r) for r in f.get("review") or []]
        if value is None:
            if name in required:
                status = "missing_required"
            elif name in quiet and not doubts:
                status = "empty"
            else:
                status = "missing"
        elif messages:
            status = "invalid"
        elif rule_msgs:
            status = "rule_failed"
        elif doubts:
            status = "check"
        else:
            status = "valid"
        quality = f.get("quality") or None
        view.append(
            {
                "path": name,
                "kind": field_kind(schema, name),
                "required": name in required,
                "value": value,
                "original_value": original.get(name),
                "corrected": corrected,
                "extraction_status": f.get("status", "missing"),
                "evidence": f.get("evidence"),
                "method": f.get("method"),
                "quality": quality,
                "status": status,
                "messages": messages + rule_msgs,
                "review_reasons": doubts,
                "origin": "extracted",
                "value_source": "empty" if value is None else ("corrected" if corrected else "extracted"),
                "_order": order,
            }
        )
    entered = entered or {}
    for order, name in enumerate(entered_names, start=len(fields)):
        value = entered.get(name)
        view.append(
            {
                "path": name,
                "kind": "text",
                "required": False,
                "value": value,
                "original_value": None,
                "corrected": False,
                "extraction_status": "not_extracted",
                "evidence": None,
                "method": None,
                "quality": None,
                "status": "entered" if value is not None else "empty",
                "messages": [],
                "review_reasons": [],
                "origin": "entered",
                "value_source": "entered" if value is not None else "empty",
                "_order": order,
            }
        )

    # Blocking problems first, then values that are missing, then values a rule disputes, then
    # values a reviewer changed (what a second reviewer checks), then extracted values with low
    # heuristic quality (likely wrong but not flagged by any rule), then the rest; empty optional
    # fields and the fields only a reviewer fills in come last.
    rank = {"missing_required": 0, "invalid": 0, "missing": 1, "rule_failed": 2, "check": 2}

    def sort_key(item: dict) -> tuple[int, int]:
        if item["origin"] == "entered":
            return (7, item["_order"])
        if item["status"] in rank:
            return (rank[item["status"]], item["_order"])
        if item["status"] == "empty":
            return (6, item["_order"])
        if item["corrected"]:
            return (3, item["_order"])
        low = (item["quality"] or {}).get("level") == "low"
        return (4 if low else 5, item["_order"])

    view.sort(key=sort_key)
    for item in view:
        item.pop("_order")

    issues: list[dict[str, Any]] = []
    for item in view:
        name = item["path"]
        if item["status"] == "missing_required":
            issues.append({"severity": "blocking", "field": name, "message": "Required, but empty."})
        elif item["status"] == "invalid":
            for m in item["messages"]:
                issues.append({"severity": "blocking", "field": name, "message": m})
        elif item["status"] == "missing":
            issues.append(
                {
                    "severity": "warning",
                    "field": name,
                    "message": " ".join(item["review_reasons"])
                    or "Not found by the extractor. Enter it from the document, or 0 if the invoice has none.",
                }
            )
        elif item["status"] == "check":
            for reason in item["review_reasons"]:
                issues.append({"severity": "warning", "field": name, "message": f"Check: {reason}"})
    for e in errors:
        if e["path"] not in fields:
            issues.append({"severity": "warning", "field": e["path"], "message": e["message"]})
    for r in failed_rules:
        issues.append(
            {
                "severity": "warning",
                "field": None,
                "rule": r["id"],
                "message": f"Rule failed: {r.get('description') or r['id']}. {r.get('message') or ''}".strip(),
            }
        )
    return {
        "fields": view,
        "rules": rule_results,
        "schema_valid": not errors,
        "issues": issues,
    }


def snapshot(data: dict, fields: list[str]) -> dict[str, Any]:
    return {name: data.get(name) for name in fields}


def review_status(events: list[Any], fields: list[str]) -> tuple[str, Any | None]:
    """Status from the event log, oldest first: (status, the latest approval event or None).

    An approval stays valid only until a reviewed field is corrected after it.
    """
    approval = None
    corrected_since = False
    any_correction = False
    for ev in events:
        if ev.kind == "approval":
            approval, corrected_since = ev, False
        elif ev.kind == "correction" and ev.field in fields:
            any_correction = True
            if approval is not None:
                corrected_since = True
    if approval is not None:
        return ("changed_after_approval" if corrected_since else "approved"), approval
    return ("in_review" if any_correction else "not_reviewed"), None


def _csv_value(kind: str, value: Any) -> str:
    """An amount with every decimal it has and at least two (10.005 stays 10.005, never rounded),
    as the accounting CSV writes it; any other value made safe for a spreadsheet."""
    if kind == "number" and isinstance(value, int | float) and not isinstance(value, bool):
        return decimal_text(value, min_places=2)
    return _csv_safe(value)


def approved_csv_header(fields: list[str]) -> list[str]:
    """The columns of the approved CSV (docs/exports/approved-invoices.schema.json)."""
    return [*fields, *APPROVED_CSV_META]


def approved_csv_row(
    schema: dict,
    fields: list[str],
    values: dict[str, Any],
    original: dict[str, Any],
    approved_by: str | None,
    approved_at: str,
    document: str,
    extraction_id: str,
) -> list[str]:
    """One approved invoice as a CSV row: the approved values, which of them a reviewer
    changed, who approved them and when, and the way back to the original extraction."""
    corrected = [f for f in fields if not same_value(values.get(f), original.get(f))]
    return [
        *[_csv_value(field_kind(schema, f), values.get(f)) for f in fields],
        _csv_safe(" ".join(corrected)),
        _csv_safe(approved_by),
        approved_at,
        _csv_safe(document),
        extraction_id,
    ]


def csv_document(header: list[str], rows: list[list[str]]) -> bytes:
    """UTF-8 (no byte order mark), comma separated, LF line endings, quoted only when needed: a
    comma, quote or line break, and also a ";" or a tab (export.csv_text)."""
    return csv_text([header, *rows]).encode("utf-8")


def approved_csv(
    schema: dict,
    fields: list[str],
    values: dict[str, Any],
    original: dict[str, Any],
    approved_by: str | None,
    approved_at: str,
    document: str,
    extraction_id: str,
) -> bytes:
    """One header row and one row per approved invoice, ready for a spreadsheet or an import."""
    row = approved_csv_row(
        schema, fields, values, original, approved_by, approved_at, document, extraction_id
    )
    return csv_document(approved_csv_header(fields), [row])
