"""Built-in, versioned extraction templates.

Each template lives in ``templates/<name>/v<major>.json`` and bundles a JSON Schema (with
``x-persistora`` extraction hints), cross-field validation rules and classification keywords.
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources
from typing import Any

from ..errors import NotFound


@lru_cache(maxsize=1)
def _load_all() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    root = resources.files(__package__)
    for entry in sorted(root.iterdir(), key=lambda e: e.name):
        if not entry.is_dir() or entry.name.startswith(("_", ".")):
            continue
        versions = sorted(
            (f for f in entry.iterdir() if f.name.startswith("v") and f.name.endswith(".json")),
            key=lambda f: int(f.name[1:-5]),
        )
        if not versions:
            continue
        data = json.loads(versions[-1].read_text(encoding="utf-8"))
        out[data["name"]] = data
    return out


def list_templates() -> list[dict[str, Any]]:
    return [
        {
            "name": t["name"],
            "version": t["version"],
            "title": t["title"],
            "description": t["description"],
            "priority": t.get("priority"),
            "fields": list(t["schema"].get("properties", {}).keys()),
            "rules": [r["id"] for r in t.get("rules", [])],
        }
        for t in _load_all().values()
    ]


def get_template(name: str) -> dict[str, Any]:
    templates = _load_all()
    if name not in templates:
        raise NotFound(f"Unknown template '{name}'", details={"available": sorted(templates)})
    return json.loads(json.dumps(templates[name]))  # defensive copy


def template_keywords() -> dict[str, list[str]]:
    return {name: t.get("keywords", []) for name, t in _load_all().items()}
