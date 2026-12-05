"""Real-document benchmark: CORD v2 receipts through the default local pipeline.

    uv run --group bench python -m benchmarks.cord --split test --label baseline
    uv run --group bench python -m benchmarks.cord --split validation --limit 20 -v

Dataset: CORD v2, the Consolidated Receipt Dataset by Clova AI (https://github.com/clovaai/cord):
photographs of Indonesian shop and restaurant receipts with word boxes and labels, licensed
CC BY 4.0. Files are downloaded from Hugging Face at a pinned revision, verified by SHA-256 and
kept in a local cache outside the repository; they are never committed.

Every receipt image goes through ``run_extraction`` with the built-in ``receipt`` template and
default settings: the call the API worker makes for an upload, with local OCR and the
deterministic engine. CORD's words, boxes and labels are used only for scoring.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from benchmarks.run import Tally, _pct, environment, peak_rss_mb, values_equal

ROOT = Path(__file__).resolve().parent
DATASET = "naver-clova-ix/cord-v2"
REVISION = "7f0115a4b758a71d6473b8d085751692da2fef98"
# split -> (path in the dataset repository, size in bytes, SHA-256)
FILES = {
    "validation": (
        "data/validation-00000-of-00001-cc3c5779fe22e8ca.parquet",
        242080800,
        "0d0f6dac11fdcc549de2746aa9f53136a3bc22a2a1aff2b0b847f7622ad60c15",
    ),
    "test": (
        "data/test-00000-of-00001-9c204eb3f4e11791.parquet",
        234202795,
        "51c65f1788faff392abe2a0b55b023eb23e9be551c509138eaa3a832514224e7",
    ),
}
LICENSE = "CC BY 4.0"
SOURCE = "https://github.com/clovaai/cord"

# CORD label -> receipt template field. Only these are scored.
SCALAR_FIELDS = {
    "total.total_price": "total_amount",
    "sub_total.subtotal_price": "subtotal",
    "sub_total.tax_price": "tax",
}
ITEM_COLUMNS = {"nm": "description", "cnt": "quantity", "price": "amount"}
ITEM_CATEGORIES = {"menu.nm": "description", "menu.cnt": "quantity", "menu.price": "amount"}
# Template fields CORD v2 does not annotate (store and payment labels were removed from the
# public release). Returned values are counted but cannot be scored.
NOT_ANNOTATED = ["merchant_name", "receipt_number", "transaction_date", "payment_method", "currency", "tip"]
SCORED_FIELDS = [*SCALAR_FIELDS.values(), *(f"line_items.{c}" for c in ITEM_COLUMNS.values())]

# Evidence location rule (see --help and the report): the returned box must cover at least
# half of the annotated value box and be at most three annotated lines tall.
MIN_COVER = 0.5
MAX_HEIGHT_RATIO = 3.0


# --- data ------------------------------------------------------------------------------------


def data_dir(arg: Path | None) -> Path:
    base = arg or Path(os.environ.get("PERSISTORA_BENCH_DATA", Path.home() / ".cache" / "persistora-extract"))
    return base / "cord-v2" / REVISION[:12]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(split: str, directory: Path, *, verbose: bool = False) -> Path:
    """Download one split at the pinned revision (once) and verify its SHA-256."""
    import httpx

    rel, size, sha = FILES[split]
    target = directory / f"{split}.parquet"
    if target.exists() and target.stat().st_size == size and _sha256(target) == sha:
        return target
    directory.mkdir(parents=True, exist_ok=True)
    url = f"https://huggingface.co/datasets/{DATASET}/resolve/{REVISION}/{rel}"
    part = target.with_suffix(".part")
    if verbose:
        print(f"downloading {url} ({size / 1e6:.0f} MB)", file=sys.stderr)
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r:
        r.raise_for_status()
        with part.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    got = _sha256(part)
    if got != sha or part.stat().st_size != size:
        part.unlink()
        raise SystemExit(f"checksum mismatch for {split}: expected {sha}, got {got}")
    part.replace(target)
    return target


@dataclass
class Sample:
    image_id: int
    image: bytes
    gt: dict[str, Any]
    truth: dict[str, Any] = field(default_factory=dict)
    boxes: dict[str, list[tuple[float, float, float, float]]] = field(default_factory=dict)
    exclusions: list[str] = field(default_factory=list)


def load(split: str, directory: Path) -> list[Sample]:
    import pyarrow.parquet as pq

    table = pq.read_table(directory / f"{split}.parquet", columns=["image", "ground_truth"])
    samples = []
    for row in table.to_pylist():
        gt = json.loads(row["ground_truth"])
        s = Sample(image_id=int(gt["meta"]["image_id"]), image=row["image"]["bytes"], gt=gt)
        s.truth, s.boxes, s.exclusions = ground_truth(gt)
        samples.append(s)
    samples.sort(key=lambda s: s.image_id)
    return samples


# --- ground truth ----------------------------------------------------------------------------


def parse_amount_truth(text: Any) -> float | None:
    """Parse an annotated Indonesian amount ("60.000", "Rp 60,000", "1.250.000,00").

    Used only on ground truth. Separators are thousands separators unless the last one is
    followed by exactly two digits (cents), which is how these receipts print money. A
    trailing dash ("15.000,-") means "no cents", not a negative amount.
    """
    if text is None:
        return None
    s = re.sub(r"[^\d.,\-]", "", str(text)).strip(".,")
    neg = s.startswith("-")
    s = s.strip("-").strip(".,").rstrip("-").strip(".,")
    if not s or not re.search(r"\d", s):
        return None
    cents = ""
    m = re.fullmatch(r"(.*\d)[.,](\d{2})", s)
    if m:
        s, cents = m.group(1), m.group(2)
    digits = re.sub(r"[.,]", "", s)
    if not digits.isdigit():
        return None
    value = float(digits) + (float(cents) / 100 if cents else 0.0)
    return -value if neg else value


def parse_count_truth(text: Any) -> float | None:
    """Parse an annotated quantity ("2", "2x", "x 2", "1.00", "3 pcs")."""
    if text is None:
        return None
    m = re.search(r"\d+(?:[.,]\d+)?", str(text))
    return float(m.group(0).replace(",", ".")) if m else None


def _text(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, list):
        v = " ".join(str(x) for x in v if x is not None)
    s = re.sub(r"\s+", " ", str(v)).strip()
    return s or None


def _box(words: list[dict]) -> tuple[float, float, float, float] | None:
    xs, ys = [], []
    for w in words:
        q = w.get("quad") or {}
        xs += [q.get(f"x{i}") for i in range(1, 5)]
        ys += [q.get(f"y{i}") for i in range(1, 5)]
    xs = [float(x) for x in xs if x is not None]
    ys = [float(y) for y in ys if y is not None]
    if not xs or not ys:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


UNSCORABLE = "__unscorable__"


def _item_row(item: dict[str, Any]) -> dict[str, Any]:
    price = item.get("price")
    if isinstance(price, list):  # price printed on several lines: the last one is the line total
        price = price[-1]
    return {
        "description": _text(item.get("nm")),
        "quantity": parse_count_truth(_text(item.get("cnt"))),
        "amount": parse_amount_truth(_text(price)),
    }


def ground_truth(gt: dict[str, Any]) -> tuple[dict[str, Any], dict[str, list], list[str]]:
    """Map a CORD annotation to receipt-template ground truth, value boxes and exclusions.

    Returns ``truth`` (``None`` = CORD annotates no such value on this receipt), the value
    boxes per field (key words such as "TOTAL" excluded) and notes on what was excluded.
    A label annotated on several lines is stored as ``{"any_of": [...]}``: any one counts.
    Sub-items (``menu.sub``: toppings, add-ons) are not line items in the ground truth; they
    are kept in ``line_item_subrows`` so that returning one is not counted as spurious.
    """
    parse = gt.get("gt_parse") or {}
    exclusions: list[str] = []
    truth: dict[str, Any] = {}
    for category, field_name in SCALAR_FIELDS.items():
        group, key = category.split(".")
        raw = (parse.get(group) or {}).get(key) if isinstance(parse.get(group), dict) else None
        raws = raw if isinstance(raw, list) else [raw]
        values = [parse_amount_truth(r) for r in raws if r is not None]
        if raw is None:
            truth[field_name] = None
        elif any(v is None for v in values):
            exclusions.append(f"{field_name}: annotated text {raw!r} is not an amount; not scored")
            truth[field_name] = UNSCORABLE
        elif len(values) > 1:
            exclusions.append(f"{field_name}: {len(values)} annotated values; a match with any counts")
            truth[field_name] = {"any_of": values}
        else:
            truth[field_name] = values[0]
    menu = parse.get("menu") or []
    if isinstance(menu, dict):
        menu = [menu]
    rows, subrows = [], []
    for item in menu:
        if not isinstance(item, dict):
            continue
        row = _item_row(item)
        if any(v is not None for v in row.values()):
            rows.append(row)
        sub = item.get("sub") or []
        for s in [sub] if isinstance(sub, dict) else sub:
            if isinstance(s, dict):
                subrows.append(_item_row(s))
    truth["line_items"] = rows
    truth["line_item_subrows"] = subrows

    boxes: dict[str, list] = {}
    for line in gt.get("valid_line") or []:
        cat = line.get("category")
        name = SCALAR_FIELDS.get(cat) or (
            f"line_items.{ITEM_CATEGORIES[cat]}" if cat in ITEM_CATEGORIES else None
        )
        if not name:
            continue
        words = [w for w in line.get("words") or [] if not w.get("is_key")]
        b = _box(words)
        if b:
            boxes.setdefault(name, []).append(b)
    return truth, boxes, exclusions


# --- scoring ---------------------------------------------------------------------------------


def _cell_equal(pred: Any, truth: Any) -> bool:
    return values_equal(pred, truth, exact=False)


def align_rows(truth_rows: list[dict], pred_rows: list[dict]) -> list[tuple[int | None, int | None]]:
    """Order-preserving alignment of predicted to annotated line items.

    Dynamic programming over both lists in document order; a pair scores the number of equal
    cells (description, quantity, amount) and is only allowed when at least one cell is equal.
    Unpaired rows count as missing (annotated) or spurious (predicted) cells.
    """
    n, m = len(truth_rows), len(pred_rows)

    def score(i: int, j: int) -> int:
        return sum(
            _cell_equal(pred_rows[j].get(c), truth_rows[i].get(c))
            for c in ITEM_COLUMNS.values()
            if truth_rows[i].get(c) is not None
        )

    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            s = score(i, j)
            dp[i][j] = max(dp[i + 1][j], dp[i][j + 1], dp[i + 1][j + 1] + s if s else 0)
    pairs: list[tuple[int | None, int | None]] = []
    i = j = 0
    while i < n and j < m:
        s = score(i, j)
        if s and dp[i][j] == dp[i + 1][j + 1] + s:
            pairs.append((i, j))
            i, j = i + 1, j + 1
        elif dp[i][j] == dp[i + 1][j]:
            pairs.append((i, None))
            i += 1
        else:
            pairs.append((None, j))
            j += 1
    pairs += [(k, None) for k in range(i, n)] + [(None, k) for k in range(j, m)]
    return pairs


def _matches_sub_item(prow: dict[str, Any], subrows: list[dict[str, Any]]) -> bool:
    return any(
        _cell_equal(prow.get(c), s.get(c))
        for s in subrows
        for c in ("description", "amount")
        if s.get(c) is not None
    )


def _items(pred: Any) -> list[dict]:
    return [r for r in pred if isinstance(r, dict)] if isinstance(pred, list) else []


def score_document(pred: dict[str, Any], truth: dict[str, Any]) -> dict[str, Any]:
    """Per-field tallies, line-item row stats and a readable mismatch list for one receipt."""
    tallies = {f: Tally() for f in SCORED_FIELDS}
    mismatches: list[dict[str, Any]] = []
    for f in SCALAR_FIELDS.values():
        tv = truth.get(f)
        if tv == UNSCORABLE:
            continue
        pv = pred.get(f)
        if isinstance(tv, dict):  # several annotated values: a match with any one counts
            tv = next((v for v in tv["any_of"] if _cell_equal(pv, v)), tv["any_of"][-1])
        tallies[f].add(pv, tv)
        if not _cell_equal(pv, tv):
            mismatches.append({"field": f, "expected": tv, "got": pv})
    trows, prows = truth.get("line_items") or [], _items(pred.get("line_items"))
    subrows = truth.get("line_item_subrows") or []
    rows = {
        "truth_rows": len(trows),
        "pred_rows": len(prows),
        "rows_exact": 0,
        "rows_paired": 0,
        "pred_rows_matching_sub_items": 0,
    }
    for i, j in align_rows(trows, prows):
        trow = trows[i] if i is not None else {}
        prow = prows[j] if j is not None else {}
        if i is None and _matches_sub_item(prow, subrows):
            rows["pred_rows_matching_sub_items"] += 1  # an add-on line: not annotated as an item
            continue
        exact = i is not None and j is not None
        rows["rows_paired"] += exact
        for col in ITEM_COLUMNS.values():
            tv, pv = trow.get(col), prow.get(col)
            tallies[f"line_items.{col}"].add(pv, tv)
            if not _cell_equal(pv, tv):
                exact = False
                where = f"line_items[{i if i is not None else '-'}/{j if j is not None else '-'}].{col}"
                mismatches.append({"field": where, "expected": tv, "got": pv})
        rows["rows_exact"] += exact
    # Names only: CORD v2 withheld store and payment labels, so the store names and payment
    # details the engine reads from the images are not written into the published results.
    unscored = [f for f in NOT_ANNOTATED if pred.get(f) not in (None, "", [])]
    return {
        "fields": {f: t.__dict__ for f, t in tallies.items()},
        "rows": rows,
        "mismatches": mismatches,
        "unscored_returned": unscored,
    }


def _intersection(a: tuple, b: tuple) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(w, 0.0) * max(h, 0.0)


def evidence_hit(evidence_box: Any, truth_boxes: list[tuple]) -> bool:
    """True if the evidence box points at one of the annotated value boxes (rule in module docs)."""
    if not evidence_box or len(evidence_box) != 4:
        return False
    e = tuple(float(v) for v in evidence_box)
    for g in truth_boxes:
        area = (g[2] - g[0]) * (g[3] - g[1])
        if area <= 0:
            continue
        cover = _intersection(e, g) / area
        if cover >= MIN_COVER and (e[3] - e[1]) <= MAX_HEIGHT_RATIO * (g[3] - g[1]):
            return True
    return False


_ITEM_PATH = re.compile(r"^line_items\[(\d+)\]\.(\w+)$")


def score_evidence(result: dict[str, Any], sample: Sample, size_ok: bool) -> dict[str, Any]:
    """Check where returned evidence points, for fields CORD gives a location for.

    Scalars: every returned value whose field has an annotated box on this receipt.
    Line items: returned amounts and descriptions, against any annotated box of that column.
    """
    out = {
        f: {
            "checked": 0,
            "page_ok": 0,
            "region_ok": 0,
            "correct_value_checked": 0,
            "correct_value_region_ok": 0,
        }
        for f in SCORED_FIELDS
    }
    if not size_ok:
        return {"skipped": "image size differs from the annotation", **out}
    pred = result.get("data") or {}
    for f in result.get("fields") or []:
        path = f.get("path") or ""
        m = _ITEM_PATH.match(path)
        if m:
            name, value = f"line_items.{m.group(2)}", f.get("value")
            correct = any(_cell_equal(value, r.get(m.group(2))) for r in sample.truth.get("line_items") or [])
        elif path in SCALAR_FIELDS.values():
            name, value = path, pred.get(path)
            tv = sample.truth.get(path)
            options = tv["any_of"] if isinstance(tv, dict) else [] if tv in (None, UNSCORABLE) else [tv]
            correct = any(_cell_equal(value, v) for v in options)
        else:
            continue
        if name not in out or value in (None, "") or not sample.boxes.get(name):
            continue
        ev = f.get("evidence") or {}
        o = out[name]
        o["checked"] += 1
        page_ok = ev.get("page") == 1
        hit = page_ok and evidence_hit(ev.get("bbox"), sample.boxes[name])
        o["page_ok"] += page_ok
        o["region_ok"] += hit
        if correct:
            o["correct_value_checked"] += 1
            o["correct_value_region_ok"] += hit
    return out


# --- run -------------------------------------------------------------------------------------


def _image_size(data: bytes) -> tuple[int, int]:
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as img:
        img = ImageOps.exif_transpose(img)
        return img.size


def run(split: str, directory: Path, *, limit: int | None, verbose: bool) -> dict[str, Any]:
    from persistora_extract.config import Settings
    from persistora_extract.pipeline import ExtractionSpec, run_extraction

    samples = load(split, directory)
    if limit:
        samples = samples[:limit]
    settings = Settings(_env_file=None)  # defaults: local only, RapidOCR, deterministic
    spec = ExtractionSpec.build(template="receipt")
    docs: list[dict[str, Any]] = []
    started = time.perf_counter()
    for s in samples:
        name = f"cord-{split}-{s.image_id:04d}"
        meta_size = s.gt.get("meta", {}).get("image_size") or {}
        size = _image_size(s.image)
        size_ok = (meta_size.get("width"), meta_size.get("height")) == size
        row: dict[str, Any] = {
            "image_id": s.image_id,
            "file": name,
            "exclusions": s.exclusions,
            "image_size": list(size),
            "annotation_size_matches": size_ok,
        }
        t0 = time.perf_counter()
        try:
            result = run_extraction(s.image, name, spec, settings)
        except Exception as exc:  # any failure is a processing failure, not a crash of the run
            row.update(
                status="error",
                error=f"{type(exc).__name__}: {getattr(exc, 'code', '')} {exc}"[:300],
                latency_s=round(time.perf_counter() - t0, 3),
            )
            docs.append(row)
            continue
        row["latency_s"] = round(time.perf_counter() - t0, 3)
        scored = score_document(result["data"], s.truth)
        row.update(
            status="ok",
            ocr_used=result["document"]["ocr_used"],
            schema_valid=result["validation"]["schema_valid"],
            rules_failed=result["validation"]["summary"]["rules_failed"],
            evidence=score_evidence(result, s, size_ok),
            **scored,
        )
        docs.append(row)
        if verbose:
            print(
                f"  {name}  {row['latency_s']:>6.2f}s  mismatches={len(scored['mismatches'])}",
                file=sys.stderr,
            )
    return {
        "wall_time_s": round(time.perf_counter() - started, 2),
        "peak_rss_mb": peak_rss_mb(),
        "documents": docs,
    }


def aggregate(docs: list[dict[str, Any]]) -> dict[str, Any]:
    ok = [d for d in docs if d["status"] == "ok"]
    per_field = {}
    overall = Tally()
    for f in SCORED_FIELDS:
        t = Tally()
        for d in ok:
            part = Tally()
            part.__dict__.update(d["fields"][f])
            t.merge(part)
        overall.merge(t)
        per_field[f] = t.metrics()
    evidence = {}
    for f in SCORED_FIELDS:
        keys = ("checked", "page_ok", "region_ok", "correct_value_checked", "correct_value_region_ok")
        agg = {k: sum((d["evidence"].get(f) or {}).get(k, 0) for d in ok) for k in keys}
        agg["region_rate"] = round(agg["region_ok"] / agg["checked"], 4) if agg["checked"] else None
        agg["correct_value_region_rate"] = (
            round(agg["correct_value_region_ok"] / agg["correct_value_checked"], 4)
            if agg["correct_value_checked"]
            else None
        )
        evidence[f] = agg
    rows = {
        k: sum(d["rows"][k] for d in ok)
        for k in ("truth_rows", "pred_rows", "rows_exact", "rows_paired", "pred_rows_matching_sub_items")
    }
    lat = sorted(d["latency_s"] for d in docs if "latency_s" in d)
    unscored: dict[str, int] = {}
    for d in ok:
        for f in d["unscored_returned"]:
            unscored[f] = unscored.get(f, 0) + 1
    known_empty = {
        f: sum(1 for d in ok if d["fields"][f]["truth_present"] == 0 and d["fields"][f]["leaves"])
        for f in SCALAR_FIELDS.values()
    }
    return {
        "documents": len(docs),
        "processed": len(ok),
        "failures": [{"file": d["file"], "error": d["error"]} for d in docs if d["status"] != "ok"],
        "overall": overall.metrics(),
        "per_field": per_field,
        "receipts_without_annotation": known_empty,
        "line_items": rows,
        "evidence": evidence,
        "evidence_skipped_documents": sum(1 for d in ok if "skipped" in d["evidence"]),
        "unscored_fields_returned": {f: unscored.get(f, 0) for f in NOT_ANNOTATED},
        "schema_valid_rate": round(sum(d["schema_valid"] for d in ok) / len(ok), 4) if ok else None,
        "exclusions": [{"file": d["file"], "notes": d["exclusions"]} for d in docs if d["exclusions"]],
        "latency_s": {
            "p50": round(statistics.median(lat), 3) if lat else None,
            "p95": round(lat[min(len(lat) - 1, int(0.95 * len(lat)))], 3) if lat else None,
            "mean": round(statistics.fmean(lat), 3) if lat else None,
        },
    }


def code_version() -> dict[str, Any]:
    def git(*a: str) -> str | None:
        try:
            return subprocess.run(
                ["git", *a], cwd=ROOT.parent, capture_output=True, text=True, check=True
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    status = git("status", "--porcelain", "--", "src")
    return {"commit": git("rev-parse", "HEAD"), "src_modified": bool(status) if status is not None else None}


def markdown(report: dict[str, Any]) -> str:
    a, env, cfg = report["results"], report["environment"], report["config"]
    lines = [
        f"# CORD v2 receipts, {cfg['split']} split ({cfg['label']})",
        "",
        f"Run {env['timestamp_utc']} · code {str(report['code']['commit'])[:12]}"
        f"{' (src modified)' if report['code']['src_modified'] else ''} · dataset {DATASET}@{REVISION[:12]} "
        f"({LICENSE}) · {a['documents']} receipts · {env['cpu']} ({env['logical_cpus']} logical CPUs), "
        f"Python {env['python']}, CPU only",
        "",
        "| Field | Annotated | Returned | Correct | Missing | Wrong | Returned, none annotated | Precision | Recall | F1 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for f, m in [*a["per_field"].items(), ("all scored fields", a["overall"])]:
        c = m["counts"]
        correct = c["pred_present"] - c["wrong"] - c["spurious"]
        lines.append(
            f"| {f} | {c['truth_present']} | {c['pred_present']} | {correct} | {c['missing']} | {c['wrong']} | "
            f"{c['spurious']} | {_pct(m['precision'])} | {_pct(m['recall'])} | {_pct(m['f1'])} |"
        )
    li = a["line_items"]
    lines += [
        "",
        f"Line items: {li['truth_rows']} annotated rows, {li['pred_rows']} returned, {li['rows_paired']} paired, "
        f"{li['rows_exact']} fully correct; {li['pred_rows_matching_sub_items']} returned rows matched an "
        "annotated sub-item (add-on) and were not scored.",
        f"Processing failures: {len(a['failures'])}. Latency per receipt p50 {a['latency_s']['p50']} s, "
        f"p95 {a['latency_s']['p95']} s. Peak memory {report['peak_rss_mb']} MB. "
        f"Schema-valid outputs: {_pct(a['schema_valid_rate'])}.",
        "",
        "| Evidence location | Checked | Correct page | Points at annotated region | Same, correct values only |",
        "|---|---|---|---|---|",
    ]
    for f, e in a["evidence"].items():
        if e["checked"]:
            lines.append(
                f"| {f} | {e['checked']} | {e['page_ok']} | {e['region_ok']} ({_pct(e['region_rate'])}) | "
                f"{e['correct_value_region_ok']}/{e['correct_value_checked']} "
                f"({_pct(e['correct_value_region_rate'])}) |"
            )
    lines += [
        "",
        "Not annotated in CORD v2, so not scored (receipts where a value was returned): "
        + ", ".join(f"{k} {v}" for k, v in a["unscored_fields_returned"].items())
        + ".",
        "",
    ]
    return "\n".join(lines)


def compare_runs(base_dir: Path, cand_dir: Path) -> str:
    """Markdown comparison of two runs on the same split, with per-receipt gains and regressions."""
    base = json.loads((base_dir / "summary.json").read_text(encoding="utf-8"))
    cand = json.loads((cand_dir / "summary.json").read_text(encoding="utf-8"))
    if base["config"]["split"] != cand["config"]["split"]:
        raise SystemExit("runs are on different splits")
    bdocs = {d["image_id"]: d for d in json.loads((base_dir / "documents.json").read_text(encoding="utf-8"))}
    cdocs = {d["image_id"]: d for d in json.loads((cand_dir / "documents.json").read_text(encoding="utf-8"))}
    lines = [
        f"## {cand['config']['split']} split: {base['config']['label']} "
        f"({str(base['code']['commit'])[:7]}) vs {cand['config']['label']} ({str(cand['code']['commit'])[:7]})",
        "",
        "| Field | Annotated | Correct (base → cand) | Returned, none annotated | F1 base | F1 cand | "
        "Receipts gained | Receipts regressed |",
        "|---|---|---|---|---|---|---|---|",
    ]

    def correct(m: dict) -> int:
        c = m["counts"]
        return c["pred_present"] - c["wrong"] - c["spurious"]

    for f in [*SCORED_FIELDS, "all scored fields"]:
        bm = base["results"]["overall"] if f == "all scored fields" else base["results"]["per_field"][f]
        cm = cand["results"]["overall"] if f == "all scored fields" else cand["results"]["per_field"][f]
        gained = regressed = 0
        for i in bdocs.keys() & cdocs.keys():
            if bdocs[i]["status"] != "ok" or cdocs[i]["status"] != "ok":
                continue
            fs = SCORED_FIELDS if f == "all scored fields" else [f]
            btp = sum(bdocs[i]["fields"][x]["tp"] for x in fs)
            ctp = sum(cdocs[i]["fields"][x]["tp"] for x in fs)
            bsp = sum(bdocs[i]["fields"][x]["spurious"] + bdocs[i]["fields"][x]["wrong"] for x in fs)
            csp = sum(cdocs[i]["fields"][x]["spurious"] + cdocs[i]["fields"][x]["wrong"] for x in fs)
            gained += ctp > btp
            regressed += ctp < btp or (ctp == btp and csp > bsp)
        lines.append(
            f"| {f} | {cm['counts']['truth_present']} | {correct(bm)} → {correct(cm)} | "
            f"{bm['counts']['spurious']} → {cm['counts']['spurious']} | {_pct(bm['f1'])} | {_pct(cm['f1'])} | "
            f"{gained} | {regressed} |"
        )
    bl, cl = base["results"]["line_items"], cand["results"]["line_items"]
    bt, ct = base["results"]["latency_s"], cand["results"]["latency_s"]
    lines += [
        "",
        f"Line items fully correct: {bl['rows_exact']} → {cl['rows_exact']} of {cl['truth_rows']} annotated rows "
        f"(returned {bl['pred_rows']} → {cl['pred_rows']}). Processing failures: "
        f"{len(base['results']['failures'])} → {len(cand['results']['failures'])}. Latency p50 {bt['p50']} → "
        f"{ct['p50']} s, p95 {bt['p95']} → {ct['p95']} s.",
        "",
        "A receipt *gained* when more of its annotated values are correct; it *regressed* when fewer are, or",
        "when as many are correct but more values are wrong or returned without an annotation.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=sorted(FILES), default="test")
    ap.add_argument("--label", default="baseline", help="name of this run, e.g. baseline or candidate")
    ap.add_argument("--limit", type=int, default=None, help="first N receipts by image id (development only)")
    ap.add_argument(
        "--data-dir", type=Path, default=None, help="cache root (default ~/.cache/persistora-extract)"
    )
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "cord-v2")
    ap.add_argument("--download-only", action="store_true")
    ap.add_argument(
        "--compare",
        nargs=2,
        metavar=("BASE", "CANDIDATE"),
        help="print a comparison of two finished runs, e.g. test-baseline test-candidate",
    )
    ap.add_argument("--verbose", "-v", action="store_true")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # reports use non-ASCII arrows and dots
    if args.compare:
        print(compare_runs(args.out / args.compare[0], args.out / args.compare[1]))
        return 0
    directory = data_dir(args.data_dir)
    download(args.split, directory, verbose=args.verbose)
    if args.download_only:
        print(directory / f"{args.split}.parquet")
        return 0
    raw = run(args.split, directory, limit=args.limit, verbose=args.verbose)
    report = {
        "config": {
            "split": args.split,
            "label": args.label,
            "limit": args.limit,
            "template": "receipt",
            "mode": "deterministic",
            "ocr": "auto (RapidOCR)",
        },
        "dataset": {
            "name": DATASET,
            "revision": REVISION,
            "file": FILES[args.split][0],
            "sha256": FILES[args.split][2],
            "license": LICENSE,
            "source": SOURCE,
        },
        "code": code_version(),
        "environment": environment(),
        "peak_rss_mb": raw["peak_rss_mb"],
        "wall_time_s": raw["wall_time_s"],
        "results": aggregate(raw["documents"]),
    }
    out = args.out / f"{args.split}-{args.label}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    (out / "documents.json").write_text(
        json.dumps(raw["documents"], indent=1, default=str) + "\n", encoding="utf-8"
    )
    md = markdown(report)
    (out / "summary.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
