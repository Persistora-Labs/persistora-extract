"""The Phase 2 gate arithmetic (benchmarks/gate.py), on made-up timings only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks import gate
from benchmarks.pilot import PilotError


def _timesheet(path: Path, column: str, seconds: list[float]) -> str:
    rows = ["file,manual_seconds,assisted_seconds,reviewer,notes"]
    for i, s in enumerate(seconds):
        manual, assisted = (s, "") if column == "manual" else ("", s)
        rows.append(f"inv{i:02d}.pdf,{manual},{assisted},,")
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path.name


def _firm(tmp: Path, name: str, manual: float, assisted: float, *, passed=True, verified=True, overhead=100):
    slug = name.lower().replace(" ", "")
    baseline = _timesheet(tmp / f"{slug}-base.csv", "manual", [manual] * 20)
    batches = []
    for b in ("nov", "dec"):
        rec = tmp / f"{slug}-{b}-rec.json"
        rec.write_text(json.dumps({"passed": passed}), encoding="utf-8")
        batches.append(
            {
                "name": b,
                "timings": _timesheet(tmp / f"{slug}-{b}.csv", "assisted", [assisted] * 10),
                "overhead_seconds": overhead,
                "reconciliation": rec.name,
                "import_verified": verified,
            }
        )
    return {"name": name, "baseline": baseline, "batches": batches}


def test_gate_met_when_two_firms_reduce_time_by_30_percent(tmp_path):
    # 100 s manual; 60 s assisted + 100 s overhead over 10 invoices = 70 s: a 30% reduction.
    plan = {"firms": [_firm(tmp_path, "Firm A", 100, 60), _firm(tmp_path, "Firm B", 120, 50)]}
    r = gate.decide(plan, tmp_path)
    assert r["gate"] == "met"
    a = r["firms"][0]
    assert a["median_assisted_seconds"] == 70.0
    assert a["reduction"] == pytest.approx(0.30)
    assert a["status"] == "met"


def test_overhead_counts_against_the_firm(tmp_path):
    # 61 s + 10 s overhead share = 71 s against 100 s: 29%, not met.
    plan = {"firms": [_firm(tmp_path, "Firm A", 100, 61), _firm(tmp_path, "Firm B", 120, 50)]}
    r = gate.decide(plan, tmp_path)
    assert r["firms"][0]["status"] == "not met"
    assert r["gate"] == "pending"  # one firm met, the other did not: not two firms yet


def test_failed_reconciliation_is_not_met_and_missing_data_is_pending(tmp_path):
    bad = _firm(tmp_path, "Firm A", 100, 20, passed=False)
    partial = _firm(tmp_path, "Firm B", 100, 20)
    partial["batches"][1].pop("reconciliation")
    r = gate.decide({"firms": [bad, partial]}, tmp_path)
    assert r["firms"][0]["status"] == "not met"
    assert r["firms"][1]["status"] == "pending"
    assert any("missing reconciliation" in n for n in r["firms"][1]["notes"])
    assert r["gate"] == "pending"


def test_one_batch_or_no_baseline_is_pending(tmp_path):
    one = _firm(tmp_path, "Firm A", 100, 20)
    one["batches"] = one["batches"][:1]
    nobase = _firm(tmp_path, "Firm B", 100, 20)
    nobase.pop("baseline")
    r = gate.decide({"firms": [one, nobase]}, tmp_path)
    assert [f["status"] for f in r["firms"]] == ["pending", "pending"]
    assert r["gate"] == "pending"


def test_empty_plan_is_pending_and_missing_files_are_errors(tmp_path):
    assert gate.decide({"firms": []}, tmp_path)["gate"] == "pending"
    with pytest.raises(PilotError):
        gate.decide({"firms": [{"name": "X", "baseline": "nope.csv"}]}, tmp_path)


def test_cli_exit_codes(tmp_path, capsys):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"firms": []}), encoding="utf-8")
    assert gate.main(["--plan", str(plan), "--out", str(tmp_path / "r.json")]) == 1
    assert "PENDING" in capsys.readouterr().out
    assert json.loads((tmp_path / "r.json").read_text())["gate"] == "pending"
