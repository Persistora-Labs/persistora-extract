"""Review integrity over the API: versions, atomic approval, exact decimals, safe CSV cells.

Regression tests for:
- an approval that recorded stale values when a correction committed while it ran;
- the review ``version`` / approve ``expected_version`` contract (409 review_changed);
- the approved CSV rounding amounts with float formatting (10.005 -> 10.01) and corrections
  with more than four decimals being rounded silently;
- spreadsheet formulas hidden after a ``;`` in a cell of any CSV export.
"""

import csv
import io
import re
import threading

import pytest

from persistora_extract import review
from persistora_extract.api import routes
from tests.conftest import load_fixture, upload, wait_done
from tests.integration.test_batches import add, wait_batch

# Fictional: 650.00 + "State levy (8%)" 52.00 = 702.00, a tax wording the engine does not read.
DEMO = "invoice_missed_tax.pdf"


def extract(client) -> str:
    doc = upload(client, DEMO).json()
    job = client.post("/v1/extractions", json={"document_id": doc["id"], "template": "invoice"}).json()
    assert wait_done(client, job["id"])["status"] == "succeeded"
    return job["id"]


def correct(client, ext: str, changes: dict, reviewer: str = "Dana"):
    return client.post(
        f"/v1/extractions/{ext}/review/corrections", json={"changes": changes, "reviewer": reviewer}
    )


def approve(client, ext: str, **body):
    return client.post(
        f"/v1/extractions/{ext}/review/approve",
        json={"reviewer": "Dana", "acknowledge_issues": True, **body},
    )


def values_before_each_approval(rev: dict) -> list[tuple[dict, dict]]:
    """Replay the history: (values current just before the approval, values it recorded)."""
    current = {f["path"]: f["original_value"] for f in rev["fields"]}
    out = []
    for h in rev["history"]:
        if h["kind"] == "correction":
            current[h["field"]] = h["new_value"]
        elif h["kind"] == "approval":
            out.append(({k: current.get(k) for k in h["values"]}, h["values"]))
    return out


# --- version and expected_version ------------------------------------------------------------


def test_review_version_counts_review_events_and_guards_approval(client):
    ext = extract(client)
    rev = client.get(f"/v1/extractions/{ext}/review").json()
    assert rev["version"] == 0

    r = correct(client, ext, {"tax": "52.00"})
    assert r.status_code == 200 and r.json()["version"] == 1
    assert correct(client, ext, {"account_code": "6100"}).json()["version"] == 2

    # Someone approves what they saw at version 1: the review changed since, nothing is recorded.
    r = approve(client, ext, expected_version=1)
    assert r.status_code == 409, r.text
    err = r.json()["error"]
    assert err["code"] == "review_changed" and err["details"] == {"current_version": 2}
    rev = client.get(f"/v1/extractions/{ext}/review").json()
    assert rev["status"] == "in_review" and rev["version"] == 2
    assert [h["kind"] for h in rev["history"]] == ["correction", "correction"]

    r = approve(client, ext, expected_version=2)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved" and r.json()["version"] == 3
    # Without expected_version, approval behaves as before (approving again records nothing).
    assert approve(client, ext).json()["version"] == 3


# --- atomic approval -------------------------------------------------------------------------


def _race(client, monkeypatch, ext: str) -> dict:
    """While approve() runs (after it read the values), another reviewer saves a correction."""
    original = review.snapshot
    seen: dict = {}

    def racing_snapshot(data, fields):
        snap = original(data, fields)
        monkeypatch.setattr(review, "snapshot", original)

        def other_reviewer():
            seen["correction"] = correct(client, ext, {"total_amount": "2830.00"}, reviewer="Sam")

        t = threading.Thread(target=other_reviewer)
        t.start()
        t.join(timeout=1.5)  # without a lock the correction commits now, before the approval
        seen["thread"] = t
        return snap

    monkeypatch.setattr(review, "snapshot", racing_snapshot)
    return seen


def test_a_correction_during_approval_never_leaves_stale_values_approved(client, monkeypatch):
    ext = extract(client)
    assert correct(client, ext, {"tax": "52.00"}).status_code == 200
    seen = _race(client, monkeypatch, ext)

    r = approve(client, ext)
    seen["thread"].join(timeout=60)
    assert r.status_code in (200, 409), r.text
    assert seen["correction"].status_code == 200, seen["correction"].text

    rev = client.get(f"/v1/extractions/{ext}/review").json()
    total = next(f for f in rev["fields"] if f["path"] == "total_amount")
    assert total["value"] == 2830.0  # the other reviewer's correction is kept
    # Every recorded approval holds the values that were current when it was recorded.
    for before, approved in values_before_each_approval(rev):
        assert before == approved
    # The correction came after the approval, so the invoice is not approved with stale values.
    assert rev["status"] != "approved" or rev["approval"]["values"]["total_amount"] == 2830.0


def test_without_the_row_lock_the_racing_approval_fails_with_review_changed(client, monkeypatch):
    # The approval re-checks the review after recording itself: a correction that committed in
    # between makes it fail and nothing is approved (defence if the lock were not taken).
    monkeypatch.setattr(routes, "_lock_review", lambda *a, **k: None)
    ext = extract(client)
    assert correct(client, ext, {"tax": "52.00"}).status_code == 200
    seen = _race(client, monkeypatch, ext)

    r = approve(client, ext)
    seen["thread"].join(timeout=60)
    assert seen["correction"].status_code == 200
    assert r.status_code == 409, r.text
    assert r.json()["error"]["code"] == "review_changed"
    assert r.json()["error"]["details"] == {"current_version": 2}
    rev = client.get(f"/v1/extractions/{ext}/review").json()
    assert rev["status"] == "in_review" and rev["approval"] is None
    assert [h["kind"] for h in rev["history"]] == ["correction", "correction"]


# --- exact decimals --------------------------------------------------------------------------


def test_approved_csv_keeps_every_decimal(client):
    ext = extract(client)
    r = correct(client, ext, {"subtotal": "650.005", "tax": 52.675, "total_amount": "702.68"})
    assert r.status_code == 200, r.text
    assert approve(client, ext).status_code == 200
    [row] = list(csv.DictReader(io.StringIO(client.get(f"/v1/extractions/{ext}/review/export").text)))
    assert (row["subtotal"], row["tax"], row["total_amount"]) == ("650.005", "52.675", "702.68")


@pytest.mark.parametrize("value", ["12.34567", 12.34567, "0.00001", 0.1 + 0.2])
def test_corrections_with_more_than_four_decimals_are_rejected(client, value):
    ext = extract(client)
    r = correct(client, ext, {"tax": value})
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] == "invalid_value"
    assert r.json()["error"]["details"]["field"] == "tax"
    assert client.get(f"/v1/extractions/{ext}/review").json()["history"] == []


def test_four_decimals_are_accepted_as_entered(client):
    ext = extract(client)
    r = correct(client, ext, {"tax": "52.1234"})
    assert (
        r.status_code == 200 and next(f for f in r.json()["fields"] if f["path"] == "tax")["value"] == 52.1234
    )


# --- formula injection after a ";" -------------------------------------------------------------

_TRIGGER = re.compile(r"^\s*[=+\-@]")
_PLAIN_NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")


def assert_no_formula(content: str) -> None:
    for delimiter in (",", ";"):
        for record in csv.reader(io.StringIO(content), delimiter=delimiter):
            for cell in record:
                assert not _TRIGGER.match(cell) or _PLAIN_NUMBER.match(cell.strip()), (delimiter, cell)


def test_no_export_hides_a_formula_after_a_semicolon(client):
    batch = client.post("/v1/batches", json={"name": "Maple;=1+1;Bakery"}).json()
    item = add(client, batch["id"], DEMO, load_fixture(DEMO)).json()
    wait_batch(client, batch["id"])
    ext = item["extraction_id"]
    assert (
        correct(
            client,
            ext,
            {
                "vendor_name": "Maple;=1+1;Bakery",
                "invoice_number": "INV;  @SUM(A1)",
                "tax": "52.00",
                "currency": "USD",
                "account_code": "6100;-2+3",
                "description": "Flour\t=cmd|' /C calc'!A0",
            },
        ).status_code
        == 200
    )
    assert approve(client, ext, reviewer="Dana;=HYPERLINK(1)").status_code == 200

    exports = {
        "extraction CSV": client.get(f"/v1/extractions/{ext}/export", params={"format": "csv"}),
        "approved CSV": client.get(f"/v1/extractions/{ext}/review/export"),
        "batch CSV": client.get(f"/v1/batches/{batch['id']}/export"),
        "accounting CSV": client.get(f"/v1/batches/{batch['id']}/export", params={"profile": "accounting"}),
    }
    for name, r in exports.items():
        assert r.status_code == 200, (name, r.text)
        assert_no_formula(r.text)
        assert '"Maple;\'=1+1;Bakery"' in r.text, name  # quoted, and the formula part neutralised

    summary = client.get(f"/v1/batches/{batch['id']}/export/summary", params={"profile": "accounting"}).json()
    modified = {c["column"] for c in summary["modified_cells"]}
    assert {"supplier_name", "invoice_number", "account_code", "description"} <= modified


def test_negative_amounts_stay_numbers_in_the_csv(client):
    ext = extract(client)
    assert (
        correct(client, ext, {"tax": "-52.00", "total_amount": "-702.00", "subtotal": "-650.00"}).status_code
        == 200
    )
    assert approve(client, ext).status_code == 200
    [row] = list(csv.DictReader(io.StringIO(client.get(f"/v1/extractions/{ext}/review/export").text)))
    assert (row["subtotal"], row["tax"], row["total_amount"]) == ("-650.00", "-52.00", "-702.00")
    cells = {
        r[0]: r[1]
        for r in csv.reader(io.StringIO(client.get(f"/v1/extractions/{ext}/export?format=csv").text))
    }
    assert cells["total_amount"] == "-702.0"
