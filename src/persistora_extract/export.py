"""JSON and CSV export of extraction results."""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

_FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")
_NUMERIC = re.compile(r"^-?\d+(?:\.\d+)?$")


def _csv_safe(value: Any) -> str:
    """Neutralise spreadsheet formula injection (OWASP CSV injection guidance)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, list | dict):
        value = json.dumps(value, ensure_ascii=False)
    text = str(value)
    if text.startswith(_FORMULA_PREFIX) and not _NUMERIC.match(text):
        return "'" + text
    return text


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
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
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
    )
    for path, value in _flatten(data):
        f = fields.get(path, {})
        ev = f.get("evidence") or {}
        original = f.get("value")
        was_corrected = corrected is not None and path in fields and original != value
        writer.writerow(
            [
                path,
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
    return buf.getvalue().encode("utf-8")
