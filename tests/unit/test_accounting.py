"""Accounting export profiles: mapping, exact amounts, dates, escaping, profile files."""

import csv
import io
import json
from pathlib import Path

import pytest

from persistora_extract import accounting as acc

VALUES = {
    "vendor_name": "Larkspur Paper & Print Co.",
    "invoice_number": "000123",
    "invoice_date": "2026-11-03",
    "due_date": "2026-12-03",
    "currency": "USD",
    "subtotal": 650.0,
    "tax": 52.1,
    "total_amount": 702.1,
    "account_code": "6100",
    "tax_code": "TAX",
    "description": "Paper, November",
}
META = {
    "document": "inv.pdf",
    "extraction_id": "ext_1",
    "approved_by": "Dana",
    "approved_at": "x",
    "batch_name": "Nov",
}


@pytest.mark.parametrize(
    ("value", "places", "expected"),
    [
        (52.1, 2, "52.10"),
        (702, 2, "702.00"),
        (-3.5, 2, "-3.50"),
        (1500, 0, "1500"),
        (12.345, 3, "12.345"),
        (0.1, None, "0.10"),  # unknown currency: as many decimals as the value, at least two
        (12.3456, None, "12.3456"),
        (123456789.12, 2, "123456789.12"),
    ],
)
def test_format_amount_is_exact(value, places, expected):
    assert acc.format_amount(value, places) == expected


@pytest.mark.parametrize(("value", "places"), [(12.345, 2), (1500.5, 0), (0.001, 2)])
def test_format_amount_never_rounds(value, places):
    with pytest.raises(acc.Unexportable, match="decimals"):
        acc.format_amount(value, places)


@pytest.mark.parametrize("value", [None, "12.00", True, float("nan"), float("inf")])
def test_format_amount_needs_a_number(value):
    with pytest.raises(acc.Unexportable):
        acc.format_amount(value, 2)


@pytest.mark.parametrize(
    ("currency", "places"),
    [("USD", 2), ("JPY", 0), ("KWD", 3), ("CLF", 4), ("EUR", 2), (None, None), ("usd", None)],
)
def test_decimals_follow_the_currency(currency, places):
    assert acc.decimals_for(acc.GENERIC, currency) == places


def test_problems_lists_every_reason():
    values = {
        **VALUES,
        "account_code": None,
        "currency": "JPY",
        "total_amount": 702.1,
        "invoice_date": "03/11/2026",
    }
    found = acc.problems(acc.GENERIC, values)
    assert "Account code is required by this export and is empty" in found
    assert any(p.startswith("Total 702.1 has 1 decimals; this export allows 0") for p in found)
    assert any(p.startswith("Invoice date '03/11/2026' is not a date") for p in found)
    assert acc.problems(acc.GENERIC, VALUES) == []


def test_an_approval_from_before_the_accounting_fields_must_be_renewed():
    old = {
        k: VALUES[k]
        for k in ("vendor_name", "invoice_number", "invoice_date", "subtotal", "tax", "total_amount")
    }
    found = acc.problems(acc.GENERIC, old, snapshot=True)
    assert any("Currency was not part of the review" in p for p in found)
    assert any("Account code was not part of the review" in p for p in found)


def test_row_keeps_text_exact_and_neutralises_formulas():
    values = {**VALUES, "vendor_name": '=HYPERLINK("x")', "description": 'Café "Zürich", 2 lines\nok'}
    row, prefixed = acc.build_row(acc.GENERIC, values, META)
    header = acc.GENERIC.header
    cells = dict(zip(header, row, strict=True))
    assert cells["supplier_name"] == '\'=HYPERLINK("x")' and prefixed == ["supplier_name"]
    assert cells["invoice_number"] == "000123"  # text, leading zeros kept
    assert (
        cells["subtotal"] == "650.00" and cells["tax_amount"] == "52.10" and cells["total_amount"] == "702.10"
    )
    plan = acc.AccountingPlan(profile=acc.GENERIC, rows=[row])
    parsed = list(csv.reader(io.StringIO(plan.csv().decode("utf-8"))))
    assert parsed[0] == header
    assert dict(zip(header, parsed[1], strict=True))["description"] == 'Café "Zürich", 2 lines\nok'


def test_negative_amounts_are_numbers_not_formulas():
    row, prefixed = acc.build_row(
        acc.GENERIC, {**VALUES, "total_amount": -12.5, "subtotal": -12.5, "tax": 0}, META
    )
    assert "-12.50" in row and prefixed == []


PROFILE = {
    "name": "firm_bills",
    "label": "Firm bill import",
    "columns": [
        {"header": "Supplier", "source": "vendor_name"},
        {"header": "Bill no", "source": "invoice_number"},
        {"header": "Bill date", "source": "invoice_date"},
        {"header": "Amount", "source": "total_amount"},
        {"header": "Account", "source": "account_code"},
        {"header": "Status", "value": "DRAFT"},
        {"header": "Client", "source": "client_name"},
    ],
    "required": ["vendor_name", "invoice_number", "account_code", "total_amount"],
    "date_format": "DD/MM/YYYY",
    "amount_decimals": 2,
    "bom": True,
}


def test_profile_file_maps_columns_dates_and_constants(tmp_path):
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps({"profiles": [PROFILE]}), encoding="utf-8")
    profiles = acc.load_profiles(path)
    assert list(profiles) == ["accounting", "firm_bills"]
    p = profiles["firm_bills"]
    row, _ = acc.build_row(p, VALUES, {**META, "client_name": "Juniper Street Bakery"})
    assert row == [
        "Larkspur Paper & Print Co.",
        "000123",
        "03/11/2026",
        "702.10",
        "6100",
        "DRAFT",
        "Juniper Street Bakery",
    ]
    assert acc.AccountingPlan(profile=p, rows=[row]).csv().startswith(b"\xef\xbb\xbfSupplier,")
    assert "Compatible only once a real import" in p.compatibility_note
    assert p.to_dict()["verified_import"] is False


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"name": "accounting"}, "built in"),
        ({"name": "Bad Name"}, "lowercase"),
        ({"columns": []}, "non-empty"),
        ({"columns": [{"header": "A", "source": "iban"}]}, "unknown source"),
        ({"columns": [{"header": "A", "source": "vendor_name", "value": "x"}]}, "exactly one"),
        ({"columns": [{"header": "A", "source": "vendor_name"}, {"header": "A", "source": "tax"}]}, "unique"),
        ({"required": ["document"]}, "required"),
        ({"date_format": "D/M/Y"}, "date_format"),
        ({"amount_decimals": 7}, "amount_decimals"),
        ({"bom": "yes"}, "bom"),
        ({"posting": "auto"}, "unknown keys"),
        ({"verified_import": True}, "verified_import"),
        ({"verified_import": {"date": "2027-01-15", "system": "Xero"}}, "non-empty"),
        ({"verified_import": {"date": "15/01/2027", "system": "Xero", "note": "x"}}, "YYYY-MM-DD"),
        (
            {"verified_import": {"date": "2027-01-15", "system": "Xero", "note": "x", "by": "me"}},
            "verified_import",
        ),
    ],
)
def test_invalid_profiles_are_refused(change, message):
    with pytest.raises(acc.ProfileError, match=message):
        acc.parse_profile({**PROFILE, **change})


def test_unreadable_profile_file(tmp_path):
    with pytest.raises(acc.ProfileError, match="cannot read"):
        acc.load_profiles(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text(
        '{"profiles": [' + json.dumps(PROFILE) + "," + json.dumps(PROFILE) + "]}", encoding="utf-8"
    )
    with pytest.raises(acc.ProfileError, match="defined twice"):
        acc.load_profiles(bad)


def test_the_documented_example_profile_file_is_valid():
    path = Path(__file__).resolve().parents[2] / "docs" / "exports" / "accounting-profile.example.json"
    profiles = acc.load_profiles(path)
    p = profiles["firm-bills"]
    assert p.header[0] == "Supplier" and p.date_format == "DD/MM/YYYY"
    assert p.to_dict()["verified_import"] is False


def test_a_profile_is_verified_only_with_a_dated_record_of_the_import():
    """The app labels an export "generic CSV" until its profile records a checked import."""
    assert acc.parse_profile({**PROFILE, "verified_import": None}).to_dict()["verified_import"] is False
    record = {
        "date": "2027-01-15",
        "system": "Xero Standard (AU)",
        "note": "30 bills into a test company; reconciled",
    }
    d = acc.parse_profile({**PROFILE, "verified_import": record}).to_dict()
    assert d["verified_import"] is True and d["verification"] == record
    assert acc.GENERIC.to_dict()["verified_import"] is False and acc.GENERIC.to_dict()["verification"] is None
