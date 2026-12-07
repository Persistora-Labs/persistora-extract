"""Possible duplicate invoices: normalisation, levels, decisions."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from persistora_extract import duplicates as dup


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Larkspur Paper & Print Co.", "larkspur paper and print"),
        ("LARKSPUR PAPER AND PRINT CO", "larkspur paper and print"),
        ("  Café  Zürich GmbH ", "cafe zurich"),
        ("Kestrel Engineering Ltd.", "kestrel engineering"),
        ("Co", ""),  # only a legal form: nothing left to compare
        (None, ""),
        (42, ""),
    ],
)
def test_normalize_vendor(raw, expected):
    assert dup.normalize_vendor(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("INV-00042", "INV42"),
        ("inv 42", "INV42"),
        ("0042", "42"),
        ("000", "0"),
        ("A-10-0", "A100"),
        ("2026/0007", "20267"),
        (None, ""),
        (7, "7"),
    ],
)
def test_normalize_number(raw, expected):
    assert dup.normalize_number(raw) == expected


def inv(ext, vendor="Larkspur Paper & Print Co.", number="LPP-2041", date="2026-11-01", total=509.64, **kw):
    return dup.Invoice(
        extraction_id=ext,
        item_id="bit_" + ext,
        batch_id=kw.get("batch", "bat_1"),
        batch_name=kw.get("batch_name", "November"),
        filename=f"{ext}.pdf",
        values={
            "vendor_name": vendor,
            "invoice_number": number,
            "invoice_date": date,
            "currency": kw.get("currency", "USD"),
            "total_amount": total,
        },
    )


def test_same_supplier_and_number_is_likely():
    a, b = inv("a"), inv("b", vendor="LARKSPUR PAPER AND PRINT", number="lpp 2041", total=1.0, date=None)
    assert dup.classify(a, b) == dup.LIKELY
    sig = {s["field"]: s["same"] for s in dup.signals(a, b)}
    assert sig == {
        "vendor_name": True,
        "invoice_number": True,
        "invoice_date": False,
        "currency": True,
        "total_amount": False,
    }


@pytest.mark.parametrize(
    ("b", "level"),
    [
        (inv("b", vendor="Other Supplier"), dup.POSSIBLE),  # same number and total, another name
        (inv("b", vendor=None, total=1.0), dup.POSSIBLE),  # same number and date, no name read
        (inv("b", vendor="Other Supplier", total=1.0, date="2026-01-01"), None),  # only the number
        (inv("b", number="LPP-9999"), dup.POSSIBLE),  # same supplier, date and total
        (inv("b", number="LPP-9999", total=10.0), None),  # same supplier and date only
        (inv("b", number=None, vendor=None), None),
    ],
)
def test_possible_and_no_match(b, level):
    assert dup.classify(inv("a"), b) == level


def ev(eid, ext, other, decision, reason="checked", reviewer="Dana"):
    return SimpleNamespace(
        id=eid,
        kind="duplicate_decision",
        extraction_id=ext,
        reviewer=reviewer,
        created_at=datetime(2026, 12, 6, tzinfo=UTC),
        new_value={"other_extraction_id": other, "decision": decision, "reason": reason},
    )


def test_find_reports_both_sides_and_decisions_resolve_the_pair():
    invoices = [
        inv("a"),
        inv("b", batch="bat_2", batch_name="December"),
        inv("c", vendor="Kestrel", number="KE-1"),
    ]
    matches = dup.find(invoices, {})
    assert [m["other"]["extraction_id"] for m in matches["a"]] == ["b"]
    assert [m["other"]["extraction_id"] for m in matches["b"]] == ["a"]
    assert matches["c"] == []
    assert dup.summary("b", matches["b"]) == {
        "likely": 1,
        "possible": 0,
        "unresolved": 1,
        "marked_duplicate_of": None,
    }

    # "b is a duplicate of a", recorded on b: both sides resolved; only b is marked.
    decisions = dup.latest_decisions([ev(1, "b", "a", dup.DUPLICATE)])
    matches = dup.find(invoices, decisions)
    assert dup.summary("b", matches["b"])["marked_duplicate_of"]["extraction_id"] == "a"
    assert dup.summary("b", matches["b"])["unresolved"] == 0
    assert dup.summary("a", matches["a"]) == {
        "likely": 1,
        "possible": 0,
        "unresolved": 0,
        "marked_duplicate_of": None,
    }

    # A later decision on the same pair replaces it.
    decisions = dup.latest_decisions(
        [ev(1, "b", "a", dup.DUPLICATE), ev(2, "a", "b", dup.NOT_DUPLICATE, "two deliveries")]
    )
    matches = dup.find(invoices, decisions)
    assert matches["a"][0]["decision"]["decision"] == dup.NOT_DUPLICATE
    assert matches["a"][0]["decision"]["reason"] == "two deliveries"
    assert dup.summary("b", matches["b"])["marked_duplicate_of"] is None


def test_unknown_decisions_and_other_events_are_ignored():
    bad = ev(1, "a", "b", "maybe")
    other_kind = SimpleNamespace(id=2, kind="correction", extraction_id="a", new_value=None)
    assert dup.latest_decisions([bad, other_kind]) == {}


def test_likely_matches_come_first():
    invoices = [inv("a"), inv("b", vendor="Other Supplier"), inv("c")]
    levels = [m["level"] for m in dup.find(invoices, {})["a"]]
    assert levels == [dup.LIKELY, dup.POSSIBLE]


@pytest.mark.parametrize(
    ("raw", "parts"),
    [
        ("INV-00042", ("INV", "42")),
        ("inv 42", ("INV", "42")),
        ("INV00042", ("INV", "42")),
        ("2025-11-5", ("2025", "11", "5")),
        ("2025-1-15", ("2025", "1", "15")),
        (None, ()),
    ],
)
def test_number_parts_keep_segment_boundaries(raw, parts):
    assert dup.number_parts(raw) == parts


def test_numbers_equal_only_without_separators_are_not_a_likely_duplicate():
    # "2025-11-5" and "2025-1-15" both fold to 2025115: two different invoices of one supplier.
    a = inv("a", vendor="Acme Ltd", number="2025-11-5", total=100.0, date="2025-11-03")
    b = inv("b", vendor="Acme Ltd", number="2025-1-15", total=250.0, date="2025-01-20")
    assert dup.classify(a, b) is None
    assert {s["field"]: s["same"] for s in dup.signals(a, b)}["invoice_number"] is False
    # With the same total (or date) as well, they are still worth a reviewer's decision.
    c = inv("c", vendor="Acme Ltd", number="2025-1-15", total=100.0, date="2025-01-20")
    assert dup.classify(a, c) == dup.LIKELY
    # Separators and leading zeros alone never hide a duplicate.
    assert (
        dup.classify(inv("d", number="INV-00042", total=1.0), inv("e", number="inv 42", date=None))
        == dup.LIKELY
    )
    assert (
        dup.classify(inv("f", number="INV00042", total=1.0), inv("g", number="INV-42", date=None))
        == dup.LIKELY
    )
