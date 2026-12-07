"""JSON and CSV export of extraction results."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from decimal import Decimal, localcontext
from typing import Any

_FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")
_NUMERIC = re.compile(r"^-?\d+(?:\.\d+)?$")
# A spreadsheet that splits cells on ";" or a tab (a ";" list separator, a paste) starts a new
# cell after each of them, and one that ignores quotes starts a new row after a line break.
_SEGMENT_SPLIT = re.compile(r"([;\t\r\n]+)")
_NEEDS_QUOTES = re.compile(r'[,";\t\r\n]')


def decimal_text(value: int | float, min_places: int = 0) -> str:
    """The number as the decimal it was written as, never in exponent form and never rounded:
    1e21 -> "1000000000000000000000", 10.005 -> "10.005" (``min_places=2``: 1234.0 -> "1234.00")."""
    d = Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
    if not d.is_finite():
        return str(value)
    if d == 0:
        d = abs(d)  # "-0.0" is 0
    exponent = d.as_tuple().exponent
    have = max(0, -exponent) if isinstance(exponent, int) else 0
    if have < min_places:
        with localcontext() as ctx:
            ctx.prec = 400  # room for every digit of the largest float
            d = d.quantize(Decimal(1).scaleb(-min_places))
    return f"{d:f}"


def _csv_safe(value: Any) -> str:
    """Neutralise spreadsheet formula injection (OWASP CSV injection guidance).

    Every part of the text that a spreadsheet could read as a cell of its own (the start, and
    what follows a ";", a tab or a line break) and that starts with = + - @ (after spaces) gets a
    leading "'". A cell that is a plain number, negative ones included, stays a number."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return decimal_text(value)
    if isinstance(value, list | dict):
        value = json.dumps(value, ensure_ascii=False)
    text = str(value)
    if _NUMERIC.match(text):
        return text
    if text.lstrip(" ").startswith(_FORMULA_PREFIX):
        text = "'" + text
    parts = _SEGMENT_SPLIT.split(text)
    for i in range(2, len(parts), 2):  # the parts that follow a separator
        if parts[i].lstrip(" ").startswith(_FORMULA_PREFIX[:4]):
            parts[i] = "'" + parts[i]
    return "".join(parts)


def _csv_cell(cell: str) -> str:
    """A cell quoted when it holds a comma, quote or line break (as the csv module does) and also
    when it holds a ";" or a tab, so a spreadsheet using either as separator keeps it whole."""
    return '"' + cell.replace('"', '""') + '"' if _NEEDS_QUOTES.search(cell) else cell


def csv_text(rows: Iterable[list[str]]) -> str:
    """Comma separated, LF line endings, quotes doubled; cells are written as given."""
    return "".join(",".join(_csv_cell(c) for c in row) + "\n" for row in rows)


def export_payload(result: dict[str, Any], corrected: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = {
        "data": corrected if corrected is not None else result.get("data"),
        "corrected": corrected is not None,
        "fields": result.get("fields", []),
        "validation": result.get("validation"),
        "classification": result.get("classification"),
        "extraction": result.get("extraction"),
        "warnings": result.get("warnings", []),
        "quality_note": result.get("quality_note"),
    }
    if corrected is not None:
        payload["original_data"] = result.get("data")
    return payload


def to_json(result: dict[str, Any], corrected: dict[str, Any] | None = None) -> bytes:
    return json.dumps(export_payload(result, corrected), indent=2, ensure_ascii=False).encode("utf-8")


def _flatten(value: Any, prefix: str = "") -> list[tuple[str, Any]]:
    if isinstance(value, dict):
        out: list[tuple[str, Any]] = []
        for k, v in value.items():
            out.extend(_flatten(v, f"{prefix}.{k}" if prefix else k))
        return out
    if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
        out = []
        for i, v in enumerate(value):
            out.extend(_flatten(v, f"{prefix}[{i}]"))
        return out
    return [(prefix, value)]


def to_csv(result: dict[str, Any], corrected: dict[str, Any] | None = None) -> bytes:
    """One row per field path: value plus evidence, method, validation and quality."""
    data = corrected if corrected is not None else result.get("data") or {}
    fields = {f["path"]: f for f in result.get("fields", [])}
    rows: list[list[str]] = [
        [
            "field",
            "value",
            "status",
            "page",
            "method",
            "validation",
            "quality_level",
            "quality_score",
            "grounded",
            "evidence_text",
            "corrected",
        ]
    ]
    for path, value in _flatten(data):
        f = fields.get(path, {})
        ev = f.get("evidence") or {}
        original = f.get("value")
        was_corrected = corrected is not None and path in fields and original != value
        rows.append(
            [
                _csv_safe(path),
                _csv_safe(value),
                "corrected"
                if was_corrected
                else f.get("status", "extracted" if value is not None else "missing"),
                _csv_safe(ev.get("page")),
                _csv_safe(f.get("method")),
                _csv_safe((f.get("validation") or {}).get("status")),
                _csv_safe((f.get("quality") or {}).get("level")),
                _csv_safe((f.get("quality") or {}).get("score")),
                _csv_safe(f.get("grounded")),
                _csv_safe(ev.get("text")),
                "true" if was_corrected else "false",
            ]
        )
    return csv_text(rows).encode("utf-8")
