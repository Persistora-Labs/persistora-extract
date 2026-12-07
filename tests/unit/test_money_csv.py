"""CSV cells: exact decimals, no exponent, no formula hidden after a ";" or a tab.

Regression tests: the approved CSV rounded amounts with float formatting (10.005 -> "10.01",
1.005 -> "1.00", 2.675 -> "2.67"); the per-document CSV wrote "1e+21"; only the first character
of a cell was checked for a formula, so "Maple;=1+1;Bakery" became a formula in a spreadsheet
that splits on ";".
"""

import csv
import io

import pytest

from persistora_extract import accounting, export, review


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (10.005, "10.005"),
        (1234.565, "1234.565"),
        (2.675, "2.675"),
        (1.005, "1.005"),
        (0.125, "0.125"),
        (1234.0, "1234.00"),
        (52, "52.00"),
        (1e21, "1000000000000000000000.00"),
        (-0.0, "0.00"),
        (-12.5, "-12.50"),
    ],
)
def test_approved_csv_amount_keeps_every_decimal(value, text):
    assert review._csv_value("number", value) == text


@pytest.mark.parametrize("value", [10.005, 1234.0, 2.675, 0.1, -12.5, 1e21])
def test_approved_csv_and_accounting_csv_write_the_same_amount(value):
    assert review._csv_value("number", value) == accounting.format_amount(value, None)


@pytest.mark.parametrize(
    ("value", "text"),
    [(2000.0, "2000.0"), (1e21, "1000000000000000000000"), (1e-07, "0.0000001"), (12, "12"), (-3.5, "-3.5")],
)
def test_extraction_csv_numbers_have_no_exponent(value, text):
    assert export._csv_safe(value) == text


@pytest.mark.parametrize(
    ("value", "safe"),
    [
        ("=1+1", "'=1+1"),
        (" =1+1", "' =1+1"),
        ("Maple;=1+1;Bakery", "Maple;'=1+1;Bakery"),
        ("INV;  @SUM(A1)", "INV;'  @SUM(A1)"),
        ("Flour\t=cmd", "Flour\t'=cmd"),
        ("a;-5", "a;'-5"),  # a number after ";" is part of a text cell
        ("line one\n+44 20 7946 0000", "line one\n'+44 20 7946 0000"),
        ("-12.50", "-12.50"),  # a negative number stays a number
        ("Maple; Bakery", "Maple; Bakery"),
        ("@Dana", "'@Dana"),
        ("\tx", "'\tx"),
    ],
)
def test_every_segment_of_a_cell_is_neutralised(value, safe):
    assert export._csv_safe(value) == safe


def test_cells_with_a_semicolon_or_a_tab_are_quoted():
    body = review.csv_document(["a", "b", "c"], [["x;y", "p\tq", "plain"], ['say "hi"', "1,5", ""]])
    assert body.decode() == 'a,b,c\n"x;y","p\tq",plain\n"say ""hi""","1,5",\n'
    assert list(csv.reader(io.StringIO(body.decode()))) == [
        ["a", "b", "c"],
        ["x;y", "p\tq", "plain"],
        ['say "hi"', "1,5", ""],
    ]


def test_extraction_csv_sanitises_the_field_column():
    result = {"data": {"=cmd": "x", "total": 1e21}, "fields": []}
    rows = list(csv.reader(io.StringIO(export.to_csv(result).decode())))
    assert rows[1][0] == "'=cmd" and rows[2][:2] == ["total", "1000000000000000000000"]


def test_accounting_row_reports_a_neutralised_segment():
    values = {
        "vendor_name": "Maple;=1+1;Bakery",
        "invoice_number": "INV-1",
        "invoice_date": "2026-11-03",
        "currency": "USD",
        "total_amount": 10.0,
        "account_code": "6100",
    }
    row, prefixed = accounting.build_row(
        accounting.GENERIC, values, {"document": "a.pdf", "extraction_id": "e"}
    )
    assert row[0] == "Maple;'=1+1;Bakery" and prefixed == ["supplier_name"]
