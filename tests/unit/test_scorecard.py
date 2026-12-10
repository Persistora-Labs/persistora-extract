"""Pilot batch scorecard (benchmarks/scorecard.py): an approved export against a made-up report of
imported bills. The rehearsal (scripts/pilot_rehearsal.py) runs it on a real batch's export."""

import json
from decimal import Decimal

import pytest

from benchmarks import scorecard
from benchmarks.pilot import PilotError
from benchmarks.reconcile import Columns

ACCOUNTING = Columns.for_profile("accounting")
COLS = "vendor_name=Contact,invoice_number=Reference,currency=Currency,total_amount=Total,tax=Tax"


def export_csv(*rows: tuple[str, str, str, str, str]) -> bytes:
    """rows: (vendor, number, currency, tax, total); document = the number + .pdf."""
    head = ",".join(ACCOUNTING.header)
    lines = [f'"{v}",{n},2026-11-01,,{c},,{t},{tot},6100,,,{n}.pdf,ext_{n}' for v, n, c, t, tot in rows]
    return ("\n".join([head, *lines]) + "\n").encode()


def report_csv(*rows: tuple[str, str, str, str, str]) -> bytes:
    lines = ["Contact,Reference,Currency,Tax,Total,Status"]
    lines += [f'"{v}",{n},{c},{t},"{tot}",Draft' for v, n, c, t, tot in rows]
    return ("\n".join(lines) + "\n").encode()


ROWS = [
    ("Larkspur Paper & Print Co.", "LPP-2041", "USD", "38.84", "509.64"),
    ("Harbor & Pine Supply Co.", "HPS-2048", "USD", "91.56", "1201.36"),
    ("Kestrel Engineering Ltd", "KE-2055", "EUR", "197.44", "1184.64"),
]


def run(export_rows, report_rows, **kw):
    exported = scorecard.exported_bills(export_csv(*export_rows), ACCOUNTING, None)
    imported = scorecard.imported_bills(report_csv(*report_rows), scorecard.parse_columns(COLS), None)
    return scorecard.score(exported, imported, **kw)


def test_identical_import_reconciles():
    report = [(v, n, c, t, f"${Decimal(tot):,}") for v, n, c, t, tot in ROWS]  # "$1,201.36"
    card, details = run(ROWS, report, expected=3)
    assert card["result"] == "reconciled"
    imp = card["import"]
    assert imp["matched"] == 3 and imp["matched_by"] == {"supplier and number": 3}
    assert not any(imp["mismatches"].values())
    assert imp["currencies"] == 2 and imp["totals_equal_per_currency"]
    assert card["bills"]["exported"] == card["bills"]["imported"] == 3
    assert details["mismatches"] == {}


def test_case_and_spacing_do_not_count_as_mismatch():
    report = [("LARKSPUR  paper & print co.", "lpp-2041", "usd", "38.84", "509.64"), *ROWS[1:]]
    card, _ = run(ROWS, report)
    assert card["result"] == "reconciled"


def test_supplier_number_currency_and_total_mismatches_are_counted():
    report = [
        ("Larkspur Print", "LPP-2041", "USD", "38.84", "509.64"),  # supplier renamed by the product
        ("Harbor & Pine Supply Co.", "HPS-2O48", "USD", "91.56", "1201.36"),  # letter O for zero
        ("Kestrel Engineering Ltd", "KE-2055", "USD", "197.44", "1184.46"),  # currency and total
    ]
    card, details = run(ROWS, report)
    m = card["import"]["mismatches"]
    assert m == {"vendor_name": 1, "invoice_number": 1, "currency": 1, "total_amount": 1, "tax": 0}
    assert card["import"]["matched_by"] == {
        "number only": 1,
        "supplier and total": 1,
        "supplier and number": 1,
    }
    assert card["result"] == "not reconciled"
    assert not card["import"]["totals_equal_per_currency"]
    assert details["mismatches"]["invoice_number"][0]["imported"] == "HPS-2O48"


def test_missing_extra_and_duplicate_bills():
    report = [
        ROWS[0],
        ROWS[0],  # imported twice
        ("Quillfeather Design Studio", "QDS-2076", "USD", "0", "250.00"),  # not in the batch
        ROWS[2],
    ]  # HPS-2048 missing
    card, details = run(ROWS, report, expected=3)
    imp = card["import"]
    assert (imp["missing_from_import"], imp["extra_in_import"], imp["duplicate_in_import"]) == (1, 1, 1)
    assert details["missing_from_import"][0]["invoice_number"] == "HPS-2048"
    assert card["result"] == "not reconciled"


def test_duplicate_in_the_export_is_counted():
    card, _ = run([*ROWS, ROWS[1]], [*ROWS, ROWS[1]])
    assert card["import"]["duplicate_in_export"] == 1
    assert card["result"] == "not reconciled"


def test_fewer_bills_than_expected_is_not_a_pass():
    card, _ = run(ROWS, ROWS, expected=30)
    assert card["result"] == "reconciled, fewer bills than expected"


def test_no_import_report_is_pending_and_aggregate_has_no_names():
    exported = scorecard.exported_bills(export_csv(*ROWS), ACCOUNTING, None)
    summary = {
        "included": [{"filename": "a"}] * 3,
        "excluded": [
            {"filename": "x.pdf", "state": "failed", "reason": "Failed to process"},
            {"filename": "y.pdf", "state": "approved", "reason": "Marked as a duplicate of HPS-2048.pdf"},
            {"filename": "z.pdf", "state": "needs_review", "reason": "Not approved"},
        ],
    }
    card, _ = scorecard.score(exported, None, summary=summary, reconciliation={"passed": True})
    assert card["result"] == "import pending"
    assert card["bills"]["files_in_batch"] == 6
    assert card["bills"]["left_out_of_export"] == {"failed to read": 1, "duplicate": 1, "not approved": 1}
    text = json.dumps(card) + scorecard.markdown(card)
    for v, n, _, _, tot in ROWS:
        assert v not in text and n not in text and tot not in text
    assert "HPS-2048" not in text


def test_time_reduction_with_overheads():
    timings = {f"{i}.pdf": {"assisted": 60.0, "manual": 180.0 if i < 10 else None} for i in range(30)}
    t = scorecard.time_score(timings, assisted_overhead=900, manual_overhead=300)
    assert t["assisted_invoices_timed"] == 30 and t["manual_invoices_timed"] == 10
    assert t["median_assisted_seconds"] == 90.0  # 60 + 900/30
    assert t["median_manual_seconds"] == 210.0  # 180 + 300/10
    assert t["reduction"] == round(1 - 90 / 210, 3)
    assert scorecard.time_score(None, 0, 0) == {"measured": False}


@pytest.mark.parametrize(
    ("text", "want"),
    [("1,201.36", "1201.36"), ("$ 12.00", "12.00"), ("(12.50)", "-12.50"), ("USD 7", "7"), ("", None)],
)
def test_parse_amount(text, want):
    assert scorecard.parse_amount(text) == (Decimal(want) if want else None)


def test_bad_inputs_are_refused():
    with pytest.raises(PilotError):
        scorecard.parse_columns("vendor_name=Contact")  # no number or total
    with pytest.raises(PilotError):
        scorecard.parse_columns("supplier=Contact,invoice_number=Ref,total_amount=Total")
    with pytest.raises(PilotError):
        scorecard.imported_bills(
            report_csv(*ROWS),
            scorecard.parse_columns("vendor_name=Name,invoice_number=Reference,total_amount=Total"),
            None,
        )
    with pytest.raises(PilotError):
        scorecard.exported_bills(b"a,b\n1,2\n", ACCOUNTING, None)
    with pytest.raises(PilotError):
        scorecard.parse_amount("twelve")


def test_cli_writes_aggregate_and_private_details(tmp_path):
    (tmp_path / "export.csv").write_bytes(export_csv(*ROWS))
    (tmp_path / "report.csv").write_bytes(report_csv(*ROWS))
    out = tmp_path / "card"
    code = scorecard.main(
        [
            "--export", str(tmp_path / "export.csv"),
            "--imported", str(tmp_path / "report.csv"),
            "--imported-columns", COLS,
            "--expected", "3",
            "--out", str(out),
        ]
    )  # fmt: skip
    assert code == 0
    assert json.loads((out / "scorecard.json").read_text())["result"] == "reconciled"
    assert "Result: reconciled" in (out / "SCORECARD.md").read_text()
    assert (out / "details.json").is_file()
    assert (
        scorecard.main(["--export", str(tmp_path / "export.csv"), "--imported", str(tmp_path / "report.csv")])
        == 2
    )
