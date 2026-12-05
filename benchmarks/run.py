"""Reproducible extraction benchmark.

    python -m benchmarks.run                                  # deterministic native + OCR
    python -m benchmarks.run --modes deterministic --per-template 20
    python -m benchmarks.run --modes local_ai --local-provider ollama --local-model qwen3:4b
    python -m benchmarks.run --modes cloud_ai --cloud-provider openai --allow-cloud

Every number written by this script is measured on this machine at run time. Modes that
cannot run (no local model server, no API key, cloud not explicitly allowed) are recorded as
"not_run" with the reason; nothing is estimated or filled in.

Dataset: seeded synthetic documents from ``benchmarks.synthetic`` (fictional companies and
people). The same team wrote the generators and the extraction rules, so results on the
known layouts are an upper bound; the invoice ``holdout`` layout uses label wording the rules
were not written for and shows how the deterministic engine degrades on unseen layouts.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DEFAULT_SEED = 2026
TEMPLATES = [
    "invoice",
    "receipt",
    "purchase_order",
    "bank_statement",
    "resume",
    "contract",
    "utility_bill",
    "shipping_document",
    "insurance_document",
]
MODES = ("deterministic", "ocr", "local_ai", "cloud_ai")


# --- comparison ------------------------------------------------------------------------------


def _norm_str(v: Any) -> str:
    s = re.sub(r"\s+", " ", str(v)).strip().casefold()
    return s.strip(" .,;:")


def values_equal(pred: Any, truth: Any, *, exact: bool) -> bool:
    if pred is None or truth is None:
        return pred is None and truth is None
    if isinstance(truth, bool) or isinstance(pred, bool):
        return pred == truth
    if isinstance(truth, int | float) and isinstance(pred, int | float):
        return float(pred) == float(truth) if exact else abs(float(pred) - float(truth)) <= 0.011
    if exact:
        return pred == truth
    return _norm_str(pred) == _norm_str(truth)


class Tally:
    """Counts for one group of comparisons."""

    def __init__(self) -> None:
        self.truth_present = 0  # leaves with a non-null ground-truth value
        self.pred_present = 0  # leaves where the system returned a non-null value
        self.correct_exact = 0
        self.correct_norm = 0  # correct after normalisation (counted only when truth present)
        self.missing = 0  # truth present, prediction null
        self.wrong = 0  # both present, different
        self.spurious = 0  # truth null, prediction non-null (value not in the document)
        self.tp = 0  # both present and equal after normalisation
        self.leaves = 0

    def add(self, pred: Any, truth: Any) -> None:
        self.leaves += 1
        tp, pp = truth is not None, pred is not None
        self.truth_present += tp
        self.pred_present += pp
        if tp and pp:
            if values_equal(pred, truth, exact=True):
                self.correct_exact += 1
            if values_equal(pred, truth, exact=False):
                self.correct_norm += 1
                self.tp += 1
            else:
                self.wrong += 1
        elif tp:
            self.missing += 1
        elif pp:
            self.spurious += 1
        else:
            self.correct_exact += 1
            self.correct_norm += 1

    def merge(self, other: Tally) -> None:
        for k, v in other.__dict__.items():
            setattr(self, k, getattr(self, k) + v)

    def metrics(self) -> dict[str, Any]:
        def r(a: int, b: int) -> float | None:
            return round(a / b, 4) if b else None

        tp = self.tp
        return {
            "leaves": self.leaves,
            "precision": r(tp, self.pred_present),
            "recall": r(tp, self.truth_present),
            "f1": _f1(r(tp, self.pred_present), r(tp, self.truth_present)),
            "exact_accuracy": r(self.correct_exact, self.leaves),
            "normalized_accuracy": r(self.correct_norm, self.leaves),
            "missing_rate": r(self.missing, self.truth_present),
            "wrong_value_rate": r(self.wrong, self.pred_present),
            "hallucination_rate": r(self.spurious, self.pred_present),
            "counts": {
                "truth_present": self.truth_present,
                "pred_present": self.pred_present,
                "missing": self.missing,
                "wrong": self.wrong,
                "spurious": self.spurious,
            },
        }


def _f1(p: float | None, r: float | None) -> float | None:
    if p is None or r is None or p + r == 0:
        return None if p is None or r is None else 0.0
    return round(2 * p * r / (p + r), 4)


def compare(pred: dict, truth: dict) -> tuple[Tally, Tally, dict[str, Any]]:
    """Return (scalar field tally, table cell tally, table row stats)."""
    fields, cells = Tally(), Tally()
    rows = {"truth_rows": 0, "pred_rows": 0, "rows_exact": 0, "tables": 0, "row_count_match": 0}
    for key, tv in truth.items():
        pv = pred.get(key) if isinstance(pred, dict) else None
        if isinstance(tv, list) and (not tv or isinstance(tv[0], dict)):
            plist = pv if isinstance(pv, list) else []
            rows["tables"] += 1
            rows["truth_rows"] += len(tv)
            rows["pred_rows"] += len(plist)
            rows["row_count_match"] += len(plist) == len(tv)
            for i in range(max(len(tv), len(plist))):
                trow = tv[i] if i < len(tv) else {}
                prow = plist[i] if i < len(plist) and isinstance(plist[i], dict) else {}
                cols = set(trow) | set(prow)
                ok = bool(trow)
                for col in cols:
                    cells.add(prow.get(col), trow.get(col))
                    ok = ok and values_equal(prow.get(col), trow.get(col), exact=False)
                rows["rows_exact"] += ok
        elif isinstance(tv, list):
            # List of scalars (skills, etc.): compare as a multiset, order-insensitive.
            plist = [_norm_str(x) for x in (pv or [])] if isinstance(pv, list) else []
            for item in tv:
                n = _norm_str(item)
                if n in plist:
                    plist.remove(n)
                    fields.add(item, item)
                else:
                    fields.add(None, item)
            for extra in plist:
                fields.add(extra, None)
        else:
            fields.add(pv, tv)
    return fields, cells, rows


# --- environment -----------------------------------------------------------------------------


def _pkg(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def environment() -> dict[str, Any]:
    import psutil

    cpu = platform.processor() or platform.machine()
    if sys.platform.startswith("linux"):
        try:
            for line in Path("/proc/cpuinfo").read_text().splitlines():
                if line.startswith("model name"):
                    cpu = line.split(":", 1)[1].strip()
                    break
        except OSError:
            pass
    return {
        "timestamp_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "os": platform.platform(),
        "cpu": cpu,
        "logical_cpus": os.cpu_count(),
        "ram_gb": round(psutil.virtual_memory().total / 1024**3, 1),
        "python": platform.python_version(),
        "packages": {
            p: _pkg(p)
            for p in ("persistora-extract", "pdfplumber", "pypdfium2", "rapidocr", "onnxruntime", "pillow")
        },
        "gpu_used": False,
    }


def peak_rss_mb() -> float:
    import psutil

    info = psutil.Process().memory_info()
    peak = getattr(info, "peak_wset", None)  # Windows
    if peak is None:
        try:
            import resource

            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024  # Linux reports KiB
            if sys.platform == "darwin":
                peak //= 1024  # macOS reports bytes
        except ImportError:  # pragma: no cover
            peak = info.rss
    return round(peak / 1024**2, 1)


# --- one mode --------------------------------------------------------------------------------


def _provider_for(mode: str, args) -> tuple[str | None, str | None]:
    if mode == "cloud_ai":
        return args.cloud_provider, args.cloud_model
    if mode == "local_ai":
        return args.local_provider, args.local_model
    return None, None


def _provider_check(mode: str, args) -> str | None:
    """Return a reason string when the mode cannot run here, else None."""
    from persistora_extract.config import Settings
    from persistora_extract.errors import PersistoraError
    from persistora_extract.providers import CLOUD_PROVIDERS, LOCAL_PROVIDERS, get_provider

    provider, model = _provider_for(mode, args)
    if not provider:
        return f"no provider given (--{'cloud' if mode == 'cloud_ai' else 'local'}-provider)"
    if mode == "cloud_ai":
        if provider not in CLOUD_PROVIDERS:
            return f"{provider} is not a cloud provider"
        if not args.allow_cloud:
            return "cloud mode needs --allow-cloud (documents are sent to a third party)"
        settings = Settings(local_only=False)
    else:
        if provider not in LOCAL_PROVIDERS:
            return f"{provider} is not a local provider"
        settings = Settings()
    try:
        p = get_provider(provider, settings, model=model)
    except PersistoraError as exc:
        return f"{exc.code}: {exc.message}"
    if provider == "ollama":
        try:
            r = p.client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags", timeout=3)
            r.raise_for_status()
        except Exception as exc:
            return f"Ollama not reachable at {settings.ollama_base_url} ({type(exc).__name__})"
    p.close()
    return None


def run_mode(mode: str, args) -> dict[str, Any]:
    from benchmarks.synthetic import generate, rasterize
    from persistora_extract.config import Settings
    from persistora_extract.errors import PersistoraError
    from persistora_extract.pipeline import ExtractionSpec, run_extraction

    if mode in ("local_ai", "cloud_ai"):
        reason = _provider_check(mode, args)
        if reason:
            return {"mode": mode, "status": "not_run", "reason": reason}
    settings = Settings(local_only=mode != "cloud_ai", _env_file=None)
    per_template = args.ocr_per_template if mode == "ocr" else args.per_template
    templates = args.templates or TEMPLATES
    docs: list[dict[str, Any]] = []
    started = time.perf_counter()
    for template in templates:
        for i in range(per_template):
            sample = generate(template, i, args.seed)
            data, name = sample.pdf, f"{template}-{i}.pdf"
            if mode == "ocr":
                data, name = (
                    rasterize(sample.pdf, dpi=150, seed=i, degrade=True, fmt="PNG"),
                    f"{template}-{i}.png",
                )
            spec = ExtractionSpec.build(
                template=template,
                provider=_provider_for(mode, args)[0],
                model=_provider_for(mode, args)[1],
            )
            t0 = time.perf_counter()
            row: dict[str, Any] = {"template": template, "layout": sample.layout, "index": i, "file": name}
            try:
                result = run_extraction(data, name, spec, settings)
            except PersistoraError as exc:
                row.update(status="error", error=exc.code, latency_s=round(time.perf_counter() - t0, 3))
                docs.append(row)
                continue
            row["latency_s"] = round(time.perf_counter() - t0, 3)
            f, c, rows = compare(result["data"], sample.truth)
            row.update(
                status="ok",
                pages=result["document"]["page_count"],
                ocr_used=result["document"]["ocr_used"],
                schema_valid=result["validation"]["schema_valid"],
                rules_failed=result["validation"]["summary"]["rules_failed"],
                fields=f.__dict__,
                cells=c.__dict__,
                rows=rows,
                usage=result.get("usage"),
                mismatches=_mismatches(result["data"], sample.truth),
            )
            docs.append(row)
            if args.verbose:
                print(f"  {mode:<13} {name:<28} {row['latency_s']:>6.2f}s", file=sys.stderr)
    wall = time.perf_counter() - started
    return {
        "mode": mode,
        "status": "ok",
        "provider": _provider_for(mode, args)[0],
        "model": _provider_for(mode, args)[1],
        "wall_time_s": round(wall, 2),
        "peak_rss_mb": peak_rss_mb(),
        "documents": docs,
    }


def _mismatches(pred: dict, truth: dict) -> list[dict[str, Any]]:
    """Human-readable list of differences (after the same normalisation used for scoring)."""
    out: list[dict[str, Any]] = []
    for k, tv in truth.items():
        pv = pred.get(k)
        if isinstance(tv, list) and (not tv or isinstance(tv[0], dict)):
            plist = pv if isinstance(pv, list) else []
            for i in range(max(len(tv), len(plist))):
                trow = tv[i] if i < len(tv) else {}
                prow = plist[i] if i < len(plist) and isinstance(plist[i], dict) else {}
                for col in sorted(set(trow) | set(prow)):
                    if not values_equal(prow.get(col), trow.get(col), exact=False):
                        out.append(
                            {"field": f"{k}[{i}].{col}", "expected": trow.get(col), "got": prow.get(col)}
                        )
        elif isinstance(tv, list):
            got = sorted(_norm_str(x) for x in pv) if isinstance(pv, list) else None
            if got != sorted(_norm_str(x) for x in tv):
                out.append({"field": k, "expected": tv, "got": pv})
        elif not values_equal(pv, tv, exact=False):
            out.append({"field": k, "expected": tv, "got": pv})
    return out


# --- aggregation -----------------------------------------------------------------------------


def _tally(d: dict) -> Tally:
    t = Tally()
    t.__dict__.update(d)
    return t


def aggregate(mode_result: dict[str, Any]) -> dict[str, Any]:
    if mode_result.get("status") != "ok":
        return mode_result
    docs = mode_result["documents"]
    ok = [d for d in docs if d["status"] == "ok"]

    def group(rows: list[dict]) -> dict[str, Any]:
        f, c = Tally(), Tally()
        tr = {"truth_rows": 0, "pred_rows": 0, "rows_exact": 0, "tables": 0, "row_count_match": 0}
        for d in rows:
            f.merge(_tally(d["fields"]))
            c.merge(_tally(d["cells"]))
            for k in tr:
                tr[k] += d["rows"][k]
        lat = sorted(d["latency_s"] for d in rows)
        pages = sum(d["pages"] for d in rows)
        return {
            "documents": len(rows),
            "pages": pages,
            "fields": f.metrics(),
            "table_cells": c.metrics() if c.leaves else None,
            "table_rows": {
                **tr,
                "row_exact_rate": round(tr["rows_exact"] / tr["truth_rows"], 4) if tr["truth_rows"] else None,
                "row_count_match_rate": round(tr["row_count_match"] / tr["tables"], 4)
                if tr["tables"]
                else None,
            },
            "schema_valid_rate": round(sum(d["schema_valid"] for d in rows) / len(rows), 4) if rows else None,
            "docs_with_failed_rules": sum(1 for d in rows if d["rules_failed"]),
            "latency_s": {
                "p50": round(statistics.median(lat), 3) if lat else None,
                "p95": round(lat[min(len(lat) - 1, int(0.95 * len(lat)))], 3) if lat else None,
                "mean": round(statistics.fmean(lat), 3) if lat else None,
            },
            "pages_per_minute_sequential": round(pages / sum(lat) * 60, 1) if lat and sum(lat) else None,
        }

    by_template = {
        t: group([d for d in ok if d["template"] == t]) for t in dict.fromkeys(d["template"] for d in ok)
    }
    by_layout = {}
    for key in dict.fromkeys(f"{d['template']}/{d['layout']}" for d in ok):
        t, lay = key.split("/")
        by_layout[key] = group([d for d in ok if d["template"] == t and d["layout"] == lay])
    usage = [d["usage"] for d in ok if d.get("usage")]
    cost = None
    if usage:
        costs = [u.get("estimated_cost_usd") for u in usage if u.get("estimated_cost_usd") is not None]
        cost = {
            "measured_tokens_in": sum(u.get("input_tokens") or 0 for u in usage),
            "measured_tokens_out": sum(u.get("output_tokens") or 0 for u in usage),
            "cost_usd_at_list_price": round(sum(costs), 6) if costs else None,
            "note": "Token counts reported by the provider; cost uses the list prices in providers.PRICE_PER_MTOK.",
        }
    return {
        "mode": mode_result["mode"],
        "status": "ok",
        "provider": mode_result.get("provider"),
        "model": mode_result.get("model"),
        "errors": [{"file": d["file"], "error": d["error"]} for d in docs if d["status"] != "ok"],
        "wall_time_s": mode_result["wall_time_s"],
        "peak_rss_mb": mode_result["peak_rss_mb"],
        "overall": group(ok),
        "by_template": by_template,
        "by_layout": by_layout,
        "api_cost": cost or {"cost_usd": 0.0, "note": "No AI provider calls in this mode."},
    }


# --- report ----------------------------------------------------------------------------------


def _pct(v: float | None) -> str:
    return "n/a" if v is None else f"{v * 100:.1f}%"


def markdown(report: dict[str, Any]) -> str:
    env = report["environment"]
    lines = [
        "# Persistora Extract benchmark results",
        "",
        f"Run: {env['timestamp_utc']} · seed {report['config']['seed']} · "
        f"{report['config']['per_template']} documents per template per mode"
        + (
            f" ({report['config']['ocr_per_template']} per template for OCR)"
            if "ocr" in report["config"]["modes"]
            else ""
        ),
        "",
        f"Machine: {env['cpu']} ({env['logical_cpus']} logical CPUs), {env['ram_gb']} GB RAM, {env['os']}, "
        f"Python {env['python']}, CPU only (no GPU).",
        "",
        "> **Read this first.** The dataset is synthetic (fictional data, generated by `benchmarks/synthetic.py`).",
        "> The same team wrote the generators and the extraction rules, so scores on the known layouts are an",
        "> upper bound, not a prediction of accuracy on real-world documents. The `invoice/holdout` layout uses",
        "> label wording the rules were not written for. Real photographed receipts: see `CORD_RECEIPTS.md`.",
        "",
    ]
    for m in report["modes"]:
        title = {
            "deterministic": "Deterministic (native PDFs)",
            "ocr": "Deterministic + OCR (scanned PNG)",
            "local_ai": "Local AI",
            "cloud_ai": "Cloud AI",
        }[m["mode"]]
        lines.append(f"## {title}")
        lines.append("")
        if m["status"] != "ok":
            lines += [f"**Not run:** {m['reason']}", ""]
            continue
        o = m["overall"]
        f = o["fields"]
        lines += [
            "| Metric | Value |",
            "|---|---|",
            f"| Documents / pages | {o['documents']} / {o['pages']} |",
            f"| Field precision / recall / F1 | {_pct(f['precision'])} / {_pct(f['recall'])} / {_pct(f['f1'])} |",
            f"| Exact / normalized field accuracy | {_pct(f['exact_accuracy'])} / {_pct(f['normalized_accuracy'])} |",
            f"| Missing-field rate | {_pct(f['missing_rate'])} |",
            f"| Hallucination rate (value returned where the truth is empty) | {_pct(f['hallucination_rate'])} |",
            f"| Wrong-value rate | {_pct(f['wrong_value_rate'])} |",
        ]
        if o["table_cells"]:
            tc = o["table_cells"]
            lines.append(
                f"| Table cell precision / recall | {_pct(tc['precision'])} / {_pct(tc['recall'])} |"
            )
            lines.append(f"| Table rows fully correct | {_pct(o['table_rows']['row_exact_rate'])} |")
        lines += [
            f"| Schema-valid outputs | {_pct(o['schema_valid_rate'])} |",
            f"| Latency p50 / p95 per document | {o['latency_s']['p50']} s / {o['latency_s']['p95']} s |",
            f"| Throughput (sequential, 1 process) | {o['pages_per_minute_sequential']} pages/min |",
            f"| Peak memory (process RSS) | {m['peak_rss_mb']} MB |",
            f"| API cost | {m['api_cost'].get('cost_usd', m['api_cost'].get('cost_usd_at_list_price'))} USD |",
            f"| Errors | {len(m['errors'])} |",
            "",
            "| Template / layout | Docs | Field F1 | Missing | Hallucination | Rows correct | p50 latency |",
            "|---|---|---|---|---|---|---|",
        ]
        for key, g in m["by_layout"].items():
            lines.append(
                f"| {key} | {g['documents']} | {_pct(g['fields']['f1'])} | {_pct(g['fields']['missing_rate'])} | "
                f"{_pct(g['fields']['hallucination_rate'])} | {_pct(g['table_rows']['row_exact_rate'])} | "
                f"{g['latency_s']['p50']} s |"
            )
        lines.append("")
    lines += [
        "## Definitions",
        "",
        "- A *leaf* is one scalar field or one table cell. Values are compared after normalisation",
        "  (case, whitespace and trailing punctuation for text; ±0.01 for numbers). *Exact* accuracy needs identical values.",
        "- Precision = correct non-empty predictions / non-empty predictions. Recall = correct / non-empty truths.",
        "- Missing-field rate = truth present but nothing returned. Hallucination rate = a value returned where the",
        "  ground truth is empty, as a share of all returned values. Wrong-value rate = both present but different.",
        "- Latency is wall time of `run_extraction` per document on one CPU process, including parsing and OCR.",
        "- Peak memory is the benchmark process's peak resident set (Windows: peak working set), including the OCR model.",
        "",
        "Reproduce: `python -m benchmarks.run` (see `benchmarks/README.md`).",
        "",
    ]
    return "\n".join(lines)


# --- main ------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modes", default="deterministic,ocr", help=f"comma-separated: {', '.join(MODES)}")
    ap.add_argument("--per-template", type=int, default=10)
    ap.add_argument("--ocr-per-template", type=int, default=4)
    ap.add_argument("--templates", type=lambda s: s.split(","), default=None)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--local-provider", default="ollama", help="ollama | openai_compatible")
    ap.add_argument("--local-model", default=None)
    ap.add_argument("--cloud-provider", default=None, help="openai | anthropic | gemini")
    ap.add_argument("--cloud-model", default=None)
    ap.add_argument(
        "--allow-cloud", action="store_true", help="permit sending synthetic documents to a cloud provider"
    )
    ap.add_argument("--out", type=Path, default=ROOT / "results")
    ap.add_argument("--raw-out", type=Path, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--verbose", "-v", action="store_true")
    args = ap.parse_args(argv)
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    for m in modes:
        if m not in MODES:
            ap.error(f"unknown mode {m}")

    if args.raw_out:  # child: run exactly one mode in this process (isolated peak memory)
        args.raw_out.write_text(json.dumps(run_mode(modes[0], args), default=str), encoding="utf-8")
        return 0

    results = []
    for m in modes:
        print(f"running mode: {m}", file=sys.stderr)
        raw = args.out / f".raw-{m}.json"
        args.out.mkdir(parents=True, exist_ok=True)
        cmd = [
            sys.executable,
            "-m",
            "benchmarks.run",
            "--modes",
            m,
            "--raw-out",
            str(raw),
            "--per-template",
            str(args.per_template),
            "--ocr-per-template",
            str(args.ocr_per_template),
            "--seed",
            str(args.seed),
        ]
        if args.templates:
            cmd += ["--templates", ",".join(args.templates)]
        for flag in ("local_provider", "local_model", "cloud_provider", "cloud_model"):
            if getattr(args, flag):
                cmd += ["--" + flag.replace("_", "-"), getattr(args, flag)]
        if args.allow_cloud:
            cmd.append("--allow-cloud")
        if args.verbose:
            cmd.append("--verbose")
        subprocess.run(cmd, check=True, cwd=ROOT.parent)
        mode_raw = json.loads(raw.read_text(encoding="utf-8"))
        raw.unlink()
        results.append((aggregate(mode_raw), mode_raw))

    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    out_dir = args.out / stamp
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "config": {
            "seed": args.seed,
            "per_template": args.per_template,
            "ocr_per_template": args.ocr_per_template,
            "templates": args.templates or TEMPLATES,
            "modes": modes,
        },
        "environment": environment(),
        "modes": [agg for agg, _ in results],
    }
    (out_dir / "summary.json").write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    per_doc = {raw["mode"]: raw.get("documents", []) for _, raw in results}
    (out_dir / "documents.json").write_text(
        json.dumps(per_doc, indent=1, default=str) + "\n", encoding="utf-8"
    )
    md = markdown(report)
    (out_dir / "summary.md").write_text(md, encoding="utf-8")
    (args.out / "LATEST.md").write_text(
        md.rstrip()
        + f"\n\nFull data: `{stamp}/summary.json`, per-document rows: `{stamp}/documents.json`.\n",
        encoding="utf-8",
    )
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
