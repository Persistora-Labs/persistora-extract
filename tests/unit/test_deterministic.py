import pytest

from persistora_extract.extraction.deterministic import extract_deterministic, match_label_at
from persistora_extract.layout import text_to_lines
from persistora_extract.models import Page, ParsedDocument
from persistora_extract.templates import get_template


def text_doc(text: str) -> ParsedDocument:
    return ParsedDocument(
        file_type="txt",
        media_type="text/plain",
        parser="test",
        page_count=1,
        pages=[Page(number=1, lines=text_to_lines(text))],
    )


SCHEMA = {
    "type": "object",
    "properties": {
        "invoice_number": {
            "type": "string",
            "x-persistora": {"aliases": ["invoice number", "invoice no"], "value": "token"},
        },
        "invoice_date": {"type": "string", "format": "date"},
        "due_date": {"type": "string", "format": "date"},
        "total": {"type": "number", "x-persistora": {"aliases": ["total due", "total"]}},
        "notes": {"type": "string"},
        "paid": {"type": "boolean"},
        "status": {"type": "string", "enum": ["Open", "Closed"]},
        "page_count": {"type": "integer", "x-persistora": {"aliases": ["pages"]}},
    },
}


@pytest.mark.parametrize(
    "text,alias,end",
    [
        ("Invoice Number: 1", "invoicenumber", 14),
        ("InvoiceNumber:INV-1", "invoicenumber", 13),  # OCR dropped the space
        ("Invoice Notes: x", "invoiceno", None),  # must stop at a word boundary
        ("• Total Due 5", "totaldue", 11),
        ("Invoice # 12", "invoice#", 9),
    ],
)
def test_match_label_at(text, alias, end):
    assert match_label_at(text, alias) == end


def test_label_value_on_same_line_and_types():
    doc = text_doc(
        "Invoice Number: INV-42 (copy)\nInvoice Date: 2024-01-05\nDue Date: Feb 4, 2024\n"
        "Total Due: $1,200.50\nPaid: yes\nStatus: closed\nPages: 3"
    )
    data, fields, _ = extract_deterministic(doc, SCHEMA)
    assert data["invoice_number"] == "INV-42"
    assert data["invoice_date"] == "2024-01-05"
    assert data["due_date"] == "2024-02-04"
    assert data["total"] == pytest.approx(1200.5)
    assert data["paid"] is True
    assert data["status"] == "Closed"
    assert data["page_count"] == 3
    f = {x.path: x for x in fields}
    assert f["total"].evidence.text == "Total Due: $1,200.50"
    assert f["total"].evidence.page == 1
    assert f["total"].evidence.bbox is None  # plain text has no geometry
    assert f["total"].quality.kind == "heuristic"


def test_missing_values_are_null_not_invented():
    doc = text_doc("Invoice Number: A1\nThank you")
    data, fields, _ = extract_deterministic(doc, SCHEMA)
    assert data["total"] is None and data["invoice_date"] is None and data["notes"] is None
    missing = {x.path for x in fields if x.status == "missing"}
    assert {"total", "invoice_date", "notes"} <= missing


def test_type_mismatch_is_not_coerced():
    doc = text_doc("Total: to be confirmed\nInvoice Date: soon")
    data, _, _ = extract_deterministic(doc, SCHEMA)
    assert data["total"] is None and data["invoice_date"] is None


def test_label_without_colon_inline_date_and_due_date_not_confused():
    doc = text_doc("Invoice Date 2024-03-01 Due Date: 2024-03-31")
    data, _, _ = extract_deterministic(doc, SCHEMA)
    assert data["invoice_date"] == "2024-03-01"
    assert data["due_date"] == "2024-03-31"


def test_text_table_line_items_from_template():
    doc = text_doc(
        "ACME LTD\nInvoice Number: 7\n\nDescription        Qty   Unit Price   Amount\n"
        "Widget large        2        10.00    20.00\nService fee         1         5.50     5.50\n\nSubtotal: 25.50\nTotal: 25.50"
    )
    data, fields, _ = extract_deterministic(doc, get_template("invoice")["schema"])
    assert data["line_items"] == [
        {"description": "Widget large", "quantity": 2, "unit_price": 10.0, "amount": 20.0},
        {"description": "Service fee", "quantity": 1, "unit_price": 5.5, "amount": 5.5},
    ]
    assert any(f.path == "line_items[1].amount" and f.method == "deterministic:table" for f in fields)


def test_currency_only_when_explicit():
    schema = get_template("invoice")["schema"]
    data, _, _ = extract_deterministic(text_doc("Invoice Number: 1\nTotal: $5.00"), schema)
    assert data["currency"] is None
    data, fields, _ = extract_deterministic(text_doc("Invoice Number: 1\nTotal: EUR 5,00"), schema)
    assert data["currency"] == "EUR"


def test_receipt_headerless_items():
    doc = text_doc(
        "CORNER DELI\nDate: 2024-02-02\nLatte          4.50\n2 x Bagel      7.00\nSubtotal       11.50\nTax 0.95\nTotal 12.45"
    )
    data, _, _ = extract_deterministic(doc, get_template("receipt")["schema"])
    assert data["line_items"] == [
        {"description": "Latte", "quantity": None, "amount": 4.5},
        {"description": "Bagel", "quantity": 2, "amount": 7.0},
    ]
    assert data["total_amount"] == pytest.approx(12.45)
    assert data["merchant_name"] == "CORNER DELI"


def test_receipt_headerless_items_in_a_zero_decimal_currency():
    # Rupiah receipts print whole amounts with thousands grouping and no cents.
    doc = text_doc(
        "WARUNG KOPI\nTelp 021.555.123\n1 Nasi Goreng 25.000\n2 Es Teh 10,000\nKopi Susu Rp 18.000\n"
        "3 Total 53.000\nCash 100.000\nChange 47.000"
    )
    data, _, _ = extract_deterministic(doc, get_template("receipt")["schema"])
    assert data["line_items"] == [
        {"description": "Nasi Goreng", "quantity": 1, "amount": 25000.0},
        {"description": "Es Teh", "quantity": 2, "amount": 10000.0},
        {"description": "Kopi Susu", "quantity": None, "amount": 18000.0},
    ]  # the phone number is not an item; the counted total line ends the items


def test_receipt_currency_from_rupiah_prefix():
    doc = text_doc("WARUNG KOPI\nNasi Goreng 25.000\nTotal Rp 25.000")
    data, fields, _ = extract_deterministic(doc, get_template("receipt")["schema"])
    assert data["currency"] == "IDR"
    assert {f.path: f for f in fields}["currency"].evidence.text == "Total Rp 25.000"
    assert data["total_amount"] == 25000.0


def test_receipt_payment_lines_are_not_items_when_items_cannot_be_read():
    doc = text_doc(
        "SHOP\n20.000 20.000\n1 Ovaltine\nSubtotal: 18.182\nTotal: 20.000\nCash 100.000\nChange 80.000"
    )
    data, _, _ = extract_deterministic(doc, get_template("receipt")["schema"])
    assert not data["line_items"]
    assert data["total_amount"] == 20000.0


def test_resume_sections_and_patterns():
    doc = text_doc(
        "Jane Doe\njane@example.com | +1 555 123 4567\nSKILLS\nPython, SQL, Docker\nEXPERIENCE\nEngineer at X"
    )
    data, _, _ = extract_deterministic(doc, get_template("resume")["schema"])
    assert data["full_name"] == "Jane Doe"
    assert data["email"] == "jane@example.com"
    assert data["skills"] == ["Python", "SQL", "Docker"]
