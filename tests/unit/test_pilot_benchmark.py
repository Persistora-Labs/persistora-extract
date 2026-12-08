"""The private pilot benchmark runner: inputs, scoring, where results may be written, and a
run on fictional invoices. No customer document is used anywhere in these tests."""

import json
import shutil
from pathlib import Path

import pytest

from benchmarks import pilot

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ACCEPTANCE = FIXTURES / "acceptance"
LARKSPUR = "01_larkspur-print_LPP-2041.pdf"
HARBOR = "02_harborpine_HPS-2048.pdf"
KESTREL = "03_kestrel-eng_KE-2055.pdf"


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_truth_from_csv_and_json(tmp_path):
    csv_truth = write(
        tmp_path / "truth.csv",
        "file,vendor_name,invoice_number,total_amount,currency,due_date\n"
        "a.pdf,Larkspur Paper & Print Co.,LPP-2041,509.64,usd,\n",
    )
    t = pilot.load_truth(csv_truth)
    # Only the columns present are scored; an empty cell means "not printed on the invoice".
    assert t == {
        "a.pdf": {
            "vendor_name": "Larkspur Paper & Print Co.",
            "invoice_number": "LPP-2041",
            "total_amount": 509.64,
            "currency": "USD",
            "due_date": None,
        }
    }
    # The acceptance truth file (JSON, "supplier" for the vendor) loads as it is.
    t = pilot.load_truth(ACCEPTANCE / "truth.json")
    assert t[LARKSPUR]["vendor_name"] == "Larkspur Paper & Print Co." and t[LARKSPUR]["tax"] == 38.84
    assert "due_date" not in t[LARKSPUR]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('file,total_amount\na.pdf,"1,184.64"\n', "not a plain number"),
        ("file,invoice_date\na.pdf,07/11/2026\n", "not a date as YYYY-MM-DD"),
        ("file,total_amount\na.pdf,1\na.pdf,2\n", "appears twice"),
        ("file,total_amount\n,1\n", "no file name"),
        ("file,notes\na.pdf,x\n", "no scored field"),
    ],
)
def test_bad_truth_is_refused_before_anything_runs(tmp_path, body, message):
    with pytest.raises(pilot.PilotError, match=message):
        pilot.load_truth(write(tmp_path / "truth.csv", body))


def test_outcomes():
    assert pilot.outcome("LPP-2041", "lpp-2041") == "correct"
    assert pilot.outcome(509.64, 509.64) == "correct"
    assert pilot.outcome(509.46, 509.64) == "wrong"
    assert pilot.outcome(None, 509.64) == "missing"
    assert pilot.outcome("", "x") == "missing"
    assert pilot.outcome("USD", None) == "spurious"
    assert pilot.outcome(None, None) == "absent"


def test_results_never_go_into_a_git_work_tree(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    outside = tmp_path / "pilot"
    with pytest.raises(pilot.PilotError, match="results directory .* is inside the git work tree"):
        pilot.check_locations(outside, repo / "results", fictional_docs=False)
    with pytest.raises(pilot.PilotError, match="documents folder .* is inside the git work tree"):
        pilot.check_locations(repo / "docs", outside / "out", fictional_docs=False)
    pilot.check_locations(repo / "docs", outside / "out", fictional_docs=True)
    pilot.check_locations(outside / "docs", outside / "out", fictional_docs=False)
    # This checkout is a work tree too: results next to the code are refused.
    with pytest.raises(pilot.PilotError):
        pilot.check_locations(outside, Path(pilot.__file__).parent / "results" / "pilot", fictional_docs=True)


def test_timings_report_only_what_was_measured():
    m = pilot.timing_metrics(
        {
            "a.pdf": {"manual": 180.0, "assisted": 45.0},
            "b.pdf": {"manual": 200.0, "assisted": None},
            "c.pdf": {"manual": None, "assisted": 30.0},
        }
    )
    assert m["manual_seconds"]["n"] == 2 and m["assisted_seconds"]["n"] == 2
    assert m["paired_invoices"] == 1
    assert m["paired_time_saved_share"] == 0.75 and m["paired_median_saved_seconds"] == 135.0
    assert "not timed or estimated" in m["source"]
    assert "paired_time_saved_share" not in pilot.timing_metrics(
        {"a.pdf": {"manual": 60.0, "assisted": None}}
    )


def test_a_run_on_fictional_invoices(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    for name in (LARKSPUR, HARBOR, KESTREL):
        shutil.copy(ACCEPTANCE / name, docs / name)
    shutil.copy(FIXTURES / "truncated.pdf", docs / "truncated.pdf")
    # Kestrel's confirmed total is deliberately altered here, so that the extracted (and
    # internally consistent) 1184.64 scores as a wrong total that nothing flagged. Harbor has no
    # truth row: it is listed, not processed.
    truth = write(
        tmp_path / "truth.csv",
        "file,vendor_name,invoice_number,invoice_date,due_date,currency,subtotal,tax,total_amount\n"
        f"{LARKSPUR},Larkspur Paper & Print Co.,LPP-2041,2026-11-01,2026-11-30,USD,470.80,38.84,509.64\n"
        f"{KESTREL},Kestrel Engineering Ltd,KE-2055,2026-11-07,,,987.20,197.44,1184.46\n"
        "truncated.pdf,,,,,,,,10.00\n"
        "missing.pdf,,,,,,,,1.00\n",
    )
    approved = write(
        tmp_path / "approved.csv",
        "vendor_name,invoice_number,invoice_date,subtotal,tax,total_amount,corrected_fields,approved_by,approved_at,document,extraction_id\n"
        f"Larkspur Paper & Print Co.,LPP-2041,2026-11-01,470.80,38.84,509.64,,Dana,2026-12-06T10:00:00Z,{LARKSPUR},ext_1\n"
        f"Kestrel Engineering Ltd,KE-2055,2026-11-07,987.20,197.44,1184.64,tax,Dana,2026-12-06T10:01:00Z,{KESTREL},ext_2\n",
    )
    timings = write(
        tmp_path / "timings.csv",
        f"file,manual_seconds,assisted_seconds\n{LARKSPUR},180,45\n{KESTREL},200,\n",
    )
    out = tmp_path / "results"
    assert pilot.main(
        [
            "--docs", str(docs), "--truth", str(truth), "--out", str(out), "--label", "test",
            "--approved", str(approved), "--timings", str(timings),
        ]
    ) == 0  # fmt: skip

    report = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert report["config"]["mode"] == "deterministic" and report["config"]["local_only"] is True
    assert report["unlabelled_files"] == [HARBOR] and report["truth_without_file"] == ["missing.pdf"]
    r, s = report["results"], report["results"]["summary"]
    assert s["files"] == 3 and s["processed"] == 2
    assert [f["file"] for f in s["failed"]] == ["truncated.pdf"]
    assert s["all_scored_fields_correct"] == 1
    assert s["wrong_totals"] == 1 and s["wrong_totals_not_flagged"] == [KESTREL]
    assert s["nothing_flagged_but_a_value_wrong_or_missing"] == [KESTREL]
    assert r["per_field"]["total_amount"]["wrong"] == 1
    assert r["per_field"]["total_amount"]["wrong_passed_validation"] == 1
    assert r["per_field"]["currency"] == {**r["per_field"]["currency"], "scored": 2, "accuracy": 1.0}
    assert r["per_field"]["vendor_name"]["f1"] == 1.0
    assert r["extraction_seconds"]["n"] == 3
    assert r["review"]["correction_rate"] == 0.5 and r["review"]["corrections_by_field"]["tax"] == 1
    assert r["review"]["approved_values_wrong"] == 1  # Kestrel's total, against the altered truth
    assert r["timings"]["paired_invoices"] == 1
    kestrel = next(d for d in report["invoices"] if d["file"] == KESTREL)
    assert kestrel["fields"]["total_amount"] == {
        "outcome": "wrong",
        "exact": False,
        "expected": 1184.46,
        "extracted": 1184.64,
        "validation": "valid",
        "flagged": False,
    }
    # Exact-match rates for the key fields: Kestrel's altered total is the one miss.
    assert s["exact_match_rate"]["total_amount"] == 0.5
    assert s["exact_match_rate"]["invoice_number"] == 1.0
    assert set(s["exact_match_rate"]) == {"vendor_name", "invoice_number", "currency", "tax", "total_amount"}
    assert r["per_field"]["total_amount"]["exact_matches"] == 1
    md = (out / "REPORT.md").read_text(encoding="utf-8")
    assert md.startswith("# Pilot benchmark: test")
    assert "wrong total, not flagged: " + KESTREL in md
    assert "correction rate 50.0%" in md and "(75.0% less)" in md
    assert "## Exact match, key fields" in md and "| total_amount | 2 | 50.0% (1) |" in md


def test_exact_match_is_character_for_character():
    assert pilot.exact("LPP-2041", "LPP-2041") and pilot.exact(None, None) and pilot.exact("", None)
    assert not pilot.exact("lpp-2041", "LPP-2041")  # the normalized outcome still counts it correct
    assert pilot.outcome("lpp-2041", "LPP-2041") == "correct"
    assert pilot.exact(509.64, 509.64) and not pilot.exact(509.65, 509.64)


def test_timesheet_lists_every_document_and_refuses_a_repository(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    for name in (LARKSPUR, KESTREL):
        shutil.copy(ACCEPTANCE / name, docs / name)
    sheet = tmp_path / "sheets" / "timings.csv"
    assert pilot.main(["--docs", str(docs), "--timesheet", str(sheet)]) == 0
    lines = sheet.read_text(encoding="utf-8").splitlines()
    assert lines == [
        "file,manual_seconds,assisted_seconds,reviewer,notes",
        f"{LARKSPUR},,,,",
        f"{KESTREL},,,,",
    ]
    # Filled in, it is the --timings input (extra columns are ignored).
    sheet.write_text(
        lines[0] + f"\n{LARKSPUR},120,40,Dana,\n{KESTREL},,35,Dana,blurry scan\n", encoding="utf-8"
    )
    assert pilot.load_timings(sheet) == {
        LARKSPUR: {"manual": 120.0, "assisted": 40.0},
        KESTREL: {"manual": None, "assisted": 35.0},
    }
    with pytest.raises(pilot.PilotError, match="never overwritten"):
        pilot.write_timesheet(docs, sheet)
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    with pytest.raises(pilot.PilotError, match="inside the git work tree"):
        pilot.write_timesheet(docs, repo / "timings.csv")
    with pytest.raises(SystemExit):
        pilot.main(["--docs", str(docs)])  # --truth and --out are required without --timesheet
