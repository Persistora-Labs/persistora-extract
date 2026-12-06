"""Supplier and tax on invoices: the cases the FATURA baseline got wrong, on fictional text.

Tax labels carry a rate ("Sales Tax (8%)", "GST(9%):") that must not be read as the amount;
the supplier is the letterhead, never the bill-to or ship-to party. When the engine is not
sure it still returns its best value but says why a person should check it.
"""

import pytest

from persistora_extract.extraction.deterministic import extract_deterministic, strip_qualifiers
from persistora_extract.layout import text_to_lines
from persistora_extract.models import Page, ParsedDocument
from persistora_extract.templates import get_template

SCHEMA = get_template("invoice")["schema"]


def extract(text: str) -> tuple[dict, dict]:
    doc = ParsedDocument(
        file_type="txt",
        media_type="text/plain",
        parser="test",
        page_count=1,
        pages=[Page(number=1, lines=text_to_lines(text))],
    )
    data, fields, _ = extract_deterministic(doc, SCHEMA)
    return data, {f.path: f for f in fields}


HEAD = "Larkspur Paper & Print Co.\n418 Alder Row, Brookfield, OR 97000\nbilling@larkspur-print.example\n"


@pytest.mark.parametrize(
    ("line", "tax"),
    [
        ("Sales Tax (8%): 52.00", 52.0),
        ("Sales Tax (8%)    52.00", 52.0),
        ("TAX:VAT (4.75%): 11.35 $", 11.35),
        ("GST(9%):50.56", 50.56),
        ("VAT @ 20%: 130.00", 130.0),
        ("8% Sales Tax    52.00", 52.0),
        ("Tax 8% incl.    52.00", 52.0),
        ("Tax.8%    52.00", 52.0),
        ("Sales Tax (8%)\n52.00", 52.0),
    ],
)
def test_tax_rate_in_the_label_is_not_the_amount(line, tax):
    data, fields = extract(f"{HEAD}Invoice Number: LPP-1\nSubtotal: 650.00\n{line}\nTotal Due: 702.00")
    assert data["tax"] == pytest.approx(tax)
    assert fields["tax"].evidence is not None


def test_a_rate_without_an_amount_is_missing_with_a_reason():
    data, fields = extract(f"{HEAD}Invoice Number: LPP-1\nSubtotal: 650.00\nSales Tax: 8%\nTotal Due: 702.00")
    assert data.get("tax") is None
    assert any("8%" in r and "no amount" in r for r in fields["tax"].review)


def test_a_rate_over_a_stray_fragment_is_missing_with_a_reason():
    # A receipt photo: OCR reads a smudge under "TAX 10.00 %" as "G 0 T TA". Not an amount.
    data, fields = extract(f"{HEAD}Subtotal: 650.00\nTAX 10.00 %\nG 0 T TA\nTotal Due: 715.00")
    assert data.get("tax") is None
    assert any("10.00%" in r and "no amount" in r for r in fields["tax"].review)


def test_two_different_tax_lines_are_flagged_for_review():
    data, fields = extract(f"{HEAD}Subtotal: 650.00\nGST (5%): 32.50\nPST (7%): 45.50\nTotal Due: 728.00")
    assert data["tax"] in (32.5, 45.5)
    assert fields["tax"].review, "two tax lines with different amounts must be raised to a reviewer"


def test_strip_qualifiers_returns_the_rates():
    assert strip_qualifiers(" (8%): 52.00") == (": 52.00", ["8%"])
    assert strip_qualifiers(" VAT (4.75%): 11.35 $")[1] == ["4.75%"]


def test_supplier_is_the_letterhead_not_the_bill_to_party():
    data, fields = extract(
        f"{HEAD}INVOICE\nInvoice Number: LPP-2041\nBill To:\nJuniper Street Bakery\n77 Juniper Street\n"
        "Subtotal: 650.00\nTotal Due: 702.00"
    )
    assert data["vendor_name"] == "Larkspur Paper & Print Co."
    assert data["customer_name"] == "Juniper Street Bakery"
    assert fields["vendor_name"].method == "deterministic:letterhead"
    assert fields["vendor_name"].review == []


def test_the_customer_is_never_returned_as_the_supplier():
    data, _ = extract(
        "INVOICE\nInvoice Number: 7\nBill To:\nJuniper Street Bakery\n77 Juniper Street\nTotal: 10.00"
    )
    assert data.get("vendor_name") != "Juniper Street Bakery"


def test_a_ship_to_heading_is_not_a_value():
    data, _ = extract(f"{HEAD}Bill To:    Ship To:\nJuniper Street Bakery\nTotal: 10.00")
    assert data.get("customer_name") not in ("Ship To:", "SHIP_TO:")


def test_an_unconfirmed_letterhead_is_returned_with_a_reason_to_check():
    data, fields = extract("Northwind Traders\nINVOICE\nInvoice Number: 7\nTotal: 10.00")
    assert data["vendor_name"] == "Northwind Traders"
    assert fields["vendor_name"].review, "a name nothing on the page confirms must be checked"


def test_an_explicit_supplier_label_wins():
    data, fields = extract(f"{HEAD}Supplier: Harbor & Pine Supply Co.\nInvoice Number: 7\nTotal: 10.00")
    assert data["vendor_name"] == "Harbor & Pine Supply Co."
