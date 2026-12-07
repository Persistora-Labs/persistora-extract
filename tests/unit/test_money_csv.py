"""CSV amounts: exact decimals, never rounded, no exponent.

Regression tests: the approved CSV rounded amounts with float formatting (10.005 -> "10.01",
1.005 -> "1.00", 2.675 -> "2.67"); the per-document CSV wrote "1e+21".
"""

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
