"""Schema validation, cross-field rules and quality indicators.

Validation never modifies extracted values. It only reports problems and lowers the
heuristic quality score of the fields involved.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError

from .errors import InvalidSchema
from .extraction.fields import get_path, prune_nulls
from .extraction.result import FieldResult, level_for

MAX_SCHEMA_PROPERTIES = 300
MAX_SCHEMA_DEPTH = 6
MAX_SCHEMA_BYTES = 256 * 1024


def _walk(schema: Any, depth: int, counter: list[int]) -> None:
    if depth > MAX_SCHEMA_DEPTH:
        raise InvalidSchema(f"Schema nesting exceeds {MAX_SCHEMA_DEPTH} levels")
    if isinstance(schema, dict):
        ref = schema.get("$ref")
        if isinstance(ref, str) and not ref.startswith("#"):
            raise InvalidSchema("Only local '$ref' pointers (starting with '#') are allowed")
        props = schema.get("properties")
        if isinstance(props, dict):
            counter[0] += len(props)
            if counter[0] > MAX_SCHEMA_PROPERTIES:
                raise InvalidSchema(f"Schema defines more than {MAX_SCHEMA_PROPERTIES} properties")
            for sub in props.values():
                _walk(sub, depth + 1, counter)
        for key in ("items", "additionalProperties"):
            if isinstance(schema.get(key), dict):
                _walk(schema[key], depth + 1, counter)
        for key in ("anyOf", "oneOf", "allOf"):
            for sub in schema.get(key) or []:
                _walk(sub, depth + 1, counter)


def check_user_schema(schema: Any) -> dict:
    """Validate a user-supplied extraction schema. Raises :class:`InvalidSchema`."""
    import json

    if not isinstance(schema, dict):
        raise InvalidSchema("Schema must be a JSON object")
    if len(json.dumps(schema)) > MAX_SCHEMA_BYTES:
        raise InvalidSchema("Schema is too large")
    if schema.get("type", "object") != "object" or not isinstance(schema.get("properties"), dict):
        raise InvalidSchema("The root schema must be an object with 'properties'")
    if not schema["properties"]:
        raise InvalidSchema("The schema must define at least one property")
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise InvalidSchema(f"Invalid JSON Schema: {exc.message}", details={"path": list(exc.path)}) from exc
    _walk(schema, 0, [0])
    return schema


def _json_path(path) -> str:
    out = ""
    for p in path:
        if isinstance(p, int):
            out += f"[{p}]"
        else:
            out += ("." if out else "") + str(p)
    return out


def validate_instance(schema: dict, data: dict) -> list[dict[str, str]]:
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = []
    for err in sorted(validator.iter_errors(prune_nulls(data)), key=lambda e: list(e.absolute_path)):
        path = _json_path(err.absolute_path)
        if err.validator == "required":
            missing = err.message.split("'")[1] if "'" in err.message else ""
            path = f"{path}.{missing}" if path and missing else (missing or path)
        errors.append({"path": path, "message": err.message, "validator": str(err.validator)})
    return errors


# --- cross-field rules --------------------------------------------------------------------


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or not isinstance(v, int | float):
        return None
    return float(v) if math.isfinite(v) else None


def _date(v: Any) -> date | None:
    if not isinstance(v, str):
        return None
    try:
        return date.fromisoformat(v[:10])
    except ValueError:
        return None


def _rule_sum(rule: dict, data: dict) -> dict:
    total = _num(get_path(data, rule["equals"]))
    fields = [t["field"] for t in rule["terms"]] + [rule["equals"]]
    acc = 0.0
    used = 0
    for term in rule["terms"]:
        val = _num(get_path(data, term["field"]))
        if val is None:
            if term.get("optional"):
                continue
            return {"status": "skipped", "message": f"'{term['field']}' is missing", "fields": fields}
        acc += val * term.get("sign", 1)
        used += 1
    if total is None or used == 0:
        return {"status": "skipped", "message": f"'{rule['equals']}' is missing", "fields": fields}
    tol = float(rule.get("tolerance", 0.01))
    ok = abs(acc - total) <= tol + 1e-9
    return {
        "status": "passed" if ok else "failed",
        "expected": round(acc, 4),
        "actual": total,
        "message": None if ok else f"Computed {round(acc, 2)} but '{rule['equals']}' is {total}",
        "fields": fields,
    }


def _rule_array_sum(rule: dict, data: dict) -> dict:
    items = get_path(data, rule["array"])
    target_field = rule["equals"]
    target = _num(get_path(data, target_field))
    if target is None and rule.get("fallback_equals"):
        target_field = rule["fallback_equals"]
        target = _num(get_path(data, target_field))
    fields = [rule["array"], target_field]
    if not isinstance(items, list) or not items:
        return {"status": "skipped", "message": f"'{rule['array']}' is empty", "fields": fields}
    values = [_num(i.get(rule["item_field"])) if isinstance(i, dict) else None for i in items]
    if any(v is None for v in values):
        return {
            "status": "skipped",
            "message": f"some '{rule['item_field']}' values are missing",
            "fields": fields,
        }
    if target is None:
        return {"status": "skipped", "message": f"'{target_field}' is missing", "fields": fields}
    acc = sum(values)  # type: ignore[arg-type]
    ok = abs(acc - target) <= float(rule.get("tolerance", 0.01)) + 1e-9
    return {
        "status": "passed" if ok else "failed",
        "expected": round(acc, 4),
        "actual": target,
        "message": None if ok else f"Items sum to {round(acc, 2)} but '{target_field}' is {target}",
        "fields": fields,
    }


def _rule_array_product(rule: dict, data: dict) -> dict:
    items = get_path(data, rule["array"])
    fields = [rule["array"]]
    if not isinstance(items, list) or not items:
        return {"status": "skipped", "message": f"'{rule['array']}' is empty", "fields": fields}
    checked = 0
    bad: list[int] = []
    tol = float(rule.get("tolerance", 0.01))
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        factors = [_num(item.get(f)) for f in rule["factors"]]
        expected = _num(item.get(rule["equals"]))
        if expected is None or any(f is None for f in factors):
            continue
        prod = math.prod(factors)  # type: ignore[arg-type]
        checked += 1
        if abs(prod - expected) > tol + 1e-9:
            bad.append(idx)
    if checked == 0:
        return {"status": "skipped", "message": "no line has all values", "fields": fields}
    if bad:
        return {
            "status": "failed",
            "message": f"{len(bad)} line(s) where {' × '.join(rule['factors'])} ≠ {rule['equals']}",
            "fields": [f"{rule['array']}[{i}].{rule['equals']}" for i in bad],
            "items": bad,
        }
    return {"status": "passed", "message": None, "fields": fields, "checked": checked}


def _rule_date_order(rule: dict, data: dict) -> dict:
    a, b = _date(get_path(data, rule["before"])), _date(get_path(data, rule["after"]))
    fields = [rule["before"], rule["after"]]
    if a is None or b is None:
        return {"status": "skipped", "message": "a date is missing", "fields": fields}
    ok = a <= b
    return {
        "status": "passed" if ok else "failed",
        "message": None if ok else f"'{rule['after']}' ({b}) is before '{rule['before']}' ({a})",
        "fields": fields,
    }


_RULES = {
    "sum": _rule_sum,
    "array_sum": _rule_array_sum,
    "array_product": _rule_array_product,
    "date_order": _rule_date_order,
}


def run_rules(rules: list[dict], data: dict) -> list[dict]:
    out = []
    for rule in rules:
        fn = _RULES.get(rule.get("type", ""))
        if fn is None:
            out.append(
                {
                    "id": rule.get("id"),
                    "status": "skipped",
                    "message": f"unknown rule type {rule.get('type')}",
                    "fields": [],
                }
            )
            continue
        try:
            res = fn(rule, data)
        except (KeyError, TypeError) as exc:
            res = {"status": "skipped", "message": f"rule misconfigured: {exc}", "fields": []}
        res = {"id": rule.get("id"), "description": rule.get("description"), **res}
        out.append(res)
    return out


def _covers(rule_field: str, path: str) -> bool:
    if rule_field == path:
        return True
    return path.startswith(rule_field + "[") or path.startswith(rule_field + ".")


def apply_validation(
    fields: list[FieldResult], schema_errors: list[dict], rule_results: list[dict]
) -> list[FieldResult]:
    """Attach schema and rule outcomes to each field and adjust heuristic quality."""
    by_path = {f.path: f for f in fields}
    for f in fields:
        if f.status == "extracted":
            f.validation.status = "valid"
    for err in schema_errors:
        target = by_path.get(err["path"])
        if target is None:
            # Errors on array items map to the array's first matching field.
            target = next((f for f in fields if f.path.startswith(err["path"]) and err["path"]), None)
        if target is None:
            continue
        if err.get("validator") == "required" and target.status != "extracted":
            target.validation.status = "missing_required"
        else:
            target.validation.status = "invalid"
            target.quality.score = round(min(target.quality.score, 0.2), 3)
            target.quality.signals.append("schema_invalid")
        target.validation.messages.append(err["message"])
    for rule in rule_results:
        if rule["status"] != "failed":
            continue
        for f in fields:
            if f.status != "extracted":
                continue
            if any(_covers(rf, f.path) for rf in rule.get("fields", [])):
                if f.validation.status == "valid":
                    f.validation.status = "rule_failed"
                f.validation.messages.append(f"rule '{rule['id']}' failed: {rule.get('message')}")
                f.quality.score = round(max(0.05, f.quality.score - 0.25), 3)
                f.quality.signals.append(f"rule_failed:{rule['id']}")
    for rule in rule_results:
        if rule["status"] != "passed":
            continue
        for f in fields:
            if f.status == "extracted" and any(_covers(rf, f.path) for rf in rule.get("fields", [])):
                f.quality.score = round(min(1.0, f.quality.score + 0.05), 3)
                f.quality.signals.append(f"rule_passed:{rule['id']}")
    for f in fields:
        f.quality.level = level_for(f.quality.score)
    return fields
