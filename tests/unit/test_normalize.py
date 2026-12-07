import pytest

from persistora_extract.extraction.normalize import (
    detect_date_order,
    detect_decimal_separator,
    find_currency_code,
    match_enum,
    parse_date,
    parse_number,
)


@pytest.mark.parametrize(
    "text,value,currency",
    [
        ("$1,234.56", 1234.56, None),
        ("1.234,56 EUR", 1234.56, "EUR"),
        ("EUR 1.234,56", 1234.56, "EUR"),
        ("£99.10", 99.10, "GBP"),
        ("€ 5,00", 5.0, "EUR"),
        ("(12.50)", -12.5, None),
        ("-5.00", -5.0, None),
        ("USD 99", 99.0, "USD"),
        ("1 234,56", 1234.56, None),
        ("12", 12.0, None),
        ("1,234,567.89", 1234567.89, None),
        ("Rp 39.600", 39600.0, "IDR"),  # Indonesian rupiah: whole amounts, dot grouping
        ("Rp224,908", 224908.0, "IDR"),
        ("RP. 12.000", 12000.0, "IDR"),
    ],
)
def test_parse_number(text, value, currency):
    pn = parse_number(text)
    assert pn is not None
    assert pn.value == pytest.approx(value)
    assert pn.currency == currency


@pytest.mark.parametrize("text", ["INV-001", "2024-03-15", "03/15/2024", "TAX 5", "(8%)", "abc", "", "12ab"])
def test_parse_number_rejects_non_numbers(text):
    assert parse_number(text) is None


def test_ambiguous_thousands_flagged_and_hint_resolves():
    assert parse_number("1,234").ambiguous is True
    assert parse_number("1,234", decimal_hint=",").value == pytest.approx(1.234)


@pytest.mark.parametrize(
    "text,iso,ambiguous",
    [
        ("2024-03-15", "2024-03-15", False),
        ("15.03.2024", "2024-03-15", False),
        ("03/15/2024", "2024-03-15", False),
        ("15/03/2024", "2024-03-15", False),
        ("03/04/2024", "2024-03-04", True),
        ("15 Jan 2024", "2024-01-15", False),
        ("January 5, 2024", "2024-01-05", False),
        ("Mar 3 2024", "2024-03-03", False),
        ("31/12/24", "2024-12-31", False),
    ],
)
def test_parse_date(text, iso, ambiguous):
    pd = parse_date(text)
    assert pd is not None and pd.iso == iso and pd.ambiguous is ambiguous


def test_parse_date_uses_document_hint_and_rejects_invalid():
    assert parse_date("03/04/2024", hint="DMY").iso == "2024-04-03"
    assert parse_date("31/31/2024") is None
    assert parse_date("not a date") is None


def test_document_conventions():
    assert detect_decimal_separator("Total 1.234,56 Tax 12,00 Net 99,10") == ","
    assert detect_decimal_separator("Total 1,234.56 Tax 12.00 Net 99.10") == "."
    assert detect_date_order("Date 25/12/2024") == "DMY"
    assert detect_date_order("Date 12/25/2024") == "MDY"


def test_currency_and_enum():
    assert find_currency_code("Amount due EUR 12,00") == "EUR"
    assert find_currency_code("Total $12.00") is None  # '$' alone is ambiguous: never guessed
    assert find_currency_code("Total ₹ 500") == "INR"
    assert find_currency_code("Total Rp 39.600") == "IDR"
    assert find_currency_code("Corporate Rpt 5") is None  # only "Rp" right before an amount
    assert match_enum("paid", ["Paid", "Unpaid"]) == "Paid"
    assert match_enum("other", ["Paid"]) is None


@pytest.mark.parametrize(
    ("text", "order", "iso"),
    [
        ("01/02/99", "MDY", "1999-01-02"),  # was 2099
        ("31.12.69", "MDY", "1969-12-31"),  # was 2069
        ("31/12/24", "MDY", "2024-12-31"),
        ("15.03.30", "MDY", "2030-03-15"),
    ],
)
def test_two_digit_years_fall_within_80_years_before_and_20_after_today(text, order, iso):
    assert parse_date(text, order).iso == iso


def test_two_digit_year_window_moves_with_today():
    from datetime import date

    from persistora_extract.extraction.normalize import _year

    assert _year("46", date(2026, 6, 1)) == 2046
    assert _year("47", date(2026, 6, 1)) == 1947
    assert _year("05", date(2091, 1, 1)) == 2105
    assert _year("2024", date(2026, 6, 1)) == 2024
