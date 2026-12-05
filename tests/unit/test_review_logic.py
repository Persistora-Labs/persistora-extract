"""Pure review logic: value normalisation, status from the event log, approved CSV."""

import csv
import io
from types import SimpleNamespace

import pytest

from persistora_extract import review
from persistora_extract.templates import get_template

SCHEMA = get_template("invoice")["schema"]
FIELDS = review.REVIEW_FIELDS["invoice"]


@pytest.mark.parametrize(
    ("field", "raw", "expected"),
    [
        ("tax", 52, 52.0),
        ("tax", "52.00", 52.0),
        ("tax", " -3.5 ", -3.5),
        ("tax", "", None),
        ("tax", None, None),
        ("invoice_date", "2026-11-03", "2026-11-03"),
        ("vendor_name", "  Larkspur  ", "Larkspur"),
        ("vendor_name", "   ", None),
    ],
)
def test_normalize_value(field, raw, expected):
    assert review.normalize_value(SCHEMA, field, raw) == expected


@pytest.mark.parametrize(
    ("field", "raw"),
    [
        ("tax", "1,234.00"),
        ("tax", "52,00"),
        ("tax", True),
        ("tax", float("nan")),
        ("tax", [52]),
        ("invoice_date", "20261103"),
        ("invoice_date", "2026-13-01"),
        ("invoice_date", 20261103),
        ("vendor_name", "x" * 501),
    ],
)
def test_normalize_value_rejects(field, raw):
    with pytest.raises(review.ReviewValueError):
        review.normalize_value(SCHEMA, field, raw)


def ev(kind, field=None):
    return SimpleNamespace(kind=kind, field=field)


def test_review_status_from_events():
    assert review.review_status([], FIELDS) == ("not_reviewed", None)
    assert review.review_status([ev("correction", "tax")], FIELDS)[0] == "in_review"
    # Corrections to fields outside the review do not start or withdraw a review.
    assert review.review_status([ev("correction", "customer_name")], FIELDS)[0] == "not_reviewed"
    approval = ev("approval")
    assert review.review_status([ev("correction", "tax"), approval], FIELDS) == ("approved", approval)
    assert review.review_status([approval, ev("correction", "customer_name")], FIELDS)[0] == "approved"
    assert review.review_status([approval, ev("correction", "tax")], FIELDS)[0] == "changed_after_approval"
    again = ev("approval")
    assert review.review_status([approval, ev("correction", "tax"), again], FIELDS) == ("approved", again)


def test_changed_top_level_treats_equal_numbers_as_equal():
    before = {"tax": 52, "total_amount": 702.0, "vendor_name": "A"}
    after = {"tax": 52.0, "total_amount": 700.0, "po_number": "X"}
    assert review.changed_top_level(before, after) == [
        ("total_amount", 702.0, 700.0),
        ("vendor_name", "A", None),
        ("po_number", None, "X"),
    ]


def test_approved_csv_formats_amounts_and_lists_corrected_fields():
    values = {
        "vendor_name": "Larkspur",
        "invoice_number": "LPP-2041",
        "invoice_date": "2026-11-03",
        "subtotal": 650.0,
        "tax": 52.0,
        "total_amount": 702,
    }
    original = {**values, "tax": None}
    content = review.approved_csv(
        SCHEMA, FIELDS, values, original, "Dana", "2026-12-05T20:00:00+00:00", "demo.pdf", "ext_1"
    )
    rows = list(csv.reader(io.StringIO(content.decode("utf-8"))))
    assert rows[0] == [*FIELDS, *review.APPROVED_CSV_META]
    assert rows[1] == [
        "Larkspur",
        "LPP-2041",
        "2026-11-03",
        "650.00",
        "52.00",
        "702.00",
        "tax",
        "Dana",
        "2026-12-05T20:00:00+00:00",
        "demo.pdf",
        "ext_1",
    ]
