"""The invoice currency is a code printed with an amount or after a currency or total label.

Regression tests: any capitalised three-letter word that is an ISO code used to become the
currency ("CAD drawings" on a euro invoice -> CAD, "PLEASE TRY" -> TRY), and the three-decimal
currencies were not recognised.
"""

import pytest

from persistora_extract.extraction import normalize
from persistora_extract.extraction.deterministic import extract_deterministic
from persistora_extract.extraction.normalize import ISO_CURRENCIES, find_currency_code
from persistora_extract.layout import text_to_lines
from persistora_extract.models import Page, ParsedDocument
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


def currency_field(text: str):
    data, fields, _ = extract_deterministic(text_doc(text), INVOICE)
    return data["currency"], {f.path: f for f in fields}["currency"]


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Studio Nord GmbH\nCAD drawings, CAD revisions\nSubtotal € 1.000,00\nTotal € 1.190,00", "EUR"),
        ("PLEASE TRY OUR NEW SERVICE\nTotal $ 100.00", None),
        ("CAD drawings\nTotal $ 2,380.00", None),
        ("Total Due (USD) 509.64", "USD"),
        ("Amount due EUR 1.234,56", "EUR"),
        ("TOTAL:475.14 USD", "USD"),
        ("Currency: GBP", "GBP"),
        ("All amounts in EUR", "EUR"),
        ("Total Due: 10.005 KWD", "KWD"),
        ("Total ₹ 500", "INR"),
        ("Total Rp 39.600", "IDR"),
    ],
)
def test_currency_code_only_next_to_an_amount_or_a_label(text, code):
    assert find_currency_code(text) == code


@pytest.mark.parametrize("code", ["KWD", "BHD", "OMR", "JOD", "TND", "IQD", "LYD"])
def test_three_decimal_currencies_are_known(code):
    assert code in ISO_CURRENCIES
    assert find_currency_code(f"Total {code} 1.250") == code


def test_euro_invoice_mentioning_cad_drawings_is_in_euro():
    value, field = currency_field(
        "Studio Nord GmbH\nINVOICE\nInvoice Number: SN-12\nInvoice Date: 2025-03-14\n"
        "CAD drawings, CAD revisions\nSubtotal: € 2,000.00\nTax: € 380.00\nTotal Due: € 2,380.00\n"
    )
    assert value == "EUR" and field.review == []
    assert "€" in field.evidence.text


def test_a_code_only_found_in_the_text_is_kept_for_a_person_to_check():
    value, field = currency_field("Northwind Ltd\nInvoice Number: 7\nPrices quoted\nUSD\nTotal: 12.00\n")
    assert value == "USD"
    assert len(field.review) == 1 and "not next to an amount" in field.review[0]
    assert normalize.find_currency("USD\nTotal: 12.00").how == "text"
    assert find_currency_code("USD\nTotal: 12.00") is None


def test_shouted_sentence_is_not_a_currency():
    value, field = currency_field(
        "Northwind Ltd\nPLEASE TRY OUR NEW SERVICE\nInvoice Number: 7\nTotal: $ 100.00\n"
    )
    assert value is None and field.status == "missing"


def test_two_currencies_with_amounts_ask_for_a_check():
    value, field = currency_field(
        "Northwind Ltd\nInvoice Number: 7\nTotal: EUR 100.00\nExchange rate: 1 EUR = 1.08 USD\n"
    )
    assert value == "EUR"
    assert any("more than one currency" in r for r in field.review)


def test_labelled_currency_still_wins():
    value, field = currency_field("Northwind Ltd\nInvoice Number: 7\nCurrency: GBP\nTotal: 12.00\n")
    assert value == "GBP" and field.review == []
