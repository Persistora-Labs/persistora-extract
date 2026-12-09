"""Decide the Phase 2 customer gate from measured pilot timings and reconciliations.

    python -m benchmarks.gate --plan D:/pilot/phase2-gate.json [--out D:/pilot/phase2-gate-result.json]

The gate (ROADMAP.md, docs/pilot/HOSTED_BETA.md §7): two firms each complete two reconciled
batches, and each firm's median hands-on time per invoice is at least 30% below its manual
baseline. This script only does the arithmetic on files the operator already has; it measures
nothing and estimates nothing. A firm with missing data is "pending", never "met".

The plan is JSON; relative paths are read from the plan's folder:

    {"firms": [
      {"name": "Firm 1",
       "baseline": "firm1-baseline-timings.csv",
       "batches": [
         {"name": "November", "timings": "firm1-nov-timings.csv", "overhead_seconds": 540,
          "reconciliation": "firm1-nov-reconciliation.json", "import_verified": true},
         {"name": "December", ...}]},
      {"name": "Firm 2", ...}]}

- ``baseline``: a timesheet (benchmarks/pilot.py --timesheet) with ``manual_seconds`` for the
  invoices keyed the firm's usual way, before it used the product.
- ``timings``: the batch's timesheet with ``assisted_seconds`` per invoice (opening it in the batch
  to approving it).
- ``overhead_seconds``: the batch's hands-on time outside single invoices (upload, export, the
  import, fixing what the import refused). It is shared equally over the batch's timed invoices.
- ``reconciliation``: ``benchmarks.reconcile --out`` for the batch; it must say ``passed``.
- ``import_verified``: the operator confirms the approved bills were imported into the firm's
  test company with counts, totals and currencies compared (PILOT_BENCHMARK.md §6).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any

from benchmarks.pilot import PilotError, load_timings

TARGET_REDUCTION = 0.30
FIRMS_REQUIRED = 2
BATCHES_REQUIRED = 2
MIN_BASELINE = 20


def _path(base: Path, value: Any, what: str) -> Path | None:
    if not value:
        return None
    p = Path(value)
    p = p if p.is_absolute() else base / p
    if not p.is_file():
        raise PilotError(f"{what}: {p} not found")
    return p


def _batch(base: Path, firm: str, b: dict[str, Any]) -> dict[str, Any]:
    name = str(b.get("name") or "batch")
    where = f"{firm} / {name}"
    out: dict[str, Any] = {"name": name, "missing": []}
    timings = _path(base, b.get("timings"), f"{where} timings")
    assisted = (
        [t["assisted"] for t in load_timings(timings).values() if t["assisted"] is not None]
        if timings
        else []
    )
    out["invoices_timed"] = len(assisted)
    if not assisted:
        out["missing"].append("assisted timings")
    overhead = b.get("overhead_seconds")
    if overhead is None:
        out["missing"].append("batch overhead seconds")
        overhead = 0.0
    if float(overhead) < 0:
        raise PilotError(f"{where}: overhead_seconds cannot be negative")
    share = float(overhead) / len(assisted) if assisted else 0.0
    out["overhead_seconds"] = float(overhead)
    out["per_invoice"] = [a + share for a in assisted]
    rec_path = _path(base, b.get("reconciliation"), f"{where} reconciliation")
    if rec_path is None:
        out["reconciled"] = None
        out["missing"].append("reconciliation")
    else:
        out["reconciled"] = bool(json.loads(rec_path.read_text(encoding="utf-8")).get("passed"))
    verified = b.get("import_verified")
    out["import_verified"] = verified if isinstance(verified, bool) else None
    if out["import_verified"] is None:
        out["missing"].append("import verification")
    return out


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 1) if values else None


def firm_result(base: Path, firm: dict[str, Any]) -> dict[str, Any]:
    name = str(firm.get("name") or "firm")
    baseline = _path(base, firm.get("baseline"), f"{name} baseline")
    manual = (
        [t["manual"] for t in load_timings(baseline).values() if t["manual"] is not None] if baseline else []
    )
    batches = [_batch(base, name, b) for b in firm.get("batches") or []]
    assisted = [v for b in batches for v in b["per_invoice"]]
    m_manual, m_assisted = _median(manual), _median(assisted)
    reduction = round(1 - m_assisted / m_manual, 3) if m_manual and m_assisted is not None else None
    good_batches = [b for b in batches if b["reconciled"] and b["import_verified"]]
    notes: list[str] = []
    if not manual:
        notes.append("no manual baseline")
    elif len(manual) < MIN_BASELINE:
        notes.append(f"baseline rests on {len(manual)} invoices (fewer than {MIN_BASELINE})")
    for b in batches:
        if b["missing"]:
            notes.append(f"{b['name']}: missing {', '.join(b['missing'])}")
        if b["reconciled"] is False:
            notes.append(f"{b['name']}: reconciliation failed")
        if b["import_verified"] is False:
            notes.append(f"{b['name']}: import not verified")
    if len(batches) < BATCHES_REQUIRED:
        notes.append(f"{len(batches)} of {BATCHES_REQUIRED} batches recorded")

    failed = any(b["reconciled"] is False or b["import_verified"] is False for b in batches)
    incomplete = (
        not manual
        or len(good_batches) < BATCHES_REQUIRED
        or any(b["missing"] for b in batches)
        or reduction is None
    )
    if failed:
        status = "not met"
    elif incomplete:
        status = "pending"
    else:
        status = "met" if reduction >= TARGET_REDUCTION else "not met"  # type: ignore[operator]
    return {
        "firm": name,
        "status": status,
        "baseline_invoices": len(manual),
        "median_manual_seconds": m_manual,
        "assisted_invoices": len(assisted),
        "median_assisted_seconds": m_assisted,
        "reduction": reduction,
        "batches": [
            {k: v for k, v in b.items() if k != "per_invoice"} | {"median_seconds": _median(b["per_invoice"])}
            for b in batches
        ],
        "notes": notes,
    }


def decide(plan: dict[str, Any], base: Path) -> dict[str, Any]:
    firms = [firm_result(base, f) for f in plan.get("firms") or []]
    met = [f for f in firms if f["status"] == "met"]
    if len(met) >= FIRMS_REQUIRED:
        gate = "met"
    elif len(firms) >= FIRMS_REQUIRED and all(f["status"] == "not met" for f in firms):
        gate = "not met"
    else:
        gate = "pending"
    return {
        "gate": gate,
        "target_reduction": TARGET_REDUCTION,
        "firms_required": FIRMS_REQUIRED,
        "batches_required_per_firm": BATCHES_REQUIRED,
        "firms": firms,
    }


def text_report(r: dict[str, Any]) -> str:
    lines = [f"Phase 2 customer gate: {r['gate'].upper()}"]
    for f in r["firms"]:
        red = "-" if f["reduction"] is None else f"{f['reduction']:.0%}"
        lines.append(
            f"- {f['firm']}: {f['status']}; median manual {f['median_manual_seconds']} s "
            f"({f['baseline_invoices']} invoices), median assisted {f['median_assisted_seconds']} s "
            f"({f['assisted_invoices']} invoices, batch overhead included), reduction {red}"
        )
        for b in f["batches"]:
            lines.append(
                f"  - {b['name']}: {b['invoices_timed']} timed, median {b['median_seconds']} s, "
                f"reconciled {b['reconciled']}, import verified {b['import_verified']}"
            )
        lines.extend(f"  ! {n}" for n in f["notes"])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m benchmarks.gate", description=__doc__.split("\n\n")[0])
    ap.add_argument("--plan", type=Path, required=True, help="the gate plan (JSON), see the module docstring")
    ap.add_argument("--out", type=Path, help="also write the result as JSON here")
    a = ap.parse_args(argv)
    try:
        plan = json.loads(a.plan.read_text(encoding="utf-8"))
        result = decide(plan, a.plan.resolve().parent)
    except (OSError, ValueError, PilotError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(text_report(result))
    if a.out:
        a.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0 if result["gate"] == "met" else 1


if __name__ == "__main__":
    sys.exit(main())
