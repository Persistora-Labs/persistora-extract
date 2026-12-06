"""Invoice benchmark: FATURA invoice images through the default local pipeline.

    uv run python -m benchmarks.fatura --split test --label baseline
    uv run python -m benchmarks.fatura --split dev --per-template 2 -v

Dataset: the FATURA dataset by Limam, Dhiaf and Kessentini (Zenodo record 10371464, CC BY
4.0): 10,000 invoice images generated from 50 layout templates, with a box, a text and a
class for each annotated element. The invoices are generated, not collected: names,
addresses, amounts and dates are synthetic. Results are therefore reported as third-party
synthetic invoices, separately from our own synthetic set (``benchmarks.run``) and from real
invoices. The archive is downloaded from Zenodo once, verified by MD5 and SHA-256, kept in a
local cache outside the repository and read in place; it is never committed.

Every invoice image goes through ``run_extraction`` with the built-in ``invoice`` template and
default settings: the call the API worker makes for an upload, with local OCR and the
deterministic engine. FATURA's annotations are used only for scoring.

Besides per-field accuracy, the report counts what a bookkeeper would not see: wrong values
whose field still passed validation (no failed rule, not invalid), with wrong totals counted
separately, and invoices where nothing was flagged but a value was wrong.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import statistics
import sys
import time
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from benchmarks.cord import _sha256, code_version
from benchmarks.run import Tally, _pct, environment, peak_rss_mb, values_equal

ROOT = Path(__file__).resolve().parent
RECORD = "https://zenodo.org/records/10371464"
DOI = "10.5281/zenodo.10371464"
URL = "https://zenodo.org/records/10371464/files/FATURA2.zip?download=1"
ARCHIVE = "FATURA2.zip"
SIZE = 690717658
MD5 = "4c9404462f22c5241eb1a290a02eb2a2"  # published on the Zenodo record
SHA256 = "984e3812b8b7c632e668a2dd92afab5ae44631face24efe53e543910e5fca474"
LICENSE = "CC BY 4.0"
CITATION = "Limam, M., Dhiaf, M., Kessentini, Y. (2023). FATURA Dataset. Zenodo. doi:10.5281/zenodo.10371464"
PREFIX = "invoices_dataset_final/"
# FATURA's own first evaluation strategy: per template, instances 0-149 train, 150-174 dev,
# 175-199 test (25 invoices per template in dev and test).
SPLITS = {"dev": "strat1_dev.csv", "test": "strat1_test.csv"}
PAGE_SIZE = (595, 841)  # annotation coordinates are PDF points, origin bottom-left

# Invoice template fields scored against FATURA classes.
FIELDS = [
    "invoice_number",  # NUMBER
    "invoice_date",  # DATE
    "due_date",  # DUE_DATE
    "vendor_name",  # SELLER_NAME
    "customer_name",  # first line of BUYER or BILL_TO
    "po_number",  # PO_NUMBER
    "currency",  # ISO code printed with the total (EUR, USD); "$" alone is not scored
    "subtotal",  # SUB_TOTAL
    "tax",  # TAX, or a single GST(n%) line
    "total_amount",  # TOTAL, or AMOUNT_DUE when there is no TOTAL
]
AMOUNT_FIELDS = ("subtotal", "tax", "total_amount")
REQUIRED = ("invoice_number", "total_amount")
# Template fields FATURA does not annotate: returned values are counted, not scored.
# Line items: FATURA marks the table with one box and no cells.
NOT_ANNOTATED = ["payment_terms", "line_items"]
FIELD_CLASSES = {
    "invoice_number": ["NUMBER"],
    "invoice_date": ["DATE"],
    "due_date": ["DUE_DATE"],
    "vendor_name": ["SELLER_NAME"],
    "customer_name": ["BUYER", "BILL_TO"],
    "po_number": ["PO_NUMBER"],
    "subtotal": ["SUB_TOTAL"],
    "tax": ["TAX"],
    "total_amount": ["TOTAL", "AMOUNT_DUE"],
}
# Evidence location: at least half of the returned evidence box lies inside the annotated
# element box (which holds the label and the value), padded by a few pixels for rounding.
MIN_INSIDE = 0.5
PAD = 3.0

UNSCORABLE = "__unscorable__"

# Layout groups. Engine changes are developed on the odd-numbered templates ("development"
# layouts, dev split only) and judged on the even-numbered ones ("held-out" layouts), whose
# invoices are not looked at while developing. Results are reported for both groups and in
# total, so a gain that only holds on the layouts that were studied is visible as such.
LAYOUT_GROUPS = ("development", "heldout")


def layout_group(template: int) -> str:
    return "development" if template % 2 == 1 else "heldout"


# --- data ------------------------------------------------------------------------------------


def data_dir(arg: Path | None) -> Path:
    base = arg or Path(os.environ.get("PERSISTORA_BENCH_DATA", Path.home() / ".cache" / "persistora-extract"))
    return base / "fatura" / RECORD.rsplit("/", 1)[-1]


def _md5(path: Path) -> str:
    h = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(directory: Path, *, verbose: bool = False) -> Path:
    """Download the archive from Zenodo (once) and verify its size, MD5 and SHA-256."""
    import httpx

    target = directory / ARCHIVE
    if target.exists() and target.stat().st_size == SIZE and _sha256(target) == SHA256:
        return target
    directory.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    if verbose:
        print(f"downloading {URL} ({SIZE / 1e6:.0f} MB)", file=sys.stderr)
    with httpx.stream("GET", URL, follow_redirects=True, timeout=300) as r:
        r.raise_for_status()
        with part.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    if part.stat().st_size != SIZE or _md5(part) != MD5 or _sha256(part) != SHA256:
        part.unlink()
        raise SystemExit("checksum mismatch for the FATURA archive; not used")
    part.replace(target)
    return target


@dataclass
class Sample:
    name: str  # e.g. Template12_Instance180
    template: int
    instance: int
    truth: dict[str, Any] = field(default_factory=dict)
    boxes: dict[str, list[tuple[float, float, float, float]]] = field(default_factory=dict)
    exclusions: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)  # discount, arithmetic, date order


_NAME = re.compile(r"^Template(\d+)_Instance(\d+)$")


def split_names(
    archive: zipfile.ZipFile, split: str, per_template: int | None, layouts: str = "all"
) -> list[str]:
    """Invoice names of one official split, ordered by template and instance."""
    text = archive.read(PREFIX + SPLITS[split]).decode("utf-8")
    names = [Path(row["img_path"]).stem for row in csv.DictReader(io.StringIO(text))]

    def key(n: str) -> tuple[int, int]:
        m = _NAME.match(n)
        return (int(m.group(1)), int(m.group(2))) if m else (10**6, 0)

    names.sort(key=key)
    if layouts != "all":
        names = [n for n in names if layout_group(key(n)[0]) == layouts]
    if per_template:
        taken: Counter[int] = Counter()
        kept = []
        for n in names:
            t = key(n)[0]
            if taken[t] < per_template:
                taken[t] += 1
                kept.append(n)
        names = kept
    return names


def load_sample(archive: zipfile.ZipFile, name: str) -> tuple[Sample, bytes]:
    ann = json.loads(archive.read(f"{PREFIX}Annotations/Original_Format/{name}.json"))
    m = _NAME.match(name)
    s = Sample(name=name, template=int(m.group(1)) if m else 0, instance=int(m.group(2)) if m else 0)
    s.truth, s.boxes, s.exclusions, s.extra = ground_truth(ann)
    return s, archive.read(f"{PREFIX}images/{name}.jpg")


# --- ground truth ----------------------------------------------------------------------------
# FATURA's annotated text includes the printed label ("TOTAL : 734.33 EUR"). These parsers
# are written for the annotation format only and share no code with the extraction engine.


def _text(ann: dict[str, Any], cls: str) -> str | None:
    v = ann.get(cls)
    if not isinstance(v, dict):
        return None
    t = (v.get("text") or "").strip()
    return t or None


def strip_label(text: str | None, labels: list[str]) -> str | None:
    """Remove a leading printed label ("Invoice number", "PO Number :") from annotated text."""
    if text is None:
        return None
    for label in labels:
        m = re.match(rf"\s*{label}\s*[:#]?\s*", text, flags=re.I)
        if m:
            rest = text[m.end() :].strip()
            return rest or None
    return None


def parse_date_truth(text: str | None) -> str | None:
    """'Date: 20-Mar-2008' -> '2008-03-20'."""
    if not text:
        return None
    m = re.search(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})", text)
    if not m:
        return None
    try:
        return (
            datetime.strptime(f"{m.group(1)}-{m.group(2).title()}-{m.group(3)}", "%d-%b-%Y")
            .date()
            .isoformat()
        )
    except ValueError:
        return None


def parse_amount_truth(text: str | None) -> float | None:
    """The amount in an annotated amount line: 'TAX:VAT (3.88%):  28.18 EUR' -> 28.18.

    Percentages in brackets are removed first; FATURA prints amounts with a dot for cents
    and no thousands separator.
    """
    if not text:
        return None
    s = re.sub(r"\([^)]*%\)", " ", text)
    nums = re.findall(r"\d+(?:\.\d+)?", s)
    return float(nums[-1]) if nums else None


def parse_currency_truth(text: str | None) -> str | None:
    """ISO code printed with an amount ('EUR', 'USD'); '$' alone returns '$'."""
    if not text:
        return None
    m = re.search(r"\b(EUR|USD)\b", text)
    if m:
        return m.group(1)
    return "$" if "$" in text else None


def customer_truth(text: str | None) -> str | None:
    """First line after the label: 'Bill to:Denise Perez\\n16424 ...' -> 'Denise Perez'."""
    rest = strip_label(text, ["bill to", "bill_to", "buyer"])
    if rest is None:
        return None
    lines = [ln.strip() for ln in rest.splitlines() if ln.strip()]
    return lines[0] if lines else None


def _flip(bbox: Any, height: float = PAGE_SIZE[1]) -> tuple[float, float, float, float] | None:
    """Annotation [[x, y], [x, y]] in PDF points (origin bottom-left) -> image (x0, y0, x1, y1)."""
    try:
        (xa, ya), (xb, yb) = bbox
    except (TypeError, ValueError):
        return None
    return (min(xa, xb), height - max(ya, yb), max(xa, xb), height - min(ya, yb))


def ground_truth(ann: dict[str, Any]) -> tuple[dict[str, Any], dict[str, list], list[str], dict[str, Any]]:
    """Map a FATURA annotation to invoice-template ground truth.

    Returns ``truth`` (``None`` = not annotated on this invoice, ``UNSCORABLE`` = annotated but
    not scorable, ``{"any_of": [...]}`` = either value counts), the element boxes per field,
    notes on exclusions, and extra facts used for the analysis (discount, whether the
    annotated amounts add up, whether the due date precedes the invoice date).
    """
    truth: dict[str, Any] = {}
    notes: list[str] = []

    number = _text(ann, "NUMBER")
    truth["invoice_number"] = strip_label(number, ["invoice number", "invoice id", "invoice #", "invoice"])
    if number and truth["invoice_number"] is None:
        truth["invoice_number"] = UNSCORABLE
        notes.append("invoice_number: annotated text has no known label; not scored")

    date = _text(ann, "DATE")
    if date and re.match(r"\s*due", date, flags=re.I):
        truth["invoice_date"] = UNSCORABLE  # the DATE box holds the due date: annotation error
        notes.append("invoice_date: the DATE annotation is a due date line; not scored")
    else:
        truth["invoice_date"] = parse_date_truth(date)
    truth["due_date"] = parse_date_truth(_text(ann, "DUE_DATE"))
    truth["vendor_name"] = _text(ann, "SELLER_NAME")
    truth["customer_name"] = customer_truth(_text(ann, "BUYER") or _text(ann, "BILL_TO"))
    truth["po_number"] = strip_label(_text(ann, "PO_NUMBER"), ["po number", "po"])

    truth["subtotal"] = parse_amount_truth(_text(ann, "SUB_TOTAL"))
    tax_text = _text(ann, "TAX")
    gst = sorted(k for k in ann if k.startswith("GST(") and isinstance(ann[k], dict))
    boxes: dict[str, list] = {}
    if tax_text:
        truth["tax"] = parse_amount_truth(tax_text)
    elif len(gst) == 1:
        truth["tax"] = parse_amount_truth(_text(ann, gst[0]))
        boxes["tax"] = [b for b in [_flip(ann[gst[0]].get("bbox"))] if b]
    elif gst:
        truth["tax"] = UNSCORABLE
        notes.append(f"tax: {len(gst)} GST lines and one tax field; not scored")
    else:
        truth["tax"] = None
    totals = [
        v for v in (parse_amount_truth(_text(ann, c)) for c in ("TOTAL", "AMOUNT_DUE")) if v is not None
    ]
    if len(set(totals)) > 1:
        truth["total_amount"] = {"any_of": totals}
        notes.append("total_amount: TOTAL and AMOUNT_DUE differ; either counts")
    else:
        truth["total_amount"] = totals[0] if totals else None

    currencies = {
        c for c in (parse_currency_truth(_text(ann, k)) for k in ("TOTAL", "AMOUNT_DUE", "SUB_TOTAL")) if c
    }
    if currencies - {"$"}:
        iso = sorted(currencies - {"$"})
        truth["currency"] = iso[0] if len(iso) == 1 else UNSCORABLE
    elif currencies:
        truth["currency"] = UNSCORABLE
        notes.append("currency: printed as '$' only (no ISO code); not scored")
    else:
        truth["currency"] = None

    for f, classes in FIELD_CLASSES.items():
        if f in boxes:
            continue
        found = [_flip(ann[c].get("bbox")) for c in classes if isinstance(ann.get(c), dict)]
        boxes[f] = [b for b in found if b]

    extra = {
        "discount": parse_amount_truth(_text(ann, "DISCOUNT")),
        "arithmetic": arithmetic(truth, parse_amount_truth(_text(ann, "DISCOUNT"))),
        "due_before_issue": (
            truth["due_date"] < truth["invoice_date"]
            if isinstance(truth.get("due_date"), str)
            and isinstance(truth.get("invoice_date"), str)
            and truth["invoice_date"] != UNSCORABLE
            else None
        ),
    }
    return truth, boxes, notes, extra


def arithmetic(truth: dict[str, Any], discount: float | None, tolerance: float = 0.02) -> str:
    """Whether the annotated amounts add up the way the invoice template's rule checks them."""
    sub, tax, total = truth.get("subtotal"), truth.get("tax"), truth.get("total_amount")
    if not isinstance(sub, float) or not isinstance(total, float):
        return "not_applicable"
    tax = tax if isinstance(tax, float) else 0.0
    if abs(sub + tax - total) <= tolerance:
        return "adds_up"
    if discount is not None and abs(sub + tax - discount - total) <= tolerance:
        return "adds_up_with_discount"
    return "does_not_add_up"


# --- scoring ---------------------------------------------------------------------------------


def _equal(pred: Any, truth: Any) -> bool:
    return values_equal(pred, truth, exact=False)


def outcome(pred: Any, truth: Any) -> str:
    """correct | wrong | missing | returned_not_annotated | not_annotated | not_scored."""
    if truth == UNSCORABLE:
        return "not_scored"
    pred = None if pred in ("", []) else pred
    if isinstance(truth, dict):
        truth = next((v for v in truth["any_of"] if _equal(pred, v)), truth["any_of"][0])
    if truth is None:
        return "returned_not_annotated" if pred is not None else "not_annotated"
    if pred is None:
        return "missing"
    return "correct" if _equal(pred, truth) else "wrong"


def _expected(truth: Any) -> Any:
    return truth["any_of"] if isinstance(truth, dict) else truth


def _inside(e: tuple, g: tuple) -> float:
    w = min(e[2], g[2] + PAD) - max(e[0], g[0] - PAD)
    h = min(e[3], g[3] + PAD) - max(e[1], g[1] - PAD)
    area = (e[2] - e[0]) * (e[3] - e[1])
    return max(w, 0.0) * max(h, 0.0) / area if area > 0 else 0.0


def evidence_inside(evidence_box: Any, element_boxes: list[tuple]) -> bool:
    """True if at least half of the evidence box lies inside one annotated element box."""
    if not evidence_box or len(evidence_box) != 4:
        return False
    e = tuple(float(v) for v in evidence_box)
    return any(_inside(e, g) >= MIN_INSIDE for g in element_boxes)


def score_document(result: dict[str, Any], sample: Sample, size_ok: bool) -> dict[str, Any]:
    """Outcome, validation status, quality level and the extractor's own review flag per
    scored field, plus evidence checks."""
    pred = result.get("data") or {}
    by_path = {f.get("path"): f for f in result.get("fields") or []}
    fields: dict[str, list] = {}
    mismatches: list[dict[str, Any]] = []
    evidence: dict[str, bool] = {}
    for name in FIELDS:
        tv, pv = sample.truth.get(name), pred.get(name)
        o = outcome(pv, tv)
        info = by_path.get(name) or {}
        status = (info.get("validation") or {}).get("status")
        level = (info.get("quality") or {}).get("level")
        fields[name] = [o, status, level, bool(info.get("review"))]
        ev = info.get("evidence") or {}
        if o in ("wrong", "missing", "returned_not_annotated"):
            mismatch = {"field": name, "expected": _expected(tv), "got": pv}
            if pv is not None and ev.get("text"):
                mismatch["source"] = str(ev["text"])[:120]  # the line the value was read from
            mismatches.append(mismatch)
        if size_ok and o in ("correct", "wrong") and sample.boxes.get(name):
            evidence[name] = ev.get("page") == 1 and evidence_inside(ev.get("bbox"), sample.boxes[name])
    total_info = by_path.get("total_amount") or {}
    total_rules = [
        s
        for s in (total_info.get("quality") or {}).get("signals") or []
        if s.startswith(("rule_passed:", "rule_failed:"))
    ]
    rules = (result.get("validation") or {}).get("rules") or []
    unscored = [f for f in NOT_ANNOTATED if pred.get(f) not in (None, "", [])]
    return {
        "fields": fields,
        "total_rules": total_rules,
        "rules_failed": [r["id"] for r in rules if r.get("status") == "failed"],
        "rules_passed": [r["id"] for r in rules if r.get("status") == "passed"],
        "mismatches": mismatches,
        "evidence": evidence,
        "unscored_returned": unscored,
        "line_items_returned": len(pred.get("line_items") or []),
    }


# --- run -------------------------------------------------------------------------------------


def _image_size(data: bytes) -> tuple[int, int]:
    from PIL import Image

    with Image.open(io.BytesIO(data)) as img:
        return img.size


_WORKER: dict[str, Any] = {}


def _init_worker(archive_path: str, parse_cache: str | None) -> None:
    """Per-process state: the open archive, settings and the invoice spec."""
    from persistora_extract.config import Settings
    from persistora_extract.pipeline import ExtractionSpec

    _WORKER.update(
        archive=zipfile.ZipFile(archive_path),
        settings=Settings(_env_file=None),  # defaults: local only, RapidOCR, deterministic
        spec=ExtractionSpec.build(template="invoice"),
        cache=Path(parse_cache) if parse_cache else None,
    )


def _extract(name: str, image: bytes) -> dict[str, Any]:
    """``run_extraction`` on the image, or the same steps on a cached parse (development only)."""
    from persistora_extract.models import ParsedDocument
    from persistora_extract.pipeline import extract_parsed, parse_document, run_extraction

    settings, spec, cache = _WORKER["settings"], _WORKER["spec"], _WORKER["cache"]
    if cache is None:
        return run_extraction(image, f"{name}.jpg", spec, settings)
    path = cache / f"{name}.json"
    sha = hashlib.sha256(image).hexdigest()
    doc = None
    if path.exists():
        stored = json.loads(path.read_text(encoding="utf-8"))
        if stored.get("sha256") == sha:
            doc = ParsedDocument.model_validate(stored["document"])
    if doc is None:
        doc = parse_document(image, f"{name}.jpg", settings, ocr=spec.ocr, max_pages=spec.max_pages)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"sha256": sha, "document": doc.model_dump(mode="json")}), encoding="utf-8"
        )
    return extract_parsed(doc, spec, settings)


def _process(name: str) -> dict[str, Any]:
    sample, image = load_sample(_WORKER["archive"], name)
    size = _image_size(image)
    size_ok = size == PAGE_SIZE
    row: dict[str, Any] = {
        "file": name,
        "template": sample.template,
        "instance": sample.instance,
        "layouts": layout_group(sample.template),
    }
    if sample.exclusions:
        row["exclusions"] = sample.exclusions
    row.update(
        arithmetic=sample.extra["arithmetic"],
        due_before_issue=sample.extra["due_before_issue"],
        discount=sample.extra["discount"] is not None,
    )
    if not size_ok:
        row["image_size"] = list(size)
    t0 = time.perf_counter()
    try:
        result = _extract(name, image)
    except Exception as exc:  # any failure is a processing failure, not a crash of the run
        row.update(
            status="error",
            error=f"{type(exc).__name__}: {getattr(exc, 'code', '')} {exc}"[:300],
            latency_s=round(time.perf_counter() - t0, 3),
        )
        return row
    row["latency_s"] = round(time.perf_counter() - t0, 3)
    row.update(
        status="ok",
        ocr_used=result["document"]["ocr_used"],
        schema_valid=result["validation"]["schema_valid"],
        **score_document(result, sample, size_ok),
    )
    return row


def _process_with_peak(name: str) -> tuple[dict[str, Any], float]:
    return _process(name), peak_rss_mb()


def run(
    split: str,
    archive_path: Path,
    *,
    per_template: int | None,
    verbose: bool,
    layouts: str = "all",
    workers: int = 1,
    parse_cache: Path | None = None,
) -> dict[str, Any]:
    docs: list[dict[str, Any]] = []
    started = time.perf_counter()
    with zipfile.ZipFile(archive_path) as archive:
        names = split_names(archive, split, per_template, layouts)

    def report(row: dict[str, Any]) -> None:
        if verbose:
            wrong = sum(1 for v in row.get("fields", {}).values() if v[0] == "wrong")
            print(f"  {row['file']:<26} {row['latency_s']:>6.2f}s  wrong={wrong}", file=sys.stderr)

    peak = 0.0
    if workers <= 1:
        _init_worker(str(archive_path), str(parse_cache) if parse_cache else None)
        for name in names:
            docs.append(_process(name))
            report(docs[-1])
        peak = peak_rss_mb()
    else:
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(
            max_workers=workers,
            initializer=_init_worker,
            initargs=(str(archive_path), str(parse_cache) if parse_cache else None),
        ) as pool:
            for row, rss in pool.map(_process_with_peak, names, chunksize=4):
                docs.append(row)
                peak = max(peak, rss)
                report(row)
    return {
        "wall_time_s": round(time.perf_counter() - started, 2),
        "peak_rss_mb": peak,
        "documents": docs,
    }


# --- aggregation -----------------------------------------------------------------------------


def _tally(outcomes: list[str]) -> Tally:
    """Build the shared Tally from per-invoice outcomes (normalised comparison)."""
    t = Tally()
    for o in outcomes:
        if o == "not_scored":
            continue
        t.leaves += 1
        t.truth_present += o in ("correct", "wrong", "missing")
        t.pred_present += o in ("correct", "wrong", "returned_not_annotated")
        t.tp += o == "correct"
        t.wrong += o == "wrong"
        t.missing += o == "missing"
        t.spurious += o == "returned_not_annotated"
        t.correct_norm += o in ("correct", "not_annotated")
    t.correct_exact = t.correct_norm  # this benchmark compares after normalisation only
    return t


def _metrics(t: Tally) -> dict[str, Any]:
    m = t.metrics()
    m.pop("exact_accuracy", None)
    m["counts"]["correct"] = t.tp
    return m


def _rate(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


def is_flagged(v: list) -> bool:
    """[outcome, validation status, quality level, review flag]: raised as an issue on review."""
    return v[1] in ("rule_failed", "invalid") or (len(v) > 3 and bool(v[3]))


def field_metrics(docs: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Per-field metrics and the overall metrics of the processed invoices in ``docs``."""
    ok = [d for d in docs if d["status"] == "ok"]
    per_field, overall = {}, Tally()
    for f in FIELDS:
        t = _tally([d["fields"][f][0] for d in ok])
        overall.merge(t)
        per_field[f] = _metrics(t)
    return per_field, _metrics(overall)


def aggregate(docs: list[dict[str, Any]]) -> dict[str, Any]:
    ok = [d for d in docs if d["status"] == "ok"]
    per_field, overall_metrics = field_metrics(docs)
    by_layouts = {}
    for group in LAYOUT_GROUPS:
        rows = [d for d in docs if layout_group(d["template"]) == group]
        if rows:
            g_fields, g_overall = field_metrics(rows)
            by_layouts[group] = {"invoices": len(rows), "overall": g_overall, "per_field": g_fields}

    # Wrong values and how they were flagged.
    wrong_flags = {}
    for f in FIELDS:
        wrong = [d["fields"][f] for d in ok if d["fields"][f][0] in ("wrong", "returned_not_annotated")]
        wrong_only = [w for w in wrong if w[0] == "wrong"]
        correct = [d["fields"][f] for d in ok if d["fields"][f][0] == "correct"]
        wrong_flags[f] = {
            "wrong": len(wrong_only),
            "wrong_passed_validation": sum(1 for w in wrong_only if w[1] == "valid"),
            "wrong_passed_validation_high_quality": sum(
                1 for w in wrong_only if w[1] == "valid" and w[2] == "high"
            ),
            # Wrong or spurious values that the review screen raises as an issue: a failed
            # rule, an invalid value, or the extractor's own review flag.
            "wrong_or_spurious": len(wrong),
            "wrong_or_spurious_flagged": sum(1 for w in wrong if is_flagged(w)),
            "wrong_or_spurious_review_flag": sum(1 for w in wrong if len(w) > 3 and w[3]),
            "correct": len(correct),
            "correct_flagged": sum(1 for c in correct if c[1] not in ("valid", None)),
            "correct_review_flag": sum(1 for c in correct if len(c) > 3 and c[3]),
        }

    def total_where(*outcomes: str) -> list[dict]:
        return [d for d in ok if d["fields"]["total_amount"][0] in outcomes]

    wrong_totals = total_where("wrong")
    totals = {
        "annotated": len(total_where("correct", "wrong", "missing")),
        "correct": len(total_where("correct")),
        "wrong": len(wrong_totals),
        "missing": len(total_where("missing")),
        "wrong_passed_validation": sum(1 for d in wrong_totals if d["fields"]["total_amount"][1] == "valid"),
        "wrong_confirmed_by_a_passed_rule": sum(
            1 for d in wrong_totals if any(s.startswith("rule_passed:") for s in d["total_rules"])
        ),
        "wrong_flagged_by_a_failed_rule": sum(
            1 for d in wrong_totals if any(s.startswith("rule_failed:") for s in d["total_rules"])
        ),
        "correct_flagged_by_a_failed_rule": sum(
            1 for d in total_where("correct") if any(s.startswith("rule_failed:") for s in d["total_rules"])
        ),
        "wrong_total_examples": [
            {"file": d["file"], **next(m for m in d["mismatches"] if m["field"] == "total_amount")}
            for d in wrong_totals[:10]
        ],
    }

    def flagged(d: dict) -> bool:
        missing_required = any(
            d["fields"][f][0] == "missing" or d["fields"][f][1] == "missing_required" for f in REQUIRED
        )
        return bool(d["rules_failed"]) or not d["schema_valid"] or missing_required

    unflagged = [d for d in ok if not flagged(d)]
    silent = [d for d in unflagged if any(v[0] == "wrong" for v in d["fields"].values())]
    silent_amount = [d for d in unflagged if any(d["fields"][f][0] == "wrong" for f in AMOUNT_FIELDS)]
    all_correct = [
        d for d in ok if all(v[0] in ("correct", "not_annotated", "not_scored") for v in d["fields"].values())
    ]
    invoices = {
        "processed": len(ok),
        "all_scored_fields_correct": len(all_correct),
        "nothing_flagged": len(unflagged),
        "nothing_flagged_but_a_value_wrong": len(silent),
        "nothing_flagged_but_an_amount_wrong": len(silent_amount),
        "nothing_flagged_but_a_value_wrong_examples": [d["file"] for d in silent[:10]],
    }

    by_template: dict[int, dict[str, Any]] = {}
    for t in sorted({d["template"] for d in ok}):
        rows = [d for d in ok if d["template"] == t]
        tt = Tally()
        for f in FIELDS:
            tt.merge(_tally([d["fields"][f][0] for d in rows]))
        m = tt.metrics()
        by_template[t] = {
            "invoices": len(rows),
            "f1": m["f1"],
            "precision": m["precision"],
            "recall": m["recall"],
        }
    f1s = [v["f1"] for v in by_template.values() if v["f1"] is not None]
    ranked = sorted(((t, v["f1"]) for t, v in by_template.items()), key=lambda x: (x[1] is None, x[1]))
    template_spread = {
        "templates": len(by_template),
        "f1_at_least_90": sum(1 for v in f1s if v >= 0.9),
        "f1_70_to_90": sum(1 for v in f1s if 0.7 <= v < 0.9),
        "f1_50_to_70": sum(1 for v in f1s if 0.5 <= v < 0.7),
        "f1_below_50": sum(1 for v in f1s if v < 0.5),
        "median_f1": round(statistics.median(f1s), 4) if f1s else None,
        "worst": ranked[:5],
    }

    evidence = {}
    for f in FIELDS:
        checked = [d["evidence"][f] for d in ok if f in d["evidence"]]
        correct_checked = [
            d["evidence"][f] for d in ok if f in d["evidence"] and d["fields"][f][0] == "correct"
        ]
        evidence[f] = {
            "checked": len(checked),
            "inside_annotated_element": sum(checked),
            "rate": _rate(sum(checked), len(checked)),
            "correct_values_checked": len(correct_checked),
            "correct_values_inside": sum(correct_checked),
        }

    lat = sorted(d["latency_s"] for d in docs if "latency_s" in d)
    data_facts = {
        "arithmetic": dict(Counter(d["arithmetic"] for d in docs)),
        "due_date_before_invoice_date": sum(1 for d in docs if d.get("due_before_issue")),
        "with_discount": sum(1 for d in docs if d.get("discount")),
        "exclusions": dict(Counter(note.split(";")[0] for d in docs for note in d.get("exclusions", []))),
    }
    return {
        "documents": len(docs),
        "processed": len(ok),
        "failures": [{"file": d["file"], "error": d["error"]} for d in docs if d["status"] != "ok"],
        "overall": overall_metrics,
        "per_field": per_field,
        "by_layouts": by_layouts,
        "wrong_values": wrong_flags,
        "totals": totals,
        "invoices": invoices,
        "by_template": by_template,
        "template_spread": template_spread,
        "evidence": evidence,
        "evidence_skipped_documents": sum(1 for d in ok if "image_size" in d),
        "unscored_fields_returned": {
            "payment_terms": sum(1 for d in ok if "payment_terms" in d["unscored_returned"]),
            "line_items": sum(1 for d in ok if d["line_items_returned"]),
        },
        "schema_valid_rate": _rate(sum(d["schema_valid"] for d in ok), len(ok)),
        "dataset_facts": data_facts,
        "latency_s": {
            "p50": round(statistics.median(lat), 3) if lat else None,
            "p95": round(lat[min(len(lat) - 1, int(0.95 * len(lat)))], 3) if lat else None,
            "mean": round(statistics.fmean(lat), 3) if lat else None,
        },
    }


# --- report ----------------------------------------------------------------------------------


def markdown(report: dict[str, Any]) -> str:
    a, env, cfg = report["results"], report["environment"], report["config"]
    n_tpl = a["template_spread"]["templates"]
    lines = [
        f"# FATURA invoices (third-party synthetic), {cfg['split']} split ({cfg['label']})",
        "",
        f"Run {env['timestamp_utc']} · code {str(report['code']['commit'])[:12]}"
        f"{' (src modified)' if report['code']['src_modified'] else ''} · FATURA ({LICENSE}, doi:{DOI}) · "
        f"{a['documents']} invoices from {n_tpl} layout templates · {env['cpu']} ({env['logical_cpus']} logical "
        f"CPUs), Python {env['python']}, CPU only",
        "",
        "| Field | Annotated | Returned | Correct | Missing | Wrong | Wrong, passed validation | "
        "Returned, none annotated | Precision | Recall | F1 |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for f, m in [*a["per_field"].items(), ("all scored fields", a["overall"])]:
        c = m["counts"]
        if f == "all scored fields":
            passed = sum(w["wrong_passed_validation"] for w in a["wrong_values"].values())
        else:
            passed = a["wrong_values"][f]["wrong_passed_validation"]
        lines.append(
            f"| {f} | {c['truth_present']} | {c['pred_present']} | {c['correct']} | {c['missing']} | {c['wrong']} | "
            f"{passed} | {c['spurious']} | {_pct(m['precision'])} | {_pct(m['recall'])} | {_pct(m['f1'])} |"
        )
    t, inv, sp = a["totals"], a["invoices"], a["template_spread"]
    groups = a.get("by_layouts") or {}
    if groups:
        lines += [
            "",
            "| Layouts | Invoices | Precision | Recall | F1 | Wrong | Missing | Returned, none annotated |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for g, v in groups.items():
            m, c = v["overall"], v["overall"]["counts"]
            lines.append(
                f"| {g} | {v['invoices']} | {_pct(m['precision'])} | {_pct(m['recall'])} | {_pct(m['f1'])} | "
                f"{c['wrong']} | {c['missing']} | {c['spurious']} |"
            )
    lines += [
        "",
        "| Field | Wrong or spurious | Raised for review (rule, invalid or review flag) | Review flag | "
        "Correct values with a review flag |",
        "|---|---|---|---|---|",
    ]
    for f, w in a["wrong_values"].items():
        if "wrong_or_spurious" in w:
            lines.append(
                f"| {f} | {w['wrong_or_spurious']} | {w['wrong_or_spurious_flagged']} | "
                f"{w['wrong_or_spurious_review_flag']} | {w['correct_review_flag']} of {w['correct']} |"
            )
    lines += [
        "",
        f"Totals: {t['annotated']} annotated, {t['correct']} correct, {t['wrong']} wrong, {t['missing']} missing. "
        f"Of the wrong totals, {t['wrong_passed_validation']} passed validation, "
        f"{t['wrong_confirmed_by_a_passed_rule']} with a passed rule confirming them, and "
        f"{t['wrong_flagged_by_a_failed_rule']} were flagged by a failed rule. "
        f"Correct totals flagged by a failed rule: {t['correct_flagged_by_a_failed_rule']}.",
        "",
        f"Invoices: {inv['all_scored_fields_correct']} of {inv['processed']} with every scored field correct; "
        f"{inv['nothing_flagged']} with nothing flagged (no failed rule, required fields present), of which "
        f"{inv['nothing_flagged_but_a_value_wrong']} still had a wrong value "
        f"({inv['nothing_flagged_but_an_amount_wrong']} a wrong amount).",
        "",
        f"Layouts: of {sp['templates']} templates, F1 ≥ 90% on {sp['f1_at_least_90']}, 70–90% on "
        f"{sp['f1_70_to_90']}, 50–70% on {sp['f1_50_to_70']}, below 50% on {sp['f1_below_50']} "
        f"(median {_pct(sp['median_f1'])}).",
        "",
        f"Processing failures: {len(a['failures'])}. Latency per invoice p50 {a['latency_s']['p50']} s, "
        f"p95 {a['latency_s']['p95']} s. Peak memory {report['peak_rss_mb']} MB. "
        f"Schema-valid outputs: {_pct(a['schema_valid_rate'])}.",
        "",
        "| Evidence location | Checked | Inside the annotated element | Same, correct values only |",
        "|---|---|---|---|",
    ]
    for f, e in a["evidence"].items():
        if e["checked"]:
            lines.append(
                f"| {f} | {e['checked']} | {e['inside_annotated_element']} ({_pct(e['rate'])}) | "
                f"{e['correct_values_inside']}/{e['correct_values_checked']} |"
            )
    facts = a["dataset_facts"]
    lines += [
        "",
        "Not annotated in FATURA, so not scored (invoices where a value was returned): "
        + ", ".join(f"{k} {v}" for k, v in a["unscored_fields_returned"].items())
        + ".",
        f"Annotated amounts (subtotal + tax = total): {facts['arithmetic']}. Due date before invoice date: "
        f"{facts['due_date_before_invoice_date']} invoices. Exclusions: {facts['exclusions'] or 'none'}.",
        "",
    ]
    return "\n".join(lines)


def _load_docs(directory: Path) -> list[dict[str, Any]]:
    return json.loads((directory / "documents.json").read_text(encoding="utf-8"))


def _arrow(a: Any, b: Any, pct: bool = False) -> str:
    fa, fb = (_pct(a), _pct(b)) if pct else (str(a), str(b))
    return fa if fa == fb else f"{fa} → **{fb}**"


def compare_runs(base_dir: Path, cand_dir: Path) -> str:
    """Markdown comparison of two runs on the same invoices: per field, per layout group, and
    the invoices where a field went from correct to not correct (regressions) or back."""
    base_docs = {d["file"]: d for d in _load_docs(base_dir) if d["status"] == "ok"}
    cand_docs = {d["file"]: d for d in _load_docs(cand_dir) if d["status"] == "ok"}
    common = sorted(set(base_docs) & set(cand_docs))
    lines = [
        f"# FATURA comparison: {base_dir.name} → {cand_dir.name}",
        "",
        f"{len(common)} invoices processed in both runs "
        f"({len(base_docs) - len(common)} only in the base, {len(cand_docs) - len(common)} only in the candidate).",
    ]
    for group in ("all", *LAYOUT_GROUPS):
        names = [n for n in common if group == "all" or layout_group(base_docs[n]["template"]) == group]
        if not names:
            continue
        bf, bo = field_metrics([base_docs[n] for n in names])
        cf, co = field_metrics([cand_docs[n] for n in names])
        lines += [
            "",
            f"## {group} layouts, {len(names)} invoices"
            if group != "all"
            else f"## all layouts, {len(names)} invoices",
            "",
            "| Field | Precision | Recall | F1 | Wrong | Missing | Returned, none annotated |",
            "|---|---|---|---|---|---|---|",
        ]
        for f, b, c in [*((f, bf[f], cf[f]) for f in FIELDS), ("all scored fields", bo, co)]:
            bc, cc = b["counts"], c["counts"]
            lines.append(
                f"| {f} | {_arrow(b['precision'], c['precision'], True)} | {_arrow(b['recall'], c['recall'], True)} | "
                f"{_arrow(b['f1'], c['f1'], True)} | {_arrow(bc['wrong'], cc['wrong'])} | "
                f"{_arrow(bc['missing'], cc['missing'])} | {_arrow(bc['spurious'], cc['spurious'])} |"
            )
    good = ("correct", "not_annotated", "not_scored")
    lines += [
        "",
        "## Per invoice: fields that changed outcome",
        "",
        "| Field | Fixed (now correct or correctly empty) | Regressed (was correct or correctly empty) |",
        "|---|---|---|",
    ]
    examples: list[str] = []
    for f in FIELDS:
        fixed = [
            n
            for n in common
            if base_docs[n]["fields"][f][0] not in good and cand_docs[n]["fields"][f][0] in good
        ]
        regressed = [
            n
            for n in common
            if base_docs[n]["fields"][f][0] in good and cand_docs[n]["fields"][f][0] not in good
        ]
        lines.append(f"| {f} | {len(fixed)} | {len(regressed)} |")
        for n in regressed[:5]:
            m = next((m for m in cand_docs[n]["mismatches"] if m["field"] == f), {})
            examples.append(f"- {n} `{f}`: expected {m.get('expected')!r}, got {m.get('got')!r}")
    if examples:
        lines += ["", "Regression examples (up to five per field):", "", *examples]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=sorted(SPLITS), default="test")
    ap.add_argument("--label", default="baseline", help="name of this run, e.g. baseline or candidate")
    ap.add_argument(
        "--per-template", type=int, default=None, help="first N invoices of each template (default: all 25)"
    )
    ap.add_argument(
        "--layouts",
        choices=["all", *LAYOUT_GROUPS],
        default="all",
        help="development = odd-numbered templates, heldout = even-numbered (default: all 50)",
    )
    ap.add_argument("--workers", type=int, default=1, help="parallel processes (default 1: sequential)")
    ap.add_argument(
        "--parse-cache",
        type=Path,
        default=None,
        help="development only: keep each parsed (OCR) page here and reuse it, so a run measures "
        "extraction changes without OCR. Latency is then not end to end.",
    )
    ap.add_argument(
        "--data-dir", type=Path, default=None, help="cache root (default ~/.cache/persistora-extract)"
    )
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "fatura")
    ap.add_argument("--download-only", action="store_true")
    ap.add_argument(
        "--compare",
        nargs=2,
        metavar=("BASE", "CANDIDATE"),
        help="print a comparison of two finished runs in --out, e.g. test-baseline test-candidate",
    )
    ap.add_argument("--verbose", "-v", action="store_true")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # reports use non-ASCII symbols
    if args.compare:
        print(compare_runs(args.out / args.compare[0], args.out / args.compare[1]))
        return 0
    archive = download(data_dir(args.data_dir), verbose=args.verbose)
    if args.download_only:
        print(archive)
        return 0
    raw = run(
        args.split,
        archive,
        per_template=args.per_template,
        verbose=args.verbose,
        layouts=args.layouts,
        workers=args.workers,
        parse_cache=args.parse_cache,
    )
    report = {
        "config": {
            "split": args.split,
            "split_file": SPLITS[args.split],
            "label": args.label,
            "per_template": args.per_template,
            "layouts": args.layouts,
            "workers": args.workers,
            "parse_cache": bool(args.parse_cache),
            "images": "white background (images/); colored_images/ not evaluated",
            "template": "invoice",
            "mode": "deterministic",
            "ocr": "auto (RapidOCR)",
        },
        "dataset": {
            "name": "FATURA",
            "record": RECORD,
            "doi": DOI,
            "file": ARCHIVE,
            "md5": MD5,
            "sha256": SHA256,
            "license": LICENSE,
            "citation": CITATION,
            "kind": "third-party synthetic (generated invoices)",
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
    # One invoice per line keeps the file small and diffs readable.
    body = ",\n".join(json.dumps(d, default=str, ensure_ascii=False) for d in raw["documents"])
    (out / "documents.json").write_text(f"[\n{body}\n]\n", encoding="utf-8")
    md = markdown(report)
    (out / "summary.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
