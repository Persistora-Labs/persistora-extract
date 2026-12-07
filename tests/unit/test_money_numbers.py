"""Amounts are read with every decimal they print and with spaces as thousands separators.

Regression tests for misread money values: more than three decimals were read x1000 or cut short
("0.1234" -> 123, "1,000.0001" -> 1000), an ordinary space between thousands was not read
("1 200,00 EUR" -> 1.0) and a three-decimal currency was read as thousands ("10.005 KWD" -> 10005).
"""

import pytest

from persistora_extract.extraction.deterministic import extract_deterministic
from persistora_extract.extraction.normalize import parse_number
from persistora_extract.layout import text_to_lines
from persistora_extract.models import Line, Page, ParsedDocument, Word
from persistora_extract.templates import get_template

INVOICE = get_template("invoice")["schema"]


def text_doc(text: str) -> ParsedDocument:
    return ParsedDocument(
        file_type="txt",
        media_type="text/plain",
        parser="test",
        page_count=1,
        pages=[Page(number=1, lines=text_to_lines(text))],
    )


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("0.1234", 0.1234),
        ("12.3456", 12.3456),
        ("1.2345", 1.2345),
        ("2.5000", 2.5),
        ("0,1234", 0.1234),
        ("1,000.0001", 1000.0001),
        ("0.125", 0.125),  # a thousands group never follows a lone zero
        ("1 234.56", 1234.56),  # ordinary space between thousands
        ("1 234,56", 1234.56),
        ("12 345,67 €", 12345.67),
        ("€ 1 234,56", 1234.56),
        ("1 234 567,89", 1234567.89),
        ("1 200,00 EUR", 1200.0),
        ("10.005 KWD", 10.005),  # three-decimal currency printed with the amount
        ("KWD 10.005", 10.005),
        ("BHD 1,250.500", 1250.5),
        # Unchanged behaviour
        ("1,234.56", 1234.56),
        ("1.234,56", 1234.56),
        ("(123.45)", -123.45),
        ("123.45-", -123.45),
        ("CHF 1'234.50", 1234.5),
        ("$1,201.36", 1201.36),
        ("1,234,567.89", 1234567.89),
        ("Rp 39.600", 39600.0),
    ],
)
def test_amounts_keep_every_decimal_and_read_space_grouping(text, value):
    pn = parse_number(text)
    assert pn is not None and pn.value == pytest.approx(value, abs=1e-9)


@pytest.mark.parametrize("text", ["0.12345", "1,234.56789", "123,4567.00", "15.03.2024"])
def test_more_digits_than_an_amount_has_is_not_read_as_a_shorter_amount(text):
    assert parse_number(text) is None


def test_three_decimal_currency_of_the_document_reads_bare_amounts_with_a_doubt():
    pn = parse_number("10.005", None, "KWD")
    assert pn.value == pytest.approx(10.005) and pn.ambiguous is True
    # Printed with the code, there is no doubt; a document that writes decimals with "," wins.
    assert parse_number("10.005 KWD").ambiguous is False
    assert parse_number("10.005", ",", "KWD").value == pytest.approx(10005.0)
    # Two-decimal currencies keep the thousands reading.
    assert parse_number("1.250", None, "EUR").value == pytest.approx(1250.0)


def test_french_invoice_totals_with_space_thousands():
    doc = text_doc(
        "Boulangerie Dupont SARL\nFACTURE\nInvoice Number: F-2025-001\nInvoice Date: 15/03/2025\n"
        "Subtotal: 1 200,00 EUR\nTotal: 1 200,00 EUR\n"
    )
    data, _, _ = extract_deterministic(doc, INVOICE)
    assert data["subtotal"] == pytest.approx(1200.0)
    assert data["total_amount"] == pytest.approx(1200.0)


def test_kwd_invoice_amounts_stay_exact():
    doc = text_doc(
        "Gulf Trading WLL\nINVOICE\nInvoice Number: GT-1\nInvoice Date: 2025-03-14\n"
        "Subtotal: 10.005 KWD\nTax: 0.000 KWD\nTotal Due: 10.005 KWD\n"
    )
    data, fields, _ = extract_deterministic(doc, INVOICE)
    assert data["subtotal"] == 10.005 and data["tax"] == 0.0 and data["total_amount"] == 10.005
    assert data["currency"] == "KWD"
    assert not {f.path: f for f in fields}["total_amount"].review


def test_four_decimal_unit_price_in_a_text_table():
    doc = text_doc(
        "Power Utility Co\nINVOICE\nInvoice Number: PU-9\nInvoice Date: 2025-03-14\n\n"
        "Description          Qty    Unit Price    Amount\n"
        "Energy kWh          1000        0.1234    123.40\n\n"
        "Subtotal: 123.40\nTax: 0.00\nTotal Due: 123.40 USD\n"
    )
    data, _, _ = extract_deterministic(doc, INVOICE)
    [item] = data["line_items"]
    assert item["unit_price"] == pytest.approx(0.1234) and item["amount"] == pytest.approx(123.4)
    assert item["quantity"] == 1000


def _words_line(spec: list[tuple[str, float]], top: float = 100.0) -> Line:
    """Words at x positions (5 points per character, one line high)."""
    words = [Word(text=t, bbox=(x, top, x + 5 * len(t), top + 10), confidence=0.99) for t, x in spec]
    return Line(text=" ".join(t for t, _ in spec), words=words, bbox=(spec[0][1], top, 560, top + 10))


def test_space_grouped_amount_in_a_table_cell_is_one_amount():
    # "1 234,56" is printed with a normal word gap between "1" and "234,56": one cell, one amount.
    header = _words_line(
        [("Description", 50), ("Qty", 300), ("Unit", 380), ("Price", 405), ("Amount", 480)], 100
    )
    row = _words_line(
        [("Consulting", 50), ("days", 104), ("2", 305), ("617,28", 380), ("1", 480), ("234,56", 489)], 115
    )
    total = _words_line([("Total:", 380), ("1", 480), ("234,56", 489)], 140)
    doc = ParsedDocument(
        file_type="pdf",
        media_type="application/pdf",
        parser="test",
        page_count=1,
        pages=[Page(number=1, width=595, height=842, unit="pt", lines=[header, row, total])],
    )
    data, _, _ = extract_deterministic(doc, INVOICE)
    assert data["line_items"] == [
        {"description": "Consulting days", "quantity": 2, "unit_price": 617.28, "amount": 1234.56}
    ]
    assert data["total_amount"] == pytest.approx(1234.56)
