"""Turn a JSON Schema into extraction field specifications.

Extraction hints live in an optional ``x-persistora`` object on any property::

    "invoice_number": {
      "type": "string",
      "x-persistora": {"aliases": ["invoice no", "invoice #"], "value": "token", "pick": "first"}
    }

Supported hints: ``aliases`` (label synonyms, most specific first), ``strategy``
(``label`` | ``header_block`` | ``currency`` | ``section_list`` | ``section_text`` | ``none``),
``pick`` (``first`` | ``last`` | ``max`` | ``min``), ``value`` (``text`` | ``token``),
``lines`` (lines to join for multi-line values), ``conflict`` (``review``: flag the field for
review when labelled lines disagree), ``headerless`` and ``stop`` for tables.
Without hints, aliases are derived from the property name and title.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_SPLIT_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")


def norm_label(text: str) -> str:
    """Lower-case, keep letters, digits and '#'. Used for space-insensitive label matching."""
    return "".join(ch.lower() for ch in text if ch.isalnum() or ch == "#")


def default_aliases(name: str, title: str | None) -> list[str]:
    base = _SPLIT_CAMEL.sub(" ", name).replace("_", " ").replace("-", " ").strip().lower()
    aliases = [base]
    if title and title.lower() != base:
        aliases.append(title.lower())
    for suffix, alts in ((" number", [" no", " #", " num"]), (" id", [" number", " no"])):
        if base.endswith(suffix):
            stem = base[: -len(suffix)]
            aliases.extend(stem + a for a in alts)
    # "total amount" -> "total", "customer name" -> "customer": printed labels often omit the noun.
    for suffix in (" amount", " name", " value"):
        if base.endswith(suffix) and " " in base:
            stem = base[: -len(suffix)].strip()
            if len(stem) >= 3 and stem not in aliases:
                aliases.append(stem)
    return aliases


def _schema_type(schema: dict) -> str:
    t = schema.get("type")
    if isinstance(t, list):
        non_null = [x for x in t if x != "null"]
        t = non_null[0] if non_null else "null"
    if not t:
        if "properties" in schema:
            return "object"
        if "items" in schema:
            return "array"
        if "enum" in schema:
            return "string"
        return "string"
    return t


@dataclass
class FieldSpec:
    path: str
    name: str
    schema: dict[str, Any]
    type: str
    format: str | None
    enum: list[Any] | None
    aliases: list[str]
    strategy: str = "label"
    pick: str = "first"
    value_mode: str = "text"
    lines: int = 1
    required: bool = False
    pattern: str | None = None
    conflict: str | None = None  # "review": different values on different labelled lines

    @property
    def alias_norms(self) -> list[tuple[int, str]]:
        """(priority rank, normalised alias) sorted longest first for greedy matching."""
        pairs = [(rank, norm_label(a)) for rank, a in enumerate(self.aliases) if norm_label(a)]
        return sorted(pairs, key=lambda p: -len(p[1]))


@dataclass
class TableSpec:
    path: str
    name: str
    schema: dict[str, Any]
    columns: list[FieldSpec]
    aliases: list[str]
    stop: list[str]
    headerless: bool = False
    required: bool = False


@dataclass
class SchemaPlan:
    fields: list[FieldSpec] = field(default_factory=list)
    tables: list[TableSpec] = field(default_factory=list)
    lists: list[FieldSpec] = field(default_factory=list)  # arrays of scalars

    def all_label_norms(self) -> set[str]:
        out: set[str] = set()
        for f in self.fields + self.lists:
            out.update(n for _, n in f.alias_norms)
        for t in self.tables:
            for c in t.columns:
                out.update(n for _, n in c.alias_norms)
            out.update(norm_label(s) for s in t.stop)
        return {n for n in out if len(n) >= 2}


DEFAULT_STOP = [
    "subtotal",
    "sub total",
    "total",
    "tax",
    "vat",
    "gst",
    "shipping",
    "discount",
    "balance",
    "amount due",
    "notes",
    "terms",
    "thank you",
    "payment",
    "grand total",
]


def _field_spec(path: str, name: str, schema: dict, required: bool) -> FieldSpec:
    hints = schema.get("x-persistora") or {}
    aliases = [a.lower() for a in hints.get("aliases", [])] or default_aliases(name, schema.get("title"))
    return FieldSpec(
        path=path,
        name=name,
        schema=schema,
        type=_schema_type(schema),
        format=schema.get("format"),
        enum=schema.get("enum"),
        aliases=aliases,
        strategy=hints.get("strategy", "label"),
        pick=hints.get("pick", "first"),
        value_mode=hints.get("value", "text"),
        lines=int(hints.get("lines", 1)),
        required=required,
        pattern=schema.get("pattern"),
        conflict=hints.get("conflict"),
    )


def build_plan(schema: dict, prefix: str = "", plan: SchemaPlan | None = None, depth: int = 0) -> SchemaPlan:
    plan = plan or SchemaPlan()
    if depth > 6:
        return plan
    props: dict = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    for name, sub in props.items():
        if not isinstance(sub, dict):
            continue
        path = f"{prefix}{name}"
        t = _schema_type(sub)
        if t == "object":
            build_plan(sub, prefix=path + ".", plan=plan, depth=depth + 1)
        elif t == "array":
            items = sub.get("items") or {}
            hints = sub.get("x-persistora") or {}
            if isinstance(items, dict) and _schema_type(items) == "object":
                item_required = set(items.get("required") or [])
                cols = [
                    _field_spec(f"{path}[].{cname}", cname, cschema, cname in item_required)
                    for cname, cschema in (items.get("properties") or {}).items()
                    if isinstance(cschema, dict)
                ]
                plan.tables.append(
                    TableSpec(
                        path=path,
                        name=name,
                        schema=sub,
                        columns=cols,
                        aliases=[a.lower() for a in hints.get("aliases", [])]
                        or default_aliases(name, sub.get("title")),
                        stop=[s.lower() for s in hints.get("stop", DEFAULT_STOP)],
                        headerless=bool(hints.get("headerless", False)),
                        required=name in required,
                    )
                )
            else:
                spec = _field_spec(path, name, sub, name in required)
                if spec.strategy == "label":
                    spec.strategy = "section_list"
                spec.type = "array"
                plan.lists.append(spec)
        else:
            plan.fields.append(_field_spec(path, name, sub, name in required))
    return plan


def empty_instance(schema: dict, depth: int = 0) -> Any:
    """Build an instance with every property present and set to null (arrays -> null)."""
    t = _schema_type(schema)
    if t == "object" and depth < 7:
        return {
            k: empty_instance(v, depth + 1)
            for k, v in (schema.get("properties") or {}).items()
            if isinstance(v, dict)
        }
    return None


def set_path(data: dict, path: str, value: Any) -> None:
    parts = path.split(".")
    cur = data
    for p in parts[:-1]:
        if not isinstance(cur.get(p), dict):
            cur[p] = {}
        cur = cur[p]
    cur[parts[-1]] = value


def get_path(data: Any, path: str) -> Any:
    cur = data
    for token in re.findall(r"[^.\[\]]+|\[\d+\]", path):
        if token.startswith("["):
            idx = int(token[1:-1])
            if not isinstance(cur, list) or idx >= len(cur):
                return None
            cur = cur[idx]
        else:
            if not isinstance(cur, dict):
                return None
            cur = cur.get(token)
        if cur is None:
            return None
    return cur


def prune_nulls(value: Any) -> Any:
    """Remove null-valued keys so JSON Schema treats them as absent (not as wrong-typed)."""
    if isinstance(value, dict):
        return {k: prune_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [prune_nulls(v) for v in value]
    return value
