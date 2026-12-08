"""CSV reconciliation (benchmarks/reconcile.py): exported rows against confirmed invoices, on
made-up exports. The full workflow (tests/integration/test_customer_workflow.py) runs it on the
exports of a real batch."""

import json

import pytest

from benchmarks import reconcile
from benchmarks.pilot import PilotError

TRUTH = {
    "a.pdf": {
        "vendor_name": "Larkspur Paper & Print Co.",
        "invoice_number": "LPP-2041",
        "invoice_date": "2026-11-01",
        "tax": 38.84,
        "total_amount": 509.64,
    },
    "b.pdf": {
        "vendor_name": "Harbor & Pine Supply Co.",
        "invoice_number": "HPS-2048",
        "invoice_date": "2026-11-04",
        "tax": 91.56,
        "total_amount": 1201.36,
        "currency": "EUR",
    },
}
ACCOUNTING = reconcile.Columns.for_profile("accounting")
HEADER = ",".join(ACCOUNTING.header)


def row(vendor, number, date, currency, total, doc, tax="", subtotal=""):
    return f'"{vendor}",{number},{date},,{currency},{subtotal},{tax},{total},6100,,,{doc},ext_{doc[0]}'


def csv(*rows: str) -> bytes:
    return ("\n".join([HEADER, *rows]) + "\n").encode()


GOOD = csv(
    row("Larkspur Paper & Print Co.", "LPP-2041", "2026-11-01", "USD", "509.64", "a.pdf", tax="38.84"),
    row("Harbor & Pine Supply Co.", "HPS-2048", "2026-11-04", "EUR", "1201.36", "b.pdf", tax="91.56"),
)
SUMMARY = {
    "included": [{"filename": "a.pdf"}, {"filename": "b.pdf"}],
    "excluded": [{"filename": "resent_b.pdf", "reason": "Unresolved likely duplicate of b.pdf"}],
}


def run(files, **kw):
    kw.setdefault("default_currency", "USD")
    return reconcile.reconcile(files, TRUTH, ACCOUNTING, **kw)


def failed(report):
    return {c["check"] for c in report["checks"] if not c["ok"]}


def test_a_clean_export_reconciles_per_currency():
    rep = run([("nov.csv", GOOD)], summaries=[SUMMARY], duplicates={"resent_b.pdf": "b.pdf"})
    assert rep["passed"], failed(rep)
    assert rep["accepted_rows"] == 2
    assert rep["totals"] == {
        "EUR": {"exported": "1201.36", "confirmed": "1201.36"},
        "USD": {"exported": "509.64", "confirmed": "509.64"},
    }


def test_a_wrong_amount_a_wrong_currency_and_a_total_mismatch_fail():
    bad = csv(
        row("Larkspur Paper & Print Co.", "LPP-2041", "2026-11-01", "GBP", "509.46", "a.pdf", tax="38.84"),
        row("Harbor & Pine Supply Co.", "HPS-2048", "2026-11-04", "EUR", "1201.36", "b.pdf", tax="91.56"),
    )
    rep = run([("nov.csv", bad)])
    assert not rep["passed"]
    assert "every exported value equals the confirmed value" in failed(rep)
    assert "per currency, exported totals equal confirmed totals" in failed(rep)
    wrong = next(c for c in rep["checks"] if c["check"] == "every exported value equals the confirmed value")[
        "detail"
    ]
    assert {(w["document"], w["field"]) for w in wrong} == {("a.pdf", "currency"), ("a.pdf", "total_amount")}


def test_duplicates_and_double_posting_are_caught():
    resent = row(
        "Harbor & Pine Supply Co.", "HPS-2048", "2026-11-04", "EUR", "1201.36", "resent_b.pdf", tax="91.56"
    )
    rep = run([("nov.csv", GOOD), ("dec.csv", csv(resent))], duplicates={"resent_b.pdf": "b.pdf"})
    assert "no known duplicate is exported" in failed(rep)
    # The same invoice under another name, not known as a duplicate: booked twice.
    renamed = resent.replace("resent_b.pdf", "a.pdf")
    rep = run([("nov.csv", GOOD), ("dec.csv", csv(renamed))])
    assert "no invoice is exported twice (same document, or same supplier and invoice number)" in failed(rep)


def test_completeness_needs_a_reason_for_every_invoice_left_out():
    only_a = csv(
        row("Larkspur Paper & Print Co.", "LPP-2041", "2026-11-01", "USD", "509.64", "a.pdf", tax="38.84")
    )
    rep = run(
        [("nov.csv", only_a)],
        summaries=[{"included": [{"filename": "a.pdf"}, {"filename": "b.pdf"}], "excluded": []}],
    )
    assert "every invoice in the batches is exported or left out with a reason" in failed(rep)
    held = {
        "included": [{"filename": "a.pdf"}],
        "excluded": [{"filename": "b.pdf", "reason": "Missing account code"}],
    }
    rep = run([("nov.csv", only_a)], summaries=[held])
    assert rep["passed"], failed(rep)
    assert rep["left_out"] == {"b.pdf": "Missing account code"}
    # The duplicate's summary must say why it was left out.
    rep = run(
        [("nov.csv", GOOD)],
        summaries=[{**SUMMARY, "excluded": [{"filename": "resent_b.pdf", "reason": "Missing tax"}]}],
        duplicates={"resent_b.pdf": "b.pdf"},
    )
    assert "duplicate resent_b.pdf is left out for a duplicate reason" in failed(rep)


def test_header_must_be_the_profiles_and_cells_lose_their_formula_guard():
    rep = run([("nov.csv", GOOD.replace(b"supplier_name", b"vendor"))])
    assert "nov.csv: header is the 'accounting' profile's" in failed(rep)
    truth = {"a.pdf": {**TRUTH["a.pdf"], "vendor_name": "=Larkspur"}}
    guarded = csv(row("'=Larkspur", "LPP-2041", "2026-11-01", "USD", "509.64", "a.pdf", tax="38.84"))
    rep = reconcile.reconcile([("nov.csv", guarded)], truth, ACCOUNTING, default_currency="USD")
    assert rep["passed"], failed(rep)


def test_approved_profile_and_custom_profiles(tmp_path):
    approved = reconcile.Columns.for_profile("approved")
    assert approved.header[:3] == ["vendor_name", "invoice_number", "invoice_date"]
    profiles = tmp_path / "profiles.json"
    profiles.write_text(json.dumps({"profiles": [{
        "name": "firm-bills",
        "columns": [{"header": "Supplier", "source": "vendor_name"}, {"header": "Bill No", "source": "invoice_number"},
                    {"header": "Bill Date", "source": "invoice_date"}, {"header": "Amount", "source": "total_amount"}],
        "date_format": "DD/MM/YYYY",
    }]}), encoding="utf-8")  # fmt: skip
    firm = reconcile.Columns.for_profile("firm-bills", profiles)
    content = b"Supplier,Bill No,Bill Date,Amount\nLarkspur Paper & Print Co.,LPP-2041,01/11/2026,509.64\n"
    # No document column: rows are matched by invoice number.
    rep = reconcile.reconcile([("bills.csv", content)], {"a.pdf": TRUTH["a.pdf"]}, firm)
    assert rep["passed"], failed(rep)
    with pytest.raises(PilotError, match="unknown export profile"):
        reconcile.Columns.for_profile("nope")


def test_cli_exit_code(tmp_path):
    (tmp_path / "nov.csv").write_bytes(GOOD)
    (tmp_path / "truth.json").write_text(
        json.dumps({"invoices": [{"file": f, **v} for f, v in TRUTH.items()]}), encoding="utf-8"
    )
    args = [
        "--truth",
        str(tmp_path / "truth.json"),
        "--csv",
        str(tmp_path / "nov.csv"),
        "--default-currency",
        "usd",
        "--out",
        str(tmp_path / "out"),
    ]
    assert reconcile.main(args) == 0
    assert (
        json.loads((tmp_path / "out" / "reconciliation.json").read_text(encoding="utf-8"))["passed"] is True
    )
    (tmp_path / "nov.csv").write_bytes(GOOD.replace(b"509.64", b"509.65"))
    assert reconcile.main(args) == 1
