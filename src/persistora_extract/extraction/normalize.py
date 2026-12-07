"""Value normalisation: numbers, money, dates, currencies, enums.

Parsers return ``None`` when the text does not *start* with a value of the requested type;
they never guess. Ambiguities (e.g. 03/04/2024) are reported to the caller.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

CURRENCY_SYMBOLS = {
    "€": "EUR",
    "£": "GBP",
    "₹": "INR",
    "₩": "KRW",
    "₦": "NGN",
    "₱": "PHP",
    "₺": "TRY",
    "₪": "ILS",
}
AMBIGUOUS_SYMBOLS = {"$", "¥", "kr", "R"}
ISO_CURRENCIES = {
    "USD",
    "EUR",
    "GBP",
    "INR",
    "JPY",
    "CNY",
    "CAD",
    "AUD",
    "NZD",
    "CHF",
    "SEK",
    "NOK",
    "DKK",
    "PLN",
    "CZK",
    "HUF",
    "SGD",
    "HKD",
    "KRW",
    "MXN",
    "BRL",
    "ZAR",
    "AED",
    "SAR",
    "TRY",
    "ILS",
    "THB",
    "MYR",
    "IDR",
    "PHP",
    "NGN",
    "KES",
    "EGP",
    "RUB",
    "TWD",
    "VND",
    "PKR",
    "BDT",
    "CLP",
    "COP",
    "PEN",
    "ARS",
    "RON",
    "BGN",
    "QAR",
    # Currencies whose minor unit is not two decimals (as accounting.CURRENCY_DECIMALS lists them).
    "BHD",
    "IQD",
    "JOD",
    "KWD",
    "LYD",
    "OMR",
    "TND",
    "BIF",
    "DJF",
    "GNF",
    "ISK",
    "KMF",
    "PYG",
    "RWF",
    "UGX",
    "UYI",
    "VUV",
    "XAF",
    "XOF",
    "XPF",
    "CLF",
    "UYW",
}

# ISO 4217 currencies whose minor unit is three decimals: "10.005 KWD" is ten dinars and five fils.
THREE_DECIMAL_CURRENCIES = {"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"}

_CUR_PREFIX = r"(?:[A-Z]{3}\s?|[Rr][Pp]\.?\s?|[$€£¥₹₩₦₱₺₪]\s?|R\$\s?)"
# An amount: digits grouped by thousands (1,234 / 1.234 / 1'234 / no-break space) with up to four
# decimals; digits grouped by ordinary spaces, only with decimals ("1 234,56", so that "2 150" stays
# two numbers); or plain digits with up to four decimals. (?!\d) makes a longer run of digits fail
# instead of being cut short: "0.1234" is not "0.123" and "1,000.0001" is not "1,000.000".
_NUM = (
    r"\d{1,3}(?:[,.\u00a0\u202f'\u2019]\d{3})+(?:[.,]\d{1,4})?(?!\d)"
    r"|\d{1,3}(?: \d{3})+[.,]\d{1,2}(?!\d)"
    r"|\d+(?:[.,]\d{1,4})?(?!\d)"
)
_NUMBER_RX = re.compile(
    rf"^\s*(?P<pre>{_CUR_PREFIX})?(?P<neg>[-−(]|\-\s)?\s*(?P<pre2>{_CUR_PREFIX})?(?P<num>{_NUM})"
    r"(?P<close>\))?(?P<trailneg>-)?\s*(?P<post>[A-Z]{3}\b|[$€£¥₹])?"
)


@dataclass
class ParsedNumber:
    value: float
    raw: str
    currency: str | None = None
    ambiguous: bool = False


def _to_float(num: str, decimal_hint: str | None, three_decimals: str | None = None) -> tuple[float, bool]:
    """``three_decimals``: "amount" when a three-decimal currency is printed with the amount,
    "document" when it is only the document's currency."""
    s = num.replace("\u00a0", " ").replace("\u202f", " ").replace("\u2019", "'")
    ambiguous = False
    has_comma, has_dot = "," in s, "." in s
    if has_comma and has_dot:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
    elif has_comma or has_dot:
        sep = "," if has_comma else "."
        parts = s.split(sep)
        if len(parts) > 2:
            dec = "." if sep == "," else ","  # repeated separator = thousands grouping
        elif len(parts[1]) == 3:
            # "1,234" or "1.234": thousands unless the document uses that separator as decimal,
            # the amount is in a three-decimal currency ("10.005 KWD"), or the whole part is 0
            # ("0.125": a thousands group never follows a lone zero).
            if decimal_hint == sep or parts[0].startswith("0"):
                dec = sep
            elif three_decimals and decimal_hint is None:
                dec = sep
                ambiguous = three_decimals == "document"
            else:
                dec = "." if sep == "," else ","
                ambiguous = decimal_hint is None
        else:
            dec = sep
    else:
        dec = "."
    thousands = "," if dec == "." else "."
    cleaned = s.replace(" ", "").replace("'", "").replace(thousands, "")
    if dec == ",":
        cleaned = cleaned.replace(",", ".")
    return float(cleaned), ambiguous


def _currency_of(token: str | None) -> str | None:
    if not token:
        return None
    token = token.strip()
    if token.upper() in ISO_CURRENCIES and token.isupper():
        return token.upper()
    if token.rstrip(".").lower() == "rp":  # Indonesian rupiah: "Rp", "Rp.", "RP"
        return "IDR"
    return CURRENCY_SYMBOLS.get(token)


def parse_number(
    text: str, decimal_hint: str | None = None, currency_hint: str | None = None
) -> ParsedNumber | None:
    """Parse a number/money value at the *start* of ``text``.

    ``decimal_hint`` is the document's decimal separator, ``currency_hint`` its currency: in a
    three-decimal currency (KWD, BHD, ...) "10.005" is read as 10.005, flagged as ambiguous unless
    the code is printed with the amount. A longer run of decimals than four is not an amount
    ("1,234.56789" is not read as 1234 or 1234.5678)."""
    if text is None:
        return None
    m = _NUMBER_RX.match(text)
    if not m:
        return None
    pre = (m.group("pre") or m.group("pre2") or "").strip()
    if pre and pre.isalpha() and pre.upper() not in ISO_CURRENCIES and _currency_of(pre) is None:
        return None  # e.g. "INV 123" is not money
    end_idx = m.end("num")
    tail = text[end_idx : end_idx + 1]
    if text[end_idx:].lstrip().startswith("%"):
        return None  # percentages are rates, not amounts
    if tail and (tail.isalpha() and not m.group("post")) and tail not in "kKmM":
        return None  # "12ab"
    if tail and tail in "/:" and text[end_idx + 1 : end_idx + 2].isdigit():
        return None  # dates and times are not numbers
    if tail == "-" and text[end_idx + 1 : end_idx + 2].isdigit():
        return None  # ISO dates, identifiers
    if tail and tail in ".," and text[end_idx + 1 : end_idx + 2].isdigit():
        return None  # more digits than an amount has ("1,234.56789"), or "15.03.2024"
    currency = _currency_of(pre) or _currency_of(m.group("post"))
    three = (
        "amount"
        if currency in THREE_DECIMAL_CURRENCIES
        else "document"
        if currency is None and currency_hint in THREE_DECIMAL_CURRENCIES
        else None
    )
    value, ambiguous = _to_float(m.group("num"), decimal_hint, three)
    if m.group("neg") or m.group("trailneg"):
        value = -value
    return ParsedNumber(value=value, raw=m.group(0).strip(), currency=currency, ambiguous=ambiguous)


def detect_decimal_separator(text: str) -> str | None:
    """Infer whether a document writes money as 1.234,56 or 1,234.56."""
    comma = len(re.findall(r"\d[.\s]\d{3},\d{2}\b|\b\d{1,3},\d{2}\b(?![.,]\d)", text))
    dot = len(re.findall(r"\d,\d{3}\.\d{2}\b|\b\d{1,3}\.\d{2}\b(?![.,]\d)", text))
    if comma > dot * 2 and comma >= 2:
        return ","
    if dot > comma * 2 and dot >= 2:
        return "."
    return None


# --- dates --------------------------------------------------------------------------------------

MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
    # common non-English abbreviations
    "januar": 1,
    "janvier": 1,
    "enero": 1,
    "mär": 3,
    "märz": 3,
    "mai": 5,
    "juni": 6,
    "juli": 7,
    "okt": 10,
    "dez": 12,
    "dezember": 12,
    "oktober": 10,
}
_MON = r"(?P<mon>[A-Za-zä]{3,9})\.?"

_DATE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ymd", re.compile(r"^\s*(?P<y>\d{4})[-/.](?P<m>\d{1,2})[-/.](?P<d>\d{1,2})\b")),
    ("dot_dmy", re.compile(r"^\s*(?P<a>\d{1,2})\.(?P<b>\d{1,2})\.(?P<y>\d{4}|\d{2})\b")),
    ("numeric", re.compile(r"^\s*(?P<a>\d{1,2})[/-](?P<b>\d{1,2})[/-](?P<y>\d{4}|\d{2})\b")),
    ("d_mon_y", re.compile(rf"^\s*(?P<d>\d{{1,2}})(?:st|nd|rd|th)?[\s\-]+{_MON}[\s\-,]+(?P<y>\d{{4}})\b")),
    ("mon_d_y", re.compile(rf"^\s*{_MON}\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y>\d{{4}})\b")),
]


@dataclass
class ParsedDate:
    iso: str
    raw: str
    ambiguous: bool = False


def _year(y: str, today: date | None = None) -> int:
    """A four-digit year as printed; a two-digit year in the century that puts it at most 80
    years before or 20 years after today ("99" is 1999 and "24" is 2024, read in 2026)."""
    v = int(y)
    if len(y) != 2:
        return v
    current = (today or date.today()).year
    year = current - current % 100 + v
    if year > current + 20:
        year -= 100
    elif year < current - 80:
        year += 100
    return year


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_date(text: str, order: str = "MDY", hint: str | None = None) -> ParsedDate | None:
    """Parse a date at the start of ``text``. ``hint`` ('MDY'/'DMY') comes from the document."""
    if not text:
        return None
    for kind, rx in _DATE_PATTERNS:
        m = rx.match(text)
        if not m:
            continue
        raw = m.group(0).strip()
        ambiguous = False
        if kind == "ymd":
            d = _safe_date(int(m["y"]), int(m["m"]), int(m["d"]))
        elif kind == "dot_dmy":
            d = _safe_date(_year(m["y"]), int(m["b"]), int(m["a"]))
        elif kind == "numeric":
            a, b, y = int(m["a"]), int(m["b"]), _year(m["y"])
            if a > 12 and b <= 12:
                d = _safe_date(y, b, a)
            elif b > 12 and a <= 12:
                d = _safe_date(y, a, b)
            else:
                pref = hint or order
                ambiguous = a != b and hint is None
                d = _safe_date(y, b, a) if pref == "DMY" else _safe_date(y, a, b)
        else:
            mon = MONTHS.get(m["mon"].lower().rstrip("."))
            if mon is None:
                continue
            d = _safe_date(int(m["y"]), mon, int(m["d"]))
        if d is None or not (1900 <= d.year <= 2200):
            continue
        return ParsedDate(iso=d.isoformat(), raw=raw, ambiguous=ambiguous)
    return None


def detect_date_order(text: str) -> str | None:
    """Look for unambiguous numeric dates (day > 12) to learn the document's convention."""
    dmy = mdy = 0
    for m in re.finditer(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b", text):
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 >= b:
            dmy += 1
        elif b > 12 >= a:
            mdy += 1
    if "." in text and re.search(r"\b\d{1,2}\.\d{1,2}\.\d{4}\b", text):
        dmy += 1
    if dmy and not mdy:
        return "DMY"
    if mdy and not dmy:
        return "MDY"
    return None


@dataclass
class CurrencyFound:
    """The document's currency and how it was found.

    ``how``: "amount" (an ISO code printed next to an amount: "EUR 1.234,56", "475.14 USD"),
    "label" (after a currency or total label: "Currency: GBP", "Total Due (USD)"), "symbol" (an
    unambiguous sign such as € or "Rp" before an amount) or "text" (a code found only somewhere in
    the text, which a person should confirm). ``others``: further codes printed with amounts.
    """

    code: str
    how: str
    line: str
    others: list[str]


_CODE_RX = re.compile(r"(?<![A-Za-z])([A-Z]{3})(?![A-Za-z])")
_AFTER_CODE = re.compile(r"^\)?\s*[:=]?\s*")
_DECIMAL_AMOUNT_BEFORE = re.compile(r"\d[.,]\d{1,4}\s?\(?$")
_INTEGER_BEFORE = re.compile(r"\d\s?\(?$")
_CURRENCY_LABEL_BEFORE = re.compile(
    r"\b(?:currency|curr|devise|w[äa]hrung|moneda|valuta|total|sub-?total|amounts?|balance|due|sum|"
    r"prices?|payable|paid|net|gross)\b(?:[^A-Za-z\d\n]+[A-Za-z]+){0,2}[^A-Za-z\d\n]*$",
    re.I,
)
_WORD_AFTER = re.compile(r"\s+[a-z]")


def currency_mentions(line: str) -> list[tuple[str, str]]:
    """(code, how) for every ISO 4217 code in one line of text, ``how`` as in CurrencyFound.

    "EUR 1.234,56", "475.14 USD", "(USD) 509.64" and "100 EUR" are codes next to an amount;
    "Currency: GBP" and "Total Due (USD)" follow a label. A code used as a word is not a
    currency: "CAD drawings", "PLEASE TRY OUR NEW SERVICE"; followed by a word but next to a
    whole number or a label ("100 EUR per month", "Paid by CAD transfer") it only counts as
    text, for a person to confirm."""
    out: list[tuple[str, str]] = []
    for m in _CODE_RX.finditer(line):
        code = m.group(1)
        if code not in ISO_CURRENCIES:
            continue
        before, after = line[: m.start()].rstrip(" "), line[m.end() :]
        worded = bool(_WORD_AFTER.match(after))  # a lower-case word follows: "CAD drawings"
        amount_after = parse_number(_AFTER_CODE.sub("", after, count=1)) is not None
        if amount_after or _DECIMAL_AMOUNT_BEFORE.search(before):
            how = "amount"
        elif _INTEGER_BEFORE.search(before):
            how = "text" if worded else "amount"
        elif _CURRENCY_LABEL_BEFORE.search(before):
            how = "text" if worded else "label"
        elif worded or _in_capitals(before, after):
            continue
        else:
            how = "text"
        out.append((code, how))
    return out


def _in_capitals(before: str, after: str) -> bool:
    """A word of a capitalised phrase: "PLEASE TRY OUR NEW SERVICE"."""
    prev = re.search(r"([A-Za-z]{2,})\W*$", before)
    nxt = re.match(r"\W*([A-Za-z]{2,})", after)
    return any(w and w.group(1).isupper() and w.group(1) not in ISO_CURRENCIES for w in (prev, nxt))


def find_currency(text: str) -> CurrencyFound | None:
    """The currency the document states, or None. A code counts when it is printed next to an
    amount or after a currency or total label; otherwise an unambiguous symbol; a code that is only
    somewhere in the text comes last, with ``how="text"`` so that a person confirms it."""
    lines = text.splitlines()
    confident: dict[str, list[tuple[str, str]]] = {}  # code -> (line, how), in document order
    loose: dict[str, list[tuple[str, str]]] = {}
    for line in lines:
        for code, how in currency_mentions(line):
            (loose if how == "text" else confident).setdefault(code, []).append((line, how))
    if confident:
        code = max(confident, key=lambda c: len(confident[c]))  # most often; the first on a tie
        line, how = confident[code][0]
        return CurrencyFound(code, how, line, [c for c in confident if c != code])
    for sym, code in CURRENCY_SYMBOLS.items():
        if sym in text:
            return CurrencyFound(code, "symbol", next(ln for ln in lines if sym in ln), [])
    for line in lines:
        if re.search(r"\b[Rr][Pp]\.?\s?\d", line):  # Indonesian rupiah before an amount
            return CurrencyFound("IDR", "symbol", line, [])
    if loose:
        code = max(loose, key=lambda c: len(loose[c]))
        return CurrencyFound(code, "text", loose[code][0][0], [])
    return None


def find_currency_code(text: str) -> str | None:
    """The currency the document states (ISO code next to an amount or a label, or an unambiguous
    symbol), or None. A code found only somewhere in the text is not returned."""
    found = find_currency(text)
    return found.code if found is not None and found.how != "text" else None


def match_enum(text: str, options: list) -> object | None:
    norm = text.strip().lower()
    for opt in options:
        if isinstance(opt, str) and opt.lower() == norm:
            return opt
    for opt in options:
        if isinstance(opt, str) and norm.startswith(opt.lower()):
            return opt
    return None


def parse_bool(text: str) -> bool | None:
    t = text.strip().lower()
    if t in {"yes", "y", "true", "paid", "x", "✓", "checked"}:
        return True
    if t in {"no", "n", "false", "unpaid", "unchecked"}:
        return False
    return None
