"""Regenerate the precomputed samples shown on the public website and the hosted home page.

The website (GitHub Pages) has no backend, and a hosted server shows signed-out visitors the
same page without giving them access to its API, so the interactive sample is a precomputed
example: this script runs the real extraction pipeline with default local settings
(deterministic engine, bundled RapidOCR, no AI provider) on fictional sample documents
that ship with the package, and writes for each sample:

    apps/web/public/samples/<name>/result.json   full ``run_extraction`` output (drives the page)
    apps/web/public/samples/<name>/export.json   the JSON export, as "Download JSON" returns it
    apps/web/public/samples/<name>/page-<n>.png  page previews, rendered like the worker does

Run from the repository root:

    uv run python scripts/build_site_sample.py           # regenerate
    uv run python scripts/build_site_sample.py --check   # fail if the committed samples are stale
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "apps" / "web" / "public" / "samples"

# (sample name in src/persistora_extract/samples, template)
SAMPLES: list[tuple[str, str]] = [
    ("invoice-classic", "invoice"),
    ("receipt-scanned", "receipt"),
]

# Bounding boxes produced by OCR can move by a pixel or two between platforms.
BBOX_TOLERANCE = 3.0


def _default_settings():
    """Default local settings: ignore any PERSISTORA_* variables and .env file of this machine."""
    for key in [k for k in os.environ if k.upper().startswith("PERSISTORA_")]:
        del os.environ[key]
    from persistora_extract.config import Settings

    return Settings(_env_file=None)


def _sample_path(name: str) -> Path:
    from importlib import resources

    root = resources.files("persistora_extract") / "samples"
    for entry in root.iterdir():
        if entry.name.rsplit(".", 1)[0] == name:
            return Path(str(entry))
    raise SystemExit(f"Unknown sample: {name}")


def generate(name: str, template: str, settings) -> tuple[dict[str, Any], bytes, list[bytes]]:
    from persistora_extract.export import to_json
    from persistora_extract.pipeline import ExtractionSpec, run_extraction
    from persistora_extract.worker import render_previews

    path = _sample_path(name)
    data = path.read_bytes()
    spec = ExtractionSpec.build(template=template)
    result = run_extraction(data, path.name, spec, settings)
    # The worker renders previews after extraction, with the same pixel cap.
    previews = render_previews(
        data, result["document"]["file_type"], min(settings.max_image_pixels, 20_000_000)
    )
    # JSON round trip turns tuples (bounding boxes) into lists, exactly as the API serialises them.
    result = json.loads(json.dumps(result))
    result["sample"] = {
        "name": name,
        "source": f"src/persistora_extract/samples/{path.name}",
        "template": template,
        "generator": "scripts/build_site_sample.py",
    }
    return result, to_json(result), previews


def _comparable(result: dict[str, Any]) -> dict[str, Any]:
    fields = []
    for f in result["fields"]:
        ev = f.get("evidence") or {}
        fields.append((f["path"], f["status"], f["value"], ev.get("page"), ev.get("text"), ev.get("bbox")))
    return {"data": result["data"], "fields": fields, "rules": result["validation"]["rules"]}


def _differences(expected: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    a, b = _comparable(expected), _comparable(actual)
    problems = []
    if a["data"] != b["data"]:
        problems.append("extracted data differs")
    if a["rules"] != b["rules"]:
        problems.append("validation rules differ")
    if len(a["fields"]) != len(b["fields"]):
        problems.append("number of fields differs")
    for fa, fb in zip(a["fields"], b["fields"], strict=False):
        if fa[:5] != fb[:5]:
            problems.append(f"field {fa[0]} differs: {fa[:5]} != {fb[:5]}")
        elif (fa[5] is None) != (fb[5] is None) or (
            fa[5] and any(abs(x - y) > BBOX_TOLERANCE for x, y in zip(fa[5], fb[5], strict=True))
        ):
            problems.append(f"bounding box of {fa[0]} differs: {fa[5]} != {fb[5]}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--check", action="store_true", help="compare with the committed samples, write nothing"
    )
    args = parser.parse_args(argv)

    settings = _default_settings()
    stale = []
    for name, template in SAMPLES:
        result, export, previews = generate(name, template, settings)
        folder = OUT / name
        if args.check:
            committed = json.loads((folder / "result.json").read_text(encoding="utf-8"))
            problems = _differences(committed, result)
            # The website names the engine version that produced the sample.
            if committed.get("engine_version") != result["engine_version"]:
                problems.append(
                    f"engine version differs: {committed.get('engine_version')} != {result['engine_version']}"
                )
            pages = len(result["document"]["pages"])
            missing = [
                f"page-{i}.png" for i in range(1, pages + 1) if not (folder / f"page-{i}.png").exists()
            ]
            if missing:
                problems.append(f"missing previews: {', '.join(missing)}")
            if problems:
                stale.append(name)
                print(f"{name}: stale", *problems, sep="\n  ")
            else:
                print(f"{name}: up to date")
            continue
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("page-*.png"):
            old.unlink()
        text = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
        (folder / "result.json").write_text(text, encoding="utf-8", newline="\n")
        (folder / "export.json").write_bytes(export + b"\n")
        for i, png in enumerate(previews, start=1):
            (folder / f"page-{i}.png").write_bytes(png)
        total = result["data"].get("total_amount")
        print(f"{name}: {len(result['fields'])} fields, total_amount={total}, {len(previews)} preview(s)")
    if stale:
        print("Regenerate with: uv run python scripts/build_site_sample.py", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
