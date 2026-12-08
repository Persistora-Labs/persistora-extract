"""Private pilot benchmark: a customer's own invoices, scored against the values they confirm.

    python -m benchmarks.pilot --docs D:/pilot/acme-nov --truth D:/pilot/acme-nov-truth.csv \\
        --out D:/pilot/results/acme-nov --label "Acme, November 2026"
    python -m benchmarks.pilot ... --approved D:/pilot/acme-nov-approved.csv --timings D:/pilot/timings.csv

Everything stays on this machine. Each file in ``--docs`` goes through ``run_extraction`` with
the built-in ``invoice`` template, deterministic mode and ``local_only`` on: the call the API
worker makes for an upload, with no AI provider and no network. The documents, the truth file
and the results are the customer's: the results directory must be outside any git work tree
(the runner refuses otherwise), and so must the documents, unless ``--fictional-docs`` says
they are made-up test files.

Inputs
------
``--truth``: the values a bookkeeper confirmed for each invoice, as CSV or JSON.

- CSV: a ``file`` column with the file name, and one column per scored field, by its name:
  vendor_name, invoice_number, invoice_date, due_date, currency, subtotal, tax, total_amount.
  A field whose column is absent is not scored. An empty cell means the value is not printed
  on that invoice: an extracted value there counts as spurious. Dates as YYYY-MM-DD, amounts
  as plain numbers (1184.64, no thousands separator).
- JSON: a list of objects with the same keys, or ``{"invoices": [...]}``. ``supplier`` is
  accepted for vendor_name; other keys are ignored.

``--approved`` (optional): a batch's approved CSV (docs/exports/APPROVED_INVOICES_CSV.md),
exported after the pilot batch was reviewed. Gives the correction rate (invoices where a
reviewer changed at least one value) and checks the approved values against the truth.

``--timings`` (optional): times a reviewer measured, CSV with ``file``, ``manual_seconds``
(typing the invoice in by hand) and ``assisted_seconds`` (reviewing it in Persistora Extract).
Either may be empty; other columns (reviewer, notes) are ignored. The runner never times review
itself and never estimates a saving: it reports only what was measured, and how many invoices
each figure rests on. ``--timesheet PATH`` writes a blank sheet with one row per document in
``--docs`` for the reviewer to fill in, and exits:

    python -m benchmarks.pilot --docs D:/pilot/acme-nov --timesheet D:/pilot/acme-nov-timings.csv

Outputs, in ``--out``: ``results.json`` (per invoice: outcome per field, the expected and the
extracted value, validation status) and ``REPORT.md`` (aggregates). Both contain the
customer's values or file names: share them only with the customer's permission.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from benchmarks.run import Tally, _pct, values_equal

FIELDS = [
    "vendor_name",
    "invoice_number",
    "invoice_date",
    "due_date",
    "currency",
    "subtotal",
    "tax",
    "total_amount",
]
# The values a bookkeeper must not get wrong: reported as exact-match rates on their own.
KEY_FIELDS = ["vendor_name", "invoice_number", "currency", "tax", "total_amount"]
AMOUNTS = ("subtotal", "tax", "total_amount")
DATES = ("invoice_date", "due_date")
ALIASES = {"supplier": "vendor_name", "supplier_name": "vendor_name", "tax_amount": "tax"}
APPROVED_FIELDS = ["vendor_name", "invoice_number", "invoice_date", "subtotal", "tax", "total_amount"]
SKIP_NAMES = {".ds_store", "thumbs.db", "desktop.ini"}

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")


class PilotError(SystemExit):
    """A problem with the inputs: stops the run with a message, before anything is written."""

    def __init__(self, message: str) -> None:
        super().__init__(f"pilot: {message}")


# --- where things may live ------------------------------------------------------------------


def git_work_tree(path: Path) -> Path | None:
    """The git work tree ``path`` is in, or None. Looks for a ``.git`` entry upwards."""
    p = path.resolve()
    for d in (p, *p.parents):
        if (d / ".git").exists():
            return d
    return None


def check_locations(docs: Path, out: Path, *, fictional_docs: bool) -> None:
    tree = git_work_tree(out)
    if tree is not None:
        raise PilotError(
            f"the results directory {out} is inside the git work tree {tree}. Pilot results hold a "
            "customer's values: write them outside any repository."
        )
    tree = git_work_tree(docs)
    if tree is not None and not fictional_docs:
        raise PilotError(
            f"the documents folder {docs} is inside the git work tree {tree}. Keep customer documents "
            "outside any repository; pass --fictional-docs only for made-up test invoices."
        )


# --- inputs ---------------------------------------------------------------------------------


def _parse_value(field: str, raw: Any, where: str) -> Any:
    if raw is None:
        return None
    if isinstance(raw, str):
        raw = raw.strip()
        if raw == "":
            return None
    if field in AMOUNTS:
        if isinstance(raw, bool):
            raise PilotError(f"{where}: {field} must be a number")
        if isinstance(raw, int | float):
            return float(raw)
        if not _NUMBER.match(str(raw)):
            raise PilotError(f"{where}: {field} {raw!r} is not a plain number such as 1184.64")
        return float(raw)
    text = str(raw)
    if field in DATES and not _DATE.match(text):
        raise PilotError(f"{where}: {field} {text!r} is not a date as YYYY-MM-DD")
    if field == "currency":
        return text.upper()
    return text


def _record(raw: dict[str, Any], where: str) -> tuple[str, dict[str, Any]]:
    row = {ALIASES.get(k.strip(), k.strip()): v for k, v in raw.items() if isinstance(k, str)}
    name = str(row.get("file") or "").strip()
    if not name:
        raise PilotError(f"{where}: no file name (column or key 'file')")
    values = {f: _parse_value(f, row[f], f"{where} ({name})") for f in FIELDS if f in row}
    return name, values


def load_truth(path: Path) -> dict[str, dict[str, Any]]:
    """{file name: {field: confirmed value or None}}; only the fields the file has are scored."""
    if not path.is_file():
        raise PilotError(f"truth file {path} not found")
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        records = data.get("invoices") if isinstance(data, dict) else data
        if not isinstance(records, list):
            raise PilotError(f"{path}: expected a list of invoices or {{'invoices': [...]}}")
        rows = [(r, f"{path.name} #{i + 1}") for i, r in enumerate(records) if isinstance(r, dict)]
    else:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            rows = [(r, f"{path.name} line {i + 2}") for i, r in enumerate(reader)]
    truth: dict[str, dict[str, Any]] = {}
    for raw, where in rows:
        name, values = _record(raw, where)
        if name in truth:
            raise PilotError(f"{where}: {name} appears twice in the truth file")
        if not values:
            raise PilotError(f"{where}: no scored field ({', '.join(FIELDS)})")
        truth[name] = values
    if not truth:
        raise PilotError(f"{path}: no invoices")
    return truth


def _seconds(raw: str | None, where: str) -> float | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        v = float(raw)
    except ValueError:
        raise PilotError(f"{where}: {raw!r} is not a number of seconds") from None
    if v <= 0:
        raise PilotError(f"{where}: seconds must be more than 0")
    return v


def load_timings(path: Path) -> dict[str, dict[str, float | None]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        out: dict[str, dict[str, float | None]] = {}
        for i, row in enumerate(csv.DictReader(f)):
            where = f"{path.name} line {i + 2}"
            name = (row.get("file") or "").strip()
            if not name:
                raise PilotError(f"{where}: no file name")
            out[name] = {
                "manual": _seconds(row.get("manual_seconds"), where),
                "assisted": _seconds(row.get("assisted_seconds"), where),
            }
    return out


def load_approved(path: Path) -> dict[str, dict[str, Any]]:
    """{document: {approved values, corrected: [fields]}} from a batch's approved CSV."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = {"document", "corrected_fields"} - set(reader.fieldnames or [])
        if missing:
            raise PilotError(f"{path}: not an approved CSV (no {', '.join(sorted(missing))} column)")
        out: dict[str, dict[str, Any]] = {}
        for i, row in enumerate(reader):
            where = f"{path.name} line {i + 2}"
            values = {
                f: _parse_value(f, row.get(f), where)
                for f in APPROVED_FIELDS
                if f in (reader.fieldnames or [])
            }
            out[row["document"]] = {"values": values, "corrected": (row["corrected_fields"] or "").split()}
    return out


def documents(folder: Path) -> list[Path]:
    if not folder.is_dir():
        raise PilotError(f"documents folder {folder} not found")
    return sorted(
        (p for p in folder.rglob("*") if p.is_file() and p.name.lower() not in SKIP_NAMES),
        key=lambda p: p.relative_to(folder).as_posix(),
    )


# --- extraction and scoring -----------------------------------------------------------------


def exact(pred: Any, truth: Any) -> bool:
    """Character for character (amounts as numbers); both empty counts as a match."""
    pred = None if pred in ("", []) else pred
    return values_equal(pred, truth, exact=True)


def outcome(pred: Any, truth: Any) -> str:
    """correct | wrong | missing | spurious | absent (neither the truth nor the extractor has a value)."""
    pred = None if pred in ("", []) else pred
    if truth is None:
        return "spurious" if pred is not None else "absent"
    if pred is None:
        return "missing"
    return "correct" if values_equal(pred, truth, exact=False) else "wrong"


def flagged(info: dict[str, Any]) -> bool:
    """Raised on the review screen: a failed rule, an invalid value or the extractor's own flag."""
    status = (info.get("validation") or {}).get("status")
    return status in ("rule_failed", "invalid", "missing_required") or bool(info.get("review"))


def score(result: dict[str, Any], truth: dict[str, Any]) -> dict[str, Any]:
    pred = result.get("data") or {}
    by_path = {f.get("path"): f for f in result.get("fields") or []}
    fields = {}
    for name in FIELDS:
        if name not in truth:
            continue
        info = by_path.get(name) or {}
        fields[name] = {
            "outcome": outcome(pred.get(name), truth[name]),
            "exact": exact(pred.get(name), truth[name]),
            "expected": truth[name],
            "extracted": pred.get(name),
            "validation": (info.get("validation") or {}).get("status"),
            "flagged": flagged(info),
        }
    rules = (result.get("validation") or {}).get("rules") or []
    return {
        "fields": fields,
        "rules_failed": [r.get("id") for r in rules if r.get("status") == "failed"],
    }


def extract(path: Path) -> tuple[dict[str, Any] | None, float, str | None]:
    """The invoice through the default local pipeline: (result, seconds, error)."""
    from persistora_extract.config import Settings
    from persistora_extract.pipeline import ExtractionSpec, run_extraction

    settings = Settings(_env_file=None, local_only=True)
    spec = ExtractionSpec.build(template="invoice", mode="deterministic")
    data = path.read_bytes()
    t0 = time.perf_counter()
    try:
        result = run_extraction(data, path.name, spec, settings)
    except Exception as e:  # a file the app rejects is a pilot result, not a crash
        return None, time.perf_counter() - t0, f"{type(e).__name__}: {e}"[:300]
    seconds = time.perf_counter() - t0
    if result.get("status") not in (None, "succeeded"):
        err = (result.get("error") or {}).get("message") or result.get("status")
        return None, seconds, str(err)[:300]
    return result, seconds, None


# --- aggregates -----------------------------------------------------------------------------


def _rate(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


def _time_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0}
    s = sorted(values)
    p95 = s[min(len(s) - 1, max(0, round(0.95 * len(s)) - 1))]
    return {
        "n": len(s),
        "mean": round(statistics.fmean(s), 3),
        "median": round(statistics.median(s), 3),
        "p95": round(p95, 3),
        "max": round(s[-1], 3),
        "total": round(sum(s), 3),
    }


def _tally(rows: list[dict[str, Any]]) -> Tally:
    t = Tally()
    for r in rows:
        if r["outcome"] == "absent":
            t.add(None, None)
        else:
            t.add(r["extracted"] if r["outcome"] != "missing" else None, r["expected"])
    return t


def aggregate(invoices: list[dict[str, Any]], approved: dict | None, timings: dict | None) -> dict[str, Any]:
    ok = [d for d in invoices if d["status"] == "ok"]
    per_field: dict[str, Any] = {}
    overall = Tally()
    for f in FIELDS:
        rows = [d["fields"][f] for d in ok if f in d["fields"]]
        if not rows:
            continue
        t = _tally(rows)
        overall.merge(t)
        wrong = [r for r in rows if r["outcome"] == "wrong"]
        exact_matches = sum(1 for r in rows if r.get("exact"))
        per_field[f] = {
            **t.metrics(),
            "scored": len(rows),
            "exact_matches": exact_matches,
            "exact_match_rate": _rate(exact_matches, len(rows)),
            "accuracy": _rate(sum(1 for r in rows if r["outcome"] in ("correct", "absent")), len(rows)),
            "missing": sum(1 for r in rows if r["outcome"] == "missing"),
            "wrong": len(wrong),
            "spurious": sum(1 for r in rows if r["outcome"] == "spurious"),
            "wrong_passed_validation": sum(
                1 for r in wrong if r["validation"] == "valid" and not r["flagged"]
            ),
        }

    def wrong(d: dict, f: str) -> bool:
        return d["fields"].get(f, {}).get("outcome") in ("wrong", "spurious")

    totals = [d for d in ok if "total_amount" in d["fields"]]
    wrong_totals = [d for d in totals if wrong(d, "total_amount")]
    raised = [d for d in ok if d["rules_failed"] or any(v["flagged"] for v in d["fields"].values())]
    silent = [
        d
        for d in ok
        if d not in raised
        and any(v["outcome"] in ("wrong", "spurious", "missing") for v in d["fields"].values())
    ]
    summary = {
        "files": len(invoices),
        "processed": len(ok),
        "failed": [{"file": d["file"], "error": d["error"]} for d in invoices if d["status"] == "failed"],
        "all_scored_fields_correct": sum(
            1 for d in ok if all(v["outcome"] in ("correct", "absent") for v in d["fields"].values())
        ),
        "wrong_values_passed_validation": sum(f["wrong_passed_validation"] for f in per_field.values()),
        "exact_match_rate": {f: per_field[f]["exact_match_rate"] for f in KEY_FIELDS if f in per_field},
        "wrong_totals": len(wrong_totals),
        "wrong_totals_not_flagged": [
            d["file"]
            for d in wrong_totals
            if not d["fields"]["total_amount"]["flagged"] and not d["rules_failed"]
        ],
        "nothing_flagged_but_a_value_wrong_or_missing": [d["file"] for d in silent],
    }
    report: dict[str, Any] = {
        "summary": summary,
        "overall": overall.metrics(),
        "per_field": per_field,
        "extraction_seconds": _time_stats([d["seconds"] for d in invoices]),
    }
    if approved is not None:
        report["review"] = review_metrics(invoices, approved)
    if timings is not None:
        report["timings"] = timing_metrics(timings)
    return report


def review_metrics(invoices: list[dict[str, Any]], approved: dict[str, dict]) -> dict[str, Any]:
    """Correction rate from the approved CSV, and the approved values against the truth."""
    rows = list(approved.items())
    corrected = [doc for doc, a in rows if a["corrected"]]
    by_field = {f: sum(1 for _, a in rows if f in a["corrected"]) for f in APPROVED_FIELDS}
    truth = {d["file"]: d.get("truth") or {} for d in invoices}
    checked = wrong = 0
    wrong_examples: list[dict[str, Any]] = []
    for doc, a in rows:
        t = truth.get(doc)
        if not t:
            continue
        for f, v in a["values"].items():
            if f not in t:
                continue
            checked += 1
            if outcome(v, t[f]) not in ("correct", "absent"):
                wrong += 1
                if len(wrong_examples) < 20:
                    wrong_examples.append({"file": doc, "field": f, "approved": v, "expected": t[f]})
    return {
        "approved_invoices": len(rows),
        "invoices_corrected": len(corrected),
        "correction_rate": _rate(len(corrected), len(rows)),
        "corrections_by_field": by_field,
        "approved_values_checked": checked,
        "approved_values_wrong": wrong,
        "approved_values_wrong_examples": wrong_examples,
        "approved_not_in_truth": sorted(doc for doc, _ in rows if doc not in truth),
    }


def timing_metrics(timings: dict[str, dict[str, float | None]]) -> dict[str, Any]:
    manual = [t["manual"] for t in timings.values() if t["manual"]]
    assisted = [t["assisted"] for t in timings.values() if t["assisted"]]
    paired = [(t["manual"], t["assisted"]) for t in timings.values() if t["manual"] and t["assisted"]]
    out: dict[str, Any] = {
        "source": "measured by the reviewer (--timings); not timed or estimated by this runner",
        "manual_seconds": _time_stats(manual),
        "assisted_seconds": _time_stats(assisted),
        "paired_invoices": len(paired),
    }
    if paired:
        m, a = sum(p[0] for p in paired), sum(p[1] for p in paired)
        out["paired_manual_total"] = round(m, 3)
        out["paired_assisted_total"] = round(a, 3)
        out["paired_time_saved_share"] = round(1 - a / m, 4)
        out["paired_median_saved_seconds"] = round(statistics.median(p[0] - p[1] for p in paired), 3)
    return out


# --- run ------------------------------------------------------------------------------------


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(
    docs: Path,
    truth_path: Path,
    out: Path,
    *,
    label: str = "",
    approved_path: Path | None = None,
    timings_path: Path | None = None,
    fictional_docs: bool = False,
    verbose: bool = False,
) -> dict[str, Any]:
    check_locations(docs, out, fictional_docs=fictional_docs)
    truth = load_truth(truth_path)
    approved = load_approved(approved_path) if approved_path else None
    timings = load_timings(timings_path) if timings_path else None
    skip = {p.resolve() for p in (truth_path, approved_path, timings_path) if p}
    files = [p for p in documents(docs) if p.resolve() not in skip]
    names = {p.name for p in files}
    if len(names) != len(files):
        raise PilotError("two documents share a file name; the truth file matches by name")

    invoices: list[dict[str, Any]] = []
    for p in files:
        if p.name not in truth:
            continue
        result, seconds, error = extract(p)
        row: dict[str, Any] = {
            "file": p.name,
            "sha256": sha256(p),
            "seconds": round(seconds, 3),
            "status": "ok" if result is not None else "failed",
            "error": error,
            "truth": truth[p.name],
        }
        row.update(score(result, truth[p.name]) if result is not None else {"fields": {}, "rules_failed": []})
        invoices.append(row)
        if verbose:
            bad = [f for f, v in row["fields"].items() if v["outcome"] not in ("correct", "absent")]
            print(f"{p.name}: {row['status']} {seconds:.2f}s {' '.join(bad)}", file=sys.stderr)

    report = {
        "label": label,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "config": {
            "template": "invoice",
            "mode": "deterministic",
            "local_only": True,
            "documents": str(docs),
            "truth": str(truth_path),
            "approved": str(approved_path) if approved_path else None,
            "timings": str(timings_path) if timings_path else None,
        },
        "environment": _environment(),
        "unlabelled_files": sorted(names - set(truth)),
        "truth_without_file": sorted(set(truth) - names),
        "results": aggregate(invoices, approved, timings),
        "invoices": invoices,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    (out / "REPORT.md").write_text(markdown(report), encoding="utf-8")
    return report


def _environment() -> dict[str, Any]:
    try:
        from benchmarks.run import environment

        return environment()
    except ImportError:  # psutil missing: the rest of the report does not need it
        import platform

        return {"os": platform.platform(), "python": platform.python_version()}


def _n(v: Any) -> str:
    return "–" if v is None else str(v)


def markdown(report: dict[str, Any]) -> str:
    r, s = report["results"], report["results"]["summary"]
    env = report["environment"]
    lines = [
        f"# Pilot benchmark{': ' + report['label'] if report['label'] else ''}",
        "",
        f"Run {report['created_at']} on {env.get('os', '?')}, Python {env.get('python', '?')}, "
        f"persistora-extract {(env.get('packages') or {}).get('persistora-extract', '?')}. Deterministic "
        "engine, built-in invoice template, local only: no AI provider, no network.",
        "",
        "Measured on the invoices listed in the truth file, against the values the customer "
        "confirmed. It describes this batch, not invoices in general. This file names the "
        "customer's documents: share it only with their permission.",
        "",
        "## Summary",
        "",
        f"- Invoices scored: {s['processed']} of {s['files']} ({len(s['failed'])} could not be processed)",
        f"- Every scored field correct: {s['all_scored_fields_correct']} of {s['processed']}",
        f"- Field accuracy (normalized), all scored fields: {_pct(r['overall']['normalized_accuracy'])}; "
        f"precision {_pct(r['overall']['precision'])}, recall {_pct(r['overall']['recall'])}, "
        f"F1 {_pct(r['overall']['f1'])}",
        f"- Wrong values that passed validation unflagged: {s['wrong_values_passed_validation']}",
        f"- Wrong totals: {s['wrong_totals']}, of which not flagged: {len(s['wrong_totals_not_flagged'])}",
        f"- Invoices where nothing was flagged but a value was wrong or missing: "
        f"{len(s['nothing_flagged_but_a_value_wrong_or_missing'])}",
        f"- Extraction time per invoice: median {_n(r['extraction_seconds'].get('median'))} s, "
        f"p95 {_n(r['extraction_seconds'].get('p95'))} s",
        "",
        "## Exact match, key fields",
        "",
        "| Field | Scored | Exact match | Accuracy (normalized) | Wrong, passed validation |",
        "|---|---:|---:|---:|---:|",
        *[
            f"| {f} | {m['scored']} | {_pct(m['exact_match_rate'])} ({m['exact_matches']}) | {_pct(m['accuracy'])} | "
            f"{m['wrong_passed_validation']} |"
            for f, m in ((f, r["per_field"][f]) for f in KEY_FIELDS if f in r["per_field"])
        ],
        "",
        "Exact match: the extracted value equals the confirmed one character for character (amounts "
        "as numbers), or both are empty. Normalized accuracy also accepts differences in case, spacing "
        "and punctuation. A field without a column in the truth file is not listed.",
        "",
        "## Per field",
        "",
        "| Field | Scored | Accuracy | Precision | Recall | F1 | Missing | Wrong | Spurious | Wrong, passed validation |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for f, m in r["per_field"].items():
        lines.append(
            f"| {f} | {m['scored']} | {_pct(m['accuracy'])} | {_pct(m['precision'])} | {_pct(m['recall'])} | "
            f"{_pct(m['f1'])} | {m['missing']} | {m['wrong']} | {m['spurious']} | {m['wrong_passed_validation']} |"
        )
    lines += [
        "",
        "Accuracy counts a field as right when the extracted value equals the confirmed one after "
        "normalisation, or when both are empty. Missing: confirmed value, nothing extracted. "
        "Spurious: a value extracted where the invoice prints none. Wrong, passed validation: "
        "a wrong value whose field passed every check and carried no review flag.",
    ]
    if s["failed"]:
        lines += ["", "## Not processed", ""] + [f"- {x['file']}: {x['error']}" for x in s["failed"]]
    if s["wrong_totals_not_flagged"] or s["nothing_flagged_but_a_value_wrong_or_missing"]:
        lines += ["", "## Errors a reviewer would not be warned about", ""]
        lines += [f"- wrong total, not flagged: {f}" for f in s["wrong_totals_not_flagged"]]
        lines += [
            f"- nothing flagged, a value wrong or missing: {f}"
            for f in s["nothing_flagged_but_a_value_wrong_or_missing"]
        ]
    if "review" in r:
        v = r["review"]
        lines += [
            "",
            "## Review (from the approved CSV)",
            "",
            f"- Approved invoices: {v['approved_invoices']}; corrected by a reviewer: {v['invoices_corrected']} "
            f"(correction rate {_pct(v['correction_rate'])})",
            f"- Corrections by field: {', '.join(f'{k} {n}' for k, n in v['corrections_by_field'].items() if n) or 'none'}",
            f"- Approved values checked against the truth: {v['approved_values_checked']}; wrong after review: "
            f"{v['approved_values_wrong']}",
        ]
    else:
        lines += ["", "## Review", "", "No approved CSV given (--approved): correction rate not measured."]
    if "timings" in r:
        t = r["timings"]
        lines += [
            "",
            "## Time, as measured by the reviewer",
            "",
            f"- Manual entry: {t['manual_seconds']['n']} invoices timed, median {_n(t['manual_seconds'].get('median'))} s",
            f"- With Persistora Extract: {t['assisted_seconds']['n']} invoices timed, median "
            f"{_n(t['assisted_seconds'].get('median'))} s",
        ]
        if t["paired_invoices"]:
            lines.append(
                f"- Timed both ways: {t['paired_invoices']} invoices; total {t['paired_manual_total']} s by hand, "
                f"{t['paired_assisted_total']} s assisted ({_pct(t['paired_time_saved_share'])} less)"
            )
        else:
            lines.append("- No invoice was timed both ways: no saving is reported.")
    else:
        lines += [
            "",
            "## Time",
            "",
            "No reviewer timings given (--timings): manual and assisted review time not measured.",
        ]
    if report["unlabelled_files"] or report["truth_without_file"]:
        lines += ["", "## Not scored", ""]
        lines += [f"- no truth row: {f}" for f in report["unlabelled_files"]]
        lines += [f"- in the truth file, no document: {f}" for f in report["truth_without_file"]]
    return "\n".join(lines) + "\n"


TIMESHEET_HEADER = ["file", "manual_seconds", "assisted_seconds", "reviewer", "notes"]


def write_timesheet(docs: Path, path: Path, *, fictional_docs: bool = False) -> int:
    """A blank review timesheet: one row per document, for a reviewer to fill in (--timings)."""
    tree = git_work_tree(path.parent if not path.exists() else path)
    if tree is not None and not fictional_docs:
        raise PilotError(
            f"the timesheet {path} is inside the git work tree {tree}. It names a customer's documents: "
            "write it outside any repository."
        )
    if path.exists():
        raise PilotError(f"{path} exists already; a timesheet is never overwritten")
    files = documents(docs)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(TIMESHEET_HEADER)
        for p in files:
            w.writerow([p.name, "", "", "", ""])
    return len(files)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m benchmarks.pilot", description=__doc__.split("\n\n")[0])
    ap.add_argument("--docs", type=Path, required=True, help="folder with the pilot invoices")
    ap.add_argument("--truth", type=Path, help="confirmed values, CSV or JSON (required unless --timesheet)")
    ap.add_argument(
        "--out", type=Path, help="results directory, outside any git work tree (required unless --timesheet)"
    )
    ap.add_argument(
        "--timesheet", type=Path, help="write a blank review timesheet for --docs to this CSV and exit"
    )
    ap.add_argument("--label", default="", help="a name for the run, e.g. the customer and month")
    ap.add_argument("--approved", type=Path, help="the batch's approved CSV, for the correction rate")
    ap.add_argument(
        "--timings", type=Path, help="reviewer-measured times: file, manual_seconds, assisted_seconds"
    )
    ap.add_argument(
        "--fictional-docs", action="store_true", help="the documents are made-up test files in a repository"
    )
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    if a.timesheet:
        n = write_timesheet(a.docs, a.timesheet, fictional_docs=a.fictional_docs)
        print(
            f"Timesheet for {n} documents: {a.timesheet}. Per invoice, enter the seconds it took to type it in "
            "by hand (manual_seconds) and to check it in Persistora Extract (assisted_seconds), from opening the "
            "invoice to approving it; leave a cell empty when not measured. Then pass it as --timings."
        )
        return 0
    if a.truth is None or a.out is None:
        ap.error("--truth and --out are required (unless --timesheet)")
    report = run(
        a.docs,
        a.truth,
        a.out,
        label=a.label,
        approved_path=a.approved,
        timings_path=a.timings,
        fictional_docs=a.fictional_docs,
        verbose=a.verbose,
    )
    s = report["results"]["summary"]
    print(
        f"{s['processed']} of {s['files']} invoices scored; all fields correct on {s['all_scored_fields_correct']}. "
        f"Report: {a.out / 'REPORT.md'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
