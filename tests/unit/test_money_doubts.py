"""Doubts of the extractor reach the reviewer as review reasons (status ``check``).

Regression tests: an ambiguous date (03/04/2025 with nothing in the document fixing the order)
only lowered the quality score, and a value an AI model returned that is not in the document
(``grounded`` false) raised no issue; short values were "found" inside other words ("USD" in
"plus disposal").
"""

import json

import httpx
import pytest

from persistora_extract import review
from persistora_extract.config import Settings
from persistora_extract.extraction.llm import Grounder
from persistora_extract.layout import text_to_lines
from persistora_extract.models import Page, ParsedDocument
from persistora_extract.pipeline import ExtractionSpec, extract_parsed, parse_document

FIELDS = review.REVIEW_FIELDS["invoice"]


def evaluate(text: str, provider_reply: dict | None = None) -> dict:
    settings = Settings(_env_file=None)
    doc = parse_document(text.encode(), "invoice.txt", settings)
    if provider_reply is None:
        spec = ExtractionSpec.build(template="invoice")
        res = extract_parsed(doc, spec, settings)
    else:
        reply = {"message": {"content": json.dumps(provider_reply)}}
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json=reply))
        spec = ExtractionSpec.build(template="invoice", mode="local_ai", provider="ollama")
        res = extract_parsed(doc, spec, settings, provider_transport=transport)
    return review.evaluate(res, spec.rules, res["data"], FIELDS, quiet=review.QUIET_WHEN_EMPTY["invoice"])


AMBIGUOUS = """Studio Verde GmbH
INVOICE
Invoice Number: SV-77
Invoice Date: 03/04/2025
Subtotal: 1,000.00
Tax: 190.00
Total Due: 1,190.00 EUR
"""


def test_ambiguous_date_must_be_checked():
    ev = evaluate(AMBIGUOUS)
    date = next(f for f in ev["fields"] if f["path"] == "invoice_date")
    assert date["value"] == "2025-03-04" and date["status"] == "check"
    assert "day/month" in date["review_reasons"][0]
    assert any(i["field"] == "invoice_date" and i["severity"] == "warning" for i in ev["issues"])


def test_a_date_the_document_settles_is_not_a_doubt():
    ev = evaluate(
        AMBIGUOUS.replace("Invoice Date: 03/04/2025", "Invoice Date: 03/04/2025\nDue Date: 28/04/2025")
    )
    date = next(f for f in ev["fields"] if f["path"] == "invoice_date")
    assert date["value"] == "2025-04-03" and date["status"] == "valid"


def test_ambiguous_thousands_separator_must_be_checked():
    ev = evaluate("Northwind Ltd\nInvoice Number: 7\nTotal: 1,250\n")
    total = next(f for f in ev["fields"] if f["path"] == "total_amount")
    assert total["value"] == 1250.0 and total["status"] == "check"
    assert "thousands or decimals" in total["review_reasons"][0]


NORTHWIND = """Northwind Plumbing
INVOICE
Invoice Number: NP-1001
Invoice Date: 2025-03-14
Labour, drop-off of fixtures plus disposal
Subtotal: 400.00
Total Due: 432.00
"""


def test_values_the_model_made_up_must_be_checked():
    # The model computed a tax (32.00 is not printed), defaulted the currency and invented a due date.
    reply = {
        "data": {
            "vendor_name": "Northwind Plumbing",
            "invoice_number": "NP-1001",
            "invoice_date": "2025-03-14",
            "due_date": "2025-04-13",
            "currency": "USD",
            "subtotal": 400.0,
            "tax": 32.0,
            "total_amount": 432.0,
        },
        "evidence": [],
    }
    ev = evaluate(NORTHWIND, reply)
    status = {f["path"]: f["status"] for f in ev["fields"]}
    assert status["due_date"] == status["currency"] == status["tax"] == "check"
    assert status["vendor_name"] == status["invoice_number"] == status["total_amount"] == "valid"
    assert {i["field"] for i in ev["issues"]} == {"due_date", "currency", "tax"}
    # Nothing was filled in or changed: the values are the model's, flagged.
    assert {f["path"]: f["value"] for f in ev["fields"]}["tax"] == 32.0


def _grounder(text: str) -> Grounder:
    return Grounder(
        ParsedDocument(
            file_type="txt",
            media_type="text/plain",
            parser="test",
            page_count=1,
            pages=[Page(number=1, lines=text_to_lines(text))],
        )
    )


@pytest.mark.parametrize(
    ("value", "grounded"),
    [
        ("USD", False),  # inside "plus disposal"
        ("NP-1001", True),
        ("np 1001", True),
        ("1001", True),
        ("100", False),  # part of 1001, not a number of its own
        ("Northwind Plumbing", True),
        ("NorthwindPlumbing Services", False),
        (1234.56, True),  # "1 234,56": one amount with space thousands
        (0.1234, True),
        (0.12, False),  # the document prints 0.1234
    ],
)
def test_short_values_are_grounded_on_whole_words(value, grounded):
    g = _grounder("Northwind Plumbing\nInvoice NP-1001\nLabour plus disposal\nRate 0.1234\nTotal 1 234,56\n")
    assert g.is_grounded(value) is grounded
