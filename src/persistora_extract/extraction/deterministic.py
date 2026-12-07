"""Deterministic, schema-driven extraction (no LLM).

For every field in the user's JSON Schema we search the parsed document for its labels
(aliases), read the value that follows the label (same segment, next segment, or the
aligned text below), and coerce it to the field's JSON type. Arrays of objects (line items)
are recovered from ruled tables or from text laid out in columns. Every value carries its
page, supporting text and, when the parser provides geometry, a bounding box.

Values are never invented: if no labelled, type-compatible value is found the field is null.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..models import BBoxT, Line, Page, ParsedDocument, Segment, Table, union_bbox
from .fields import FieldSpec, SchemaPlan, TableSpec, build_plan, empty_instance, norm_label, set_path
from .normalize import (
    detect_date_order,
    detect_decimal_separator,
    find_currency,
    find_currency_code,
    match_enum,
    parse_bool,
    parse_date,
    parse_number,
)
from .result import Evidence, FieldResult, Quality, level_for

_LEAD_SEPS = " \t:：-–—=|>#.)"
_TITLE_WORDS = {
    norm_label(w)
    for w in [
        "invoice",
        "tax invoice",
        "commercial invoice",
        "proforma invoice",
        "receipt",
        "sales receipt",
        "purchase order",
        "order",
        "statement",
        "bank statement",
        "account statement",
        "quote",
        "quotation",
        "bill",
        "bill of lading",
        "packing list",
        "delivery note",
        "credit note",
        "original",
        "copy",
        "duplicate",
        "page",
        "resume",
        "curriculum vitae",
        "cv",
        "contract",
        "agreement",
        "policy",
        "certificate of insurance",
        "utility bill",
        "electricity bill",
        "water bill",
        "statement of account",
    ]
}
_METHOD_WEIGHT = {
    "same_line": 0.92,
    "next_segment": 0.88,
    "below": 0.78,
    "inline": 0.72,
    "table": 0.86,
    "header_block": 0.5,
    "letterhead": 0.62,  # letterhead name with evidence that it names a business
    "document_scan": 0.5,
    "section": 0.7,
    "pattern_scan": 0.62,
}
_PHONE_RX = re.compile(r"(\+?\d[\d\s().-]{7,}\d)")
_EMAIL_URL_RX = re.compile(r"@|www\.|https?://|\.com\b|\.org\b|\.net\b", re.I)

# Words that may sit between an amount's label and the amount without being the amount: a
# rate ("(8%)", "@ 20 %"), a tax code ("TAX:VAT", "GST"), a bracketed note ("(incl. VAT)").
# "Sales Tax (8%): 52.00" and "TAX:VAT (4.75%): 11.35 $" read as 52.00 and 11.35, never 8 or 4.75.
_RATE = r"\(?\s*@?\s*\d{1,2}(?:[.,]\d{1,3})?\s*%\s*\)?"
_QUALIFIER_RX = re.compile(
    r"^[\s:：\-–—=/.]*(?:"
    + _RATE
    + r"|(?:VAT|GST|HST|PST|QST|IVA|TVA|MwSt|USt|sales\s+tax|tax)\b"
    + r"|\([^()\d]{0,30}\)"
    + r"|(?:@|at|rate|on|of|incl\.?|excl\.?|included|amount)(?![\w])"
    + r")",
    re.I,
)
_PERCENT_RX = re.compile(r"\d{1,2}(?:[.,]\d{1,3})?\s*%")
# A line that is only an amount, with an optional currency sign or code: "$ 12.00", "52.00 USD".
_AMOUNT_ONLY_RX = re.compile(
    r"(?:[A-Z]{3}\s?)?[$€£¥₹]?\s?-?\d[\d,.' ]*(?:\s?[$€£¥₹])?(?:\s?[A-Z]{3})?", re.UNICODE
)


def strip_qualifiers(text: str) -> tuple[str, list[str]]:
    """Remove rate and tax-code qualifiers at the start of ``text``; return the rest and the rates."""
    rates: list[str] = []
    while True:
        m = _QUALIFIER_RX.match(text)
        if not m or m.end() == 0 or not m.group(0).strip(" :：-–—=/"):
            return text, rates
        rates.extend(r.replace(" ", "") for r in _PERCENT_RX.findall(m.group(0)))
        text = text[m.end() :]


def match_label_at(text: str, alias: str) -> int | None:
    """If ``text`` starts with ``alias`` (ignoring spaces/punctuation), return the end offset."""
    n = len(text)
    i = 0
    while i < n and not (text[i].isalnum() or text[i] == "#"):
        i += 1
    if i >= n:
        return None
    consumed = 0
    while i < n and consumed < len(alias):
        ch = text[i]
        if ch.isalnum() or ch == "#":
            if ch.lower() != alias[consumed]:
                return None
            consumed += 1
        i += 1
    if consumed < len(alias):
        return None
    if i < n and text[i].isalnum():
        prev, cur = text[i - 1], text[i]
        camel = prev.islower() and cur.isupper()  # OCR dropped a space: "InvoiceNumber"
        alpha_digit = prev.isalpha() and cur.isdigit()
        if not (camel or alpha_digit):
            return None
    return i


def strip_seps(text: str) -> str:
    return text.lstrip(_LEAD_SEPS).strip()


@dataclass
class LineRef:
    page: Page
    pos: int  # index of the line within the page
    order: int  # index within the document
    line: Line
    segments: list[Segment]


@dataclass
class Candidate:
    value: Any
    raw: str
    method: str
    rank: int
    order: int
    page: int
    text: str
    bbox: BBoxT | None
    confidence: float | None = None
    ambiguous: bool = False
    currency: str | None = None
    notes: list[str] = field(default_factory=list)
    review: list[str] = field(default_factory=list)  # reasons a person should check the value
    label: str | None = None  # the alias that matched, for label-based candidates

    @property
    def score(self) -> float:
        s = _METHOD_WEIGHT.get(self.method, 0.6) - 0.02 * min(self.rank, 10)
        if self.ambiguous:
            s -= 0.2
        if self.confidence is not None:
            s *= 0.55 + 0.45 * max(0.0, min(1.0, self.confidence))
        return round(max(0.05, min(1.0, s)), 3)


class DocIndex:
    def __init__(self, doc: ParsedDocument, plan: SchemaPlan, date_order: str = "MDY"):
        self.doc = doc
        self.plan = plan
        self.date_order = date_order
        text = doc.text
        self.decimal_hint = detect_decimal_separator(text)
        # The document's currency, for amounts printed without it ("10.005" in a dinar invoice).
        self.currency_hint = find_currency_code(text)
        self.date_hint = detect_date_order(text)
        self.label_norms = sorted(plan.all_label_norms(), key=len, reverse=True)
        # Column labels of the schema's tables: a line made of them is a table header.
        self.column_norms = {n for t in plan.tables for c in t.columns for _, n in c.alias_norms}
        # Review reasons for fields the extractor could not settle (e.g. a rate but no amount).
        self.review: dict[str, list[str]] = {}
        self.by_page: dict[int, list[LineRef]] = {}
        self.all: list[LineRef] = []
        order = 0
        for page in doc.pages:
            refs = []
            for pos, line in enumerate(page.lines):
                ref = LineRef(page=page, pos=pos, order=order, line=line, segments=line.segments())
                refs.append(ref)
                self.all.append(ref)
                order += 1
            self.by_page[page.number] = refs

    # --- helpers ---------------------------------------------------------------------------
    def looks_like_label(self, text: str) -> bool:
        # Party headings ("Ship to:", "Buyer") are labels even when no field of the schema uses them.
        for alias in (*self.label_norms, *_PARTY_LABELS):
            pos = match_label_at(text, alias)
            if pos is None:
                continue
            rest = text[pos:].strip()
            if not rest or rest.startswith((":", "：")) or not strip_seps(rest):
                return True
        return False

    def cut_at_next_label(self, text: str) -> str:
        """Truncate a free-text value where another known label (followed by ':') begins."""
        for m in re.finditer(r"\s+", text):
            tail = text[m.end() :]
            for alias in self.label_norms:
                if len(alias) < 3:
                    continue
                pos = match_label_at(tail, alias)
                if pos is not None and tail[pos:].lstrip().startswith((":", "：")):
                    return text[: m.start()]
        return text

    def is_table_header(self, ref: LineRef, seg_index: int) -> bool:
        """True if the line is a table's column header ("Description  Qty  Price  Tax  Amount"):
        a value below one of its labels is a table cell, not that field's value."""
        others = [s for k, s in enumerate(ref.segments) if k != seg_index]
        if len(others) < 2:
            return False
        hits = sum(1 for s in others if norm_label(s.text) in self.column_norms)
        return hits >= 2

    def below(
        self, ref: LineRef, seg_index: int, seg: Segment, count: int = 1
    ) -> list[tuple[LineRef, Segment]]:
        lines = self.by_page.get(ref.page.number, [])
        out: list[tuple[LineRef, Segment]] = []
        if seg.bbox is None or ref.line.bbox is None:
            for nxt in lines[ref.pos + 1 : ref.pos + 1 + count]:
                if not nxt.segments:
                    break
                cand = nxt.segments[seg_index] if seg_index < len(nxt.segments) else nxt.segments[0]
                if len(nxt.segments) != len(ref.segments) and seg_index != 0:
                    break
                out.append((nxt, cand))
            return out
        x0, top, x1, bottom = seg.bbox
        line_h = max(bottom - top, 1.0)
        tol = line_h * 1.5
        last_bottom = bottom
        for nxt in lines[ref.pos + 1 : ref.pos + 8]:
            if nxt.line.bbox is None:
                break
            if nxt.line.bbox[1] - last_bottom > line_h * 3.2:
                break
            best: tuple[float, Segment] | None = None
            for s in nxt.segments:
                if s.bbox is None:
                    continue
                overlap = min(s.bbox[2], x1 + tol) - max(s.bbox[0], x0 - tol)
                if overlap > 0 and s.bbox[0] < x1 + tol and (best is None or overlap > best[0]):
                    best = (overlap, s)
            if best is None:
                continue
            out.append((nxt, best[1]))
            last_bottom = best[1].bbox[3]  # type: ignore[index]
            if len(out) >= count:
                break
        return out

    # --- value coercion ---------------------------------------------------------------------
    def coerce(self, spec: FieldSpec, text: str) -> tuple[Any, str, bool, str | None, list[str]] | None:
        text = text.strip()
        if not text:
            return None
        notes: list[str] = []
        if spec.enum:
            val = match_enum(self.cut_at_next_label(text), spec.enum)
            return (val, text, False, None, notes) if val is not None else None
        if spec.type in ("number", "integer"):
            pn = parse_number(text, self.decimal_hint, self.currency_hint)
            if pn is None:
                return None
            if spec.type == "integer":
                if not float(pn.value).is_integer():
                    return None
                value: Any = int(pn.value)
            else:
                value = round(pn.value, 6)
            if pn.ambiguous:
                notes.append("ambiguous thousands/decimal separator")
            return value, pn.raw, pn.ambiguous, pn.currency, notes
        if spec.type == "boolean":
            b = parse_bool(text.split()[0])
            return (b, text, False, None, notes) if b is not None else None
        if spec.format in ("date", "date-time"):
            pd = parse_date(text, self.date_order, self.date_hint)
            if pd is None:
                return None
            if pd.ambiguous:
                notes.append(f"ambiguous day/month order; interpreted as {self.date_hint or self.date_order}")
            return pd.iso, pd.raw, pd.ambiguous, None, notes
        value = self.cut_at_next_label(text)
        if spec.value_mode == "token":
            value = value.split()[0] if value.split() else ""
        if spec.pattern:
            try:
                m = re.search(spec.pattern, value)
            except re.error:
                m = None
            if not m:
                return None
            value = m.group(0)
        value = value.strip(" ,;|")[:500]
        if not value or not any(ch.isalnum() for ch in value):
            return None
        if self.looks_like_label(value):
            return None
        return value, value, False, None, notes


def _value_bbox(seg: Segment, start_char: int) -> BBoxT | None:
    if not seg.words or seg.bbox is None:
        return None
    boxes = []
    offset = 0
    for w in seg.words:
        end = offset + len(w.text)
        if end > start_char:
            boxes.append(w.bbox)
        offset = end + 1
    return union_bbox(boxes) or seg.bbox


def _label_candidates(spec: FieldSpec, index: DocIndex) -> list[Candidate]:
    cands: list[Candidate] = []
    aliases = spec.alias_norms
    is_num = spec.type in ("number", "integer")
    for ref in index.all:
        for si, seg in enumerate(ref.segments):
            starts = [0] + [m.end() for m in re.finditer(r"\s+", seg.text)]
            for st in starts:
                sub = seg.text[st:]
                hit = None
                for rank, alias in aliases:
                    pos = match_label_at(sub, alias)
                    if pos is not None:
                        hit = (rank, pos, alias)
                        break
                if hit is None:
                    continue
                rank, pos, alias = hit
                inline = st > 0
                rem_raw = sub[pos:]
                rates: list[str] = []
                if is_num:
                    # "Sales Tax (8%): 52.00", "TAX:VAT (4.75%): 11.35": skip the rate and the code.
                    rem_raw, rates = strip_qualifiers(rem_raw)
                has_colon = rem_raw.lstrip().startswith((":", "："))
                if inline and not has_colon and not is_num and spec.format != "date":
                    continue
                if not has_colon and spec.type == "string" and _money_segments(ref) >= 2:
                    continue  # "From  ...  $19.16  2.00  $38.32" is a table row, not a label
                rem = strip_seps(rem_raw)
                if rem:
                    co = index.coerce(spec, rem)
                    if co:
                        start_char = st + len(sub) - len(rem_raw.lstrip(_LEAD_SEPS))
                        c = _cand(
                            co,
                            "inline" if inline else "same_line",
                            rank,
                            ref,
                            seg,
                            _value_bbox(seg, start_char),
                        )
                        c.label = alias
                        cands.append(c)
                        break
                    # A short qualifier with the value in the next segment ("Tax (8%)  $12.00")
                    # was removed above, so for amounts other words after the label mean the
                    # label is part of a sentence or a description ("Tax physical."), unless
                    # they read as the rest of a longer label ("Total Due:  2,000.00").
                    if (
                        inline
                        or (is_num and not _label_tail(rem_raw))
                        or len(rem) > 12
                        or si + 1 >= len(ref.segments)
                    ):
                        if rates:
                            _note_rate_only(spec, index, rates, ref)
                        break
                if inline:
                    # "8% Sales Tax  52.00": the label ends its segment and only a rate precedes it.
                    prefix_rest, _ = strip_qualifiers(seg.text[:st])
                    if not (is_num and not rem and not strip_seps(prefix_rest)):
                        break
                    rates.extend(r.replace(" ", "") for r in _PERCENT_RX.findall(seg.text[:st]))
                # Label without a value in the same segment: look right, then below.
                if si + 1 < len(ref.segments):
                    nxt = ref.segments[si + 1]
                    if not index.looks_like_label(nxt.text):
                        co = index.coerce(spec, nxt.text)
                        if co:
                            c = _cand(co, "next_segment", rank, ref, nxt, nxt.bbox)
                            c.label = alias
                            cands.append(c)
                            break
                if rem:
                    break
                if is_num and index.is_table_header(ref, si):
                    break  # the value below a column label is a table cell, e.g. a line's tax
                found = len(cands)
                below = index.below(ref, si, seg, count=max(spec.lines, 1))
                if below and not index.looks_like_label(below[0][1].text):
                    if spec.lines > 1 and spec.type == "string":
                        parts = [s.text for _, s in below if not index.looks_like_label(s.text)]
                        joined = ", ".join(parts)
                        co = index.coerce(spec, joined)
                        if co:
                            c = _cand(
                                co,
                                "below",
                                rank,
                                below[0][0],
                                below[0][1],
                                union_bbox([s.bbox for _, s in below]),
                            )
                            c.text = " / ".join(r.line.text for r, _ in below)
                            c.label = alias
                            cands.append(c)
                    else:
                        bref, bseg = below[0]
                        co = index.coerce(spec, bseg.text)
                        if co and rates and not _AMOUNT_ONLY_RX.fullmatch(bseg.text.strip()):
                            # "TAX 10.00 %" over an OCR fragment ("G 0 T TA"): a rate's amount
                            # is printed beside it, so only a line that is an amount counts.
                            co = None
                        if co:
                            c = _cand(co, "below", rank, bref, bseg, bseg.bbox)
                            c.label = alias
                            cands.append(c)
                if rates and len(cands) == found:
                    _note_rate_only(spec, index, rates, ref)
                break
    return cands


def _label_tail(rest: str) -> bool:
    """Words after a matched label that still belong to the label: "Due:", "Due", "Amount Due"
    (capitalised, at most two words, no full stop), as opposed to a sentence ("physical.")."""
    text = rest.strip()
    if text.endswith((":", "：")):
        return True
    words = text.split()
    return 0 < len(words) <= 2 and all(w[:1].isupper() for w in words) and not text.endswith(".")


def _money_segments(ref: LineRef) -> int:
    """How many segments of the line are amounts."""
    return sum(
        1
        for sg in ref.segments
        if re.fullmatch(r"[^\w\s]?\s?[S$€£]?\s?-?\d[\d,.]*\.\d{2}\s?[^\w\s]?", sg.text.strip())
    )


def _note_rate_only(spec: FieldSpec, index: DocIndex, rates: list[str], ref: LineRef) -> None:
    """Remember that a labelled rate was printed without an amount next to it."""
    reason = (
        f"A rate ({', '.join(dict.fromkeys(rates))}) is printed on page {ref.page.number} "
        f'("{ref.line.text.strip()[:80]}") but no amount was found next to it. '
        "Enter the amount from the document."
    )
    reasons = index.review.setdefault(spec.path, [])
    if reason not in reasons:
        reasons.append(reason)


def _cand(co, method: str, rank: int, ref: LineRef, seg: Segment, bbox: BBoxT | None) -> Candidate:
    value, raw, ambiguous, currency, notes = co
    return Candidate(
        value=value,
        raw=raw,
        method=method,
        rank=rank,
        order=ref.order,
        page=ref.page.number,
        text=ref.line.text,
        bbox=bbox,
        confidence=seg.confidence,
        ambiguous=ambiguous,
        currency=currency,
        notes=list(notes),
    )


# Labels that introduce the other party (the customer, the delivery address). The names under
# them are never the supplier.
_PARTY_LABELS = [
    norm_label(x)
    for x in [
        "bill to",
        "billed to",
        "bill_to",
        "invoice to",
        "invoiced to",
        "ship to",
        "ship_to",
        "shipped to",
        "shipping address",
        "deliver to",
        "delivery address",
        "sold to",
        "buyer",
        "customer",
        "client",
        "consignee",
        "recipient",
        "attention",
        "attn",
    ]
]
_COMPANY_RX = re.compile(
    r"\b(?:inc|incorporated|llc|llp|lp|ltd|limited|co|corp|corporation|company|group|gmbh|ag|sa|sas|sarl|"
    r"bv|nv|plc|pty|pte|oy|ab|srl|spa|kg|holdings|partners|associates|industries|enterprises|services|"
    r"solutions|studio|studios|supply|supplies|trading|sons|brothers|bros)\b\.?"
    r"|\s(?:&|and)\s",
    re.I,
)
_HYPHEN_NAME_RX = re.compile(r"^[A-Z][a-z]+(?:-[A-Z][a-z]+)+$")  # "Kelly-Moss"
_ADDRESS_RX = re.compile(
    r"\b(?:street|st\.|road|rd\.|avenue|ave\.?|suite|apt\.?|unit|floor|blvd|lane|ln\.|drive|dr\.|"
    r"po box|p\.o\. box)\b|\b[A-Z]{2}\s+\d{5}(?:-\d{4})?\b",
    re.I,
)
_DOMAIN_RX = re.compile(r"(?:@|www\.|https?://(?:www\.)?)([a-z0-9][a-z0-9-]{2,})\.", re.I)
_LETTERS_RX = re.compile(r"[A-Za-z]+")


def _company_key(text: str) -> str:
    return "".join(ch.lower() for ch in text if ch.isalnum())


def _looks_like_junk(text: str) -> bool:
    """OCR of logo artwork or noise: mostly one- and two-letter fragments, few letters."""
    runs = _LETTERS_RX.findall(text)
    letters = sum(len(r) for r in runs)
    if letters < 3 or letters < len(text.replace(" ", "")) * 0.6:
        return True
    short = sum(1 for r in runs if len(r) <= 2)
    return len(runs) >= 2 and short * 2 > len(runs)


def _is_title(text: str) -> bool:
    n = norm_label(text)
    for t in _TITLE_WORDS:
        if n == t or (n.startswith(t) and len(n) - len(t) < 3):
            return True
        if len(n) >= 5 and t.startswith(n) and len(t) - len(n) <= 3:  # OCR cut it short
            return True
    return False


def _block_labels(spec: FieldSpec, index: DocIndex) -> list[str]:
    """Labels whose block is never the letterhead: party headings (bill to, ship to, buyer),
    the labels of the schema's other free-text fields (a purchase order's "Vendor:" block is
    not its letterhead) and table column headings (line items sit below them)."""
    labels = set(_PARTY_LABELS)
    for f in index.plan.fields:
        if f is spec or f.type != "string" or f.format or f.enum:
            continue
        labels.update(n for _, n in f.alias_norms if len(n) >= 2)
    labels.update(n for n in index.column_norms if len(n) >= 4)
    return sorted(labels, key=len, reverse=True)


def _party_blocks(index: DocIndex, refs: list[LineRef], labels: list[str]) -> set[tuple[int, int]]:
    """(line order, segment index) of every segment in a labelled block (bill to, ship to,
    vendor, a table column) near the top of the page."""
    out: set[tuple[int, int]] = set()
    for i, ref in enumerate(refs):
        for si, seg in enumerate(ref.segments):
            if not any(match_label_at(seg.text, p) is not None for p in labels):
                continue
            out.add((ref.order, si))
            if seg.bbox is None:
                for nxt in refs[i + 1 : i + 5]:
                    out.update((nxt.order, k) for k in range(len(nxt.segments)))
                continue
            x0, _, x1, bottom = seg.bbox
            width = max(x1 - x0, 60.0)
            last = bottom
            line_h = max(seg.bbox[3] - seg.bbox[1], 1.0)
            for nxt in refs[i + 1 : i + 8]:
                if nxt.line.bbox is None or nxt.line.bbox[1] - last > line_h * 2.5:
                    break
                hit = False
                for k, s in enumerate(nxt.segments):
                    if s.bbox and min(s.bbox[2], x0 + width * 2) - max(s.bbox[0], x0 - line_h) > 0:
                        out.add((nxt.order, k))
                        last = max(last, s.bbox[3])
                        hit = True
                if not hit:
                    continue
    return out


def _supplier_candidates(spec: FieldSpec, index: DocIndex) -> list[Candidate]:
    """The supplier's name when no label names it: the letterhead of the first page.

    Every segment in the top part of page 1 is a candidate unless it is a title, a label or a
    labelled value, an address, a phone number, an e-mail or web address, logo noise, or part of
    a bill-to / ship-to block. Candidates are ranked by evidence that they name a business (a
    company form such as "Ltd" or "& Sons", the same name in the invoice's web or e-mail
    address), by type size and by position. When the evidence is thin or two candidates are
    close, the value is returned with a review reason instead of being trusted silently.
    """
    if not index.doc.pages:
        return []
    page = index.doc.pages[0]
    refs = index.by_page.get(page.number, [])
    if not refs:
        return []
    geometry = bool(page.height and refs[0].line.bbox)
    region = (
        [r for r in refs if r.line.bbox and r.line.bbox[1] < page.height * 0.4]  # type: ignore[operator]
        if geometry
        else refs[:12]
    )
    blocked = _party_blocks(index, refs, _block_labels(spec, index))
    domains = {_company_key(d) for d in _DOMAIN_RX.findall(page.text)}
    heights = sorted(w.bbox[3] - w.bbox[1] for r in refs for w in r.line.words if w.bbox and w.text.strip())
    median_h = heights[len(heights) // 2] if heights else 0.0
    other_labels = [n for n in index.label_norms if len(n) >= 4]

    scored: list[tuple[float, Candidate, list[str]]] = []
    for ref in region:
        for si, seg in enumerate(ref.segments):
            text = seg.text.strip()
            if (ref.order, si) in blocked or len(norm_label(text)) < 3 or _is_title(text):
                continue
            if ":" in text or index.looks_like_label(text):
                continue
            if any(match_label_at(text, a) is not None for a in other_labels):
                continue  # "Invoice number INV-1", "Date 12/03": a label and its value
            digits = sum(ch.isdigit() for ch in text)
            if digits > len(text) * 0.3 or _EMAIL_URL_RX.search(text) or _PHONE_RX.search(text):
                continue
            if re.match(r"^\d+\s", text) or _ADDRESS_RX.search(text):
                continue
            if _looks_like_junk(text):
                continue
            h = max((w.bbox[3] - w.bbox[1] for w in seg.words if w.bbox), default=0.0)
            key = _company_key(text)
            company = bool(_COMPANY_RX.search(text) or _HYPHEN_NAME_RX.match(text))
            core = _company_key(_COMPANY_RX.sub(" ", text))
            web = any(
                len(d) >= 5 and (key == d or key in d or d in key or (len(core) >= 5 and core in d))
                for d in domains
            )
            tokens = text.split()
            logo_like = len(tokens) == 1 and text.isupper() and median_h and h > median_h * 1.6
            if logo_like and not web:
                continue  # a word drawn as a logo, not confirmed anywhere else on the page
            evidence = []
            score = 1.0
            if company:
                score += 1.0
                evidence.append("company form")
            if web:
                score += 1.5
                evidence.append("matches the web or e-mail address")
            if median_h and h:
                score += 0.5 * max(0.0, min(h / median_h - 1.0, 1.0))
            if geometry and ref.line.bbox:
                score += 0.5 * (1.0 - min(ref.line.bbox[1] / (page.height * 0.4), 1.0))  # type: ignore[operator]
            if seg.confidence is not None and seg.confidence < 0.85:
                score -= 0.5
            c = Candidate(
                value=text,
                raw=text,
                method="header_block",
                rank=0,
                order=ref.order,
                page=ref.page.number,
                text=ref.line.text,
                bbox=seg.bbox,
                confidence=seg.confidence,
                notes=["taken from the letterhead of the first page (no supplier label found)"],
            )
            scored.append((score, c, evidence))
    if not scored:
        return []
    scored.sort(key=lambda x: (-x[0], x[1].order))
    best_score, best, evidence = scored[0]
    if evidence:
        best.notes.append("evidence: " + ", ".join(evidence))
        best.method = "letterhead"
    else:
        best.review.append(
            "No label names the supplier and nothing on the page confirms this name "
            "(no company form, not in the web or e-mail address). Check it against the letterhead."
        )
    if len(scored) > 1:
        second_score, second, second_evidence = scored[1]
        if (
            second_evidence
            and best_score - second_score < 0.6
            and _company_key(second.value) != _company_key(best.value)
        ):
            best.review.append(f'Two names could be the supplier: "{best.value}" and "{second.value}".')
    return [best]


def _currency_candidates(spec: FieldSpec, index: DocIndex) -> list[Candidate]:
    """The currency printed with the amounts or after a currency or total label, else an
    unambiguous symbol. A code found only somewhere else in the text ("CAD drawings") is
    returned with a review reason, never trusted silently."""
    found = find_currency(index.doc.text)
    if found is None:
        return []
    ref = next((r for r in index.all if r.line.text == found.line), None) or next(
        (r for r in index.all if found.line.strip() and found.line.strip() in r.line.text), None
    )
    if ref is None:
        return []
    review: list[str] = []
    if found.how == "text":
        review.append(
            f'"{found.code}" appears in the document ("{found.line.strip()[:80]}") but not next to an '
            "amount or after a currency label. Check the invoice currency."
        )
    if found.others:
        review.append(
            f"Amounts are printed in more than one currency ({', '.join([found.code, *found.others])}); "
            f"{found.code} was taken because it is printed most often. Check the invoice currency."
        )
    notes = {
        "amount": "currency code printed next to an amount",
        "label": "currency code after a currency or total label",
        "symbol": "unambiguous currency symbol found in the document text",
        "text": "currency code found in the document text, not next to an amount",
    }
    return [
        Candidate(
            value=found.code,
            raw=found.code,
            method="document_scan",
            rank=0,
            order=ref.order,
            page=ref.page.number,
            text=ref.line.text,
            bbox=ref.line.bbox,
            confidence=ref.line.confidence,
            notes=[notes[found.how]],
            review=review,
        )
    ]


def _pattern_candidates(spec: FieldSpec, index: DocIndex) -> list[Candidate]:
    if not spec.pattern:
        return []
    try:
        rx = re.compile(spec.pattern)
    except re.error:
        return []
    for ref in index.all:
        m = rx.search(ref.line.text)
        if m:
            return [
                Candidate(
                    value=m.group(0).strip(),
                    raw=m.group(0),
                    method="pattern_scan",
                    rank=0,
                    order=ref.order,
                    page=ref.page.number,
                    text=ref.line.text,
                    bbox=ref.line.bbox,
                    confidence=ref.line.confidence,
                    notes=["matched the field pattern without a label"],
                )
            ]
    return []


_BULLET_RX = re.compile(r"^\s*(?:[-•*▪●◦·]|\d+[.)])\s+")


def _section_lines(spec: FieldSpec, index: DocIndex) -> tuple[LineRef, list[LineRef]] | None:
    aliases = [a for _, a in spec.alias_norms]
    for i, ref in enumerate(index.all):
        n = norm_label(ref.line.text)
        if n not in aliases:
            continue
        body: list[LineRef] = []
        for nxt in index.all[i + 1 : i + 60]:
            t = nxt.line.text.strip()
            nn = norm_label(t)
            heading = (
                len(t.split()) <= 4
                and not _BULLET_RX.match(t)
                and (t.isupper() or t.endswith(":") or nn in index.label_norms)
                and not any(ch.isdigit() for ch in t)
            )
            if heading:
                break
            body.append(nxt)
        if body:
            return ref, body
    return None


def _section_candidate(spec: FieldSpec, index: DocIndex) -> Candidate | None:
    found = _section_lines(spec, index)
    if not found:
        return None
    heading, body = found
    if spec.type == "array":
        items: list[str] = []
        for ref in body:
            t = _BULLET_RX.sub("", ref.line.text).strip()
            parts = (
                [p.strip() for p in re.split(r"[,;•|]", t)] if not _BULLET_RX.match(ref.line.text) else [t]
            )
            items.extend(p for p in parts if p)
        value: Any = items[:100]
    else:
        value = " ".join(r.line.text.strip() for r in body)[:4000]
    if not value:
        return None
    return Candidate(
        value=value,
        raw=heading.line.text,
        method="section",
        rank=0,
        order=heading.order,
        page=heading.page.number,
        text=" / ".join(r.line.text for r in body[:5]),
        bbox=union_bbox([r.line.bbox for r in body]),
        confidence=min((c for c in (r.line.confidence for r in body) if c is not None), default=None),
    )


def _choose(cands: list[Candidate], pick: str) -> Candidate | None:
    if not cands:
        return None
    best_score = max(c.score for c in cands)
    top = [c for c in cands if c.score >= best_score - 1e-9]
    if pick == "last":
        return max(top, key=lambda c: c.order)
    if pick in ("max", "min") and all(isinstance(c.value, int | float) for c in top):
        return (max if pick == "max" else min)(top, key=lambda c: c.value)
    return min(top, key=lambda c: c.order)


def _to_field_result(path: str, cand: Candidate | None, method_prefix: str = "deterministic") -> FieldResult:
    if cand is None:
        return FieldResult(
            path=path, status="missing", quality=Quality(score=0.0, level="low", signals=["not_found"])
        )
    signals = [f"method={cand.method}", f"alias_rank={cand.rank}"]
    if cand.confidence is not None:
        signals.append(f"ocr_confidence={cand.confidence:.2f}")
    if cand.ambiguous:
        signals.append("ambiguous_parse")
    score = cand.score
    review = list(cand.review)
    doubt = _ambiguity_review(cand)
    if doubt and doubt not in review:
        review.append(doubt)
    if review:
        signals.append("needs_review")
    return FieldResult(
        path=path,
        value=cand.value,
        status="extracted",
        method=f"{method_prefix}:{cand.method}",
        evidence=Evidence(page=cand.page, text=cand.text[:500], bbox=cand.bbox),
        quality=Quality(score=score, level=level_for(score), signals=signals),
        notes=cand.notes,
        review=review,
    )


def _ambiguity_review(cand: Candidate) -> str | None:
    """A review reason for a value the document does not settle: a date that reads either way
    round, an amount whose separator can be thousands or decimals."""
    if not cand.ambiguous:
        return None
    if isinstance(cand.value, str):
        return (
            f'The date "{cand.raw}" can be read as day/month or month/day and nothing in the document '
            f"settles the order; it was read as {cand.value}. Check it against the document."
        )
    if isinstance(cand.value, int | float):
        shown = str(int(cand.value)) if float(cand.value).is_integer() else repr(float(cand.value))
        return (
            f'In "{cand.raw}" the separator can mean thousands or decimals and nothing in the document '
            f"settles it; it was read as {shown}. Check it against the document."
        )
    return None


def _conflict_review(cands: list[Candidate], chosen: Candidate) -> str | None:
    """A review reason when labelled lines give different values ("GST 60.17" and "VAT 21.52")."""
    labelled = [c for c in cands if c.method in ("same_line", "inline", "next_segment")]
    lines = {c.order: c for c in labelled}
    values = {round(c.value, 4) if isinstance(c.value, int | float) else c.value for c in lines.values()}
    if len(lines) < 2 or len(values) < 2:
        return None
    listed = "; ".join(f'"{c.text.strip()[:60]}"' for c in sorted(lines.values(), key=lambda c: c.order)[:4])
    return (
        f"{len(lines)} lines could hold this value: {listed}. "
        f"{chosen.raw} was taken; if several apply (two taxes, say), enter their total."
    )


# --- tables ---------------------------------------------------------------------------------


def _cover_with_aliases(text: str, columns: list[FieldSpec]) -> list[tuple[FieldSpec, int, int]] | None:
    """Split a header string into consecutive column labels, or return None."""
    opts = sorted(
        ((c, a) for c in columns for _, a in c.alias_norms),
        key=lambda ca: -len(ca[1]),
    )
    out: list[tuple[FieldSpec, int, int]] = []
    pos = 0
    used: set[str] = set()
    while pos < len(text):
        rest = text[pos:]
        stripped = len(rest) - len(rest.lstrip(" \t:|/.()#"))
        if stripped == len(rest):
            break
        hit = None
        for col, alias in opts:
            if col.name in used:
                continue
            end = match_label_at(rest, alias)
            if end is not None and (end >= len(rest) or not rest[end].isalnum()):
                hit = (col, pos + stripped, pos + end)
                break
        if hit is None:
            return None
        out.append(hit)
        used.add(hit[0].name)
        pos = hit[2]
    return out or None


@dataclass
class _Col:
    spec: FieldSpec
    x0: float | None
    x1: float | None
    order: int

    @property
    def center(self) -> float | None:
        return None if self.x0 is None or self.x1 is None else (self.x0 + self.x1) / 2

    @property
    def numeric(self) -> bool:
        return self.spec.type in ("number", "integer")


def _is_stop(text: str, stop_norms: list[str]) -> bool:
    for s in stop_norms:
        pos = match_label_at(text, s)
        if pos is None:
            continue
        rest = text[pos:].strip()
        if not rest or rest[0] in ":(" or parse_number(strip_seps(rest)) is not None or rest[0] in "$€£₹":
            return True
    return False


def _header_columns(ref: LineRef, spec: TableSpec) -> list[_Col] | None:
    cols: list[_Col] = []
    covered = 0
    for seg in ref.segments:
        cover = _cover_with_aliases(seg.text, spec.columns)
        if cover is None:
            continue
        covered += 1
        for col, start, end in cover:
            if seg.words and all(w.bbox for w in seg.words):
                bb = _char_range_bbox(seg, start, end)
                cols.append(_Col(col, bb[0] if bb else None, bb[2] if bb else None, len(cols)))
            else:
                cols.append(_Col(col, None, None, len(cols)))
    names = {c.spec.name for c in cols}
    if len(names) < 2 or len(names) != len(cols):
        return None
    if covered < max(1, int(len(ref.segments) * 0.6)):
        return None
    if not any(c.numeric for c in cols):
        return None
    return cols


def _char_range_bbox(seg: Segment, start: int, end: int) -> BBoxT | None:
    boxes = []
    offset = 0
    for w in seg.words:
        w_end = offset + len(w.text)
        if w_end > start and offset < end:
            boxes.append(w.bbox)
        offset = w_end + 1
    return union_bbox(boxes)


_SPACE_GROUPED_RX = re.compile(r"\d \d{3}[.,]\d")


@dataclass
class _Token:
    text: str
    center: float | None
    numeric: bool
    bbox: BBoxT | None


def _row_tokens(ref: LineRef, decimal_hint: str | None) -> list[_Token]:
    tokens: list[_Token] = []
    for seg in ref.segments:
        parts = seg.text.split()
        whole = seg.text.strip()
        if len(parts) > 1 and _SPACE_GROUPED_RX.search(whole):
            pn = parse_number(whole, decimal_hint)
            if pn is not None and pn.raw == whole:
                # "1 234,56": one amount with spaces between the thousands, not two numbers.
                c = (seg.bbox[0] + seg.bbox[2]) / 2 if seg.bbox else None
                tokens.append(_Token(whole, c, True, seg.bbox))
                continue
        if parts and all(
            parse_number(p, decimal_hint) is not None or p in {"$", "€", "£", "x", "@"} for p in parts
        ):
            if seg.words and all(w.bbox for w in seg.words) and len(seg.words) == len(parts):
                for w in seg.words:
                    if parse_number(w.text, decimal_hint) is not None:
                        tokens.append(_Token(w.text, (w.bbox[0] + w.bbox[2]) / 2, True, w.bbox))  # type: ignore[index]
            else:
                c = (seg.bbox[0] + seg.bbox[2]) / 2 if seg.bbox else None
                for p in parts:
                    if parse_number(p, decimal_hint) is not None:
                        tokens.append(_Token(p, c, True, seg.bbox))
        else:
            c = (seg.bbox[0] + seg.bbox[2]) / 2 if seg.bbox else None
            tokens.append(_Token(seg.text, c, False, seg.bbox))
    return tokens


def _assign_row(tokens: list[_Token], cols: list[_Col]) -> dict[str, str]:
    num_cols = [c for c in cols if c.numeric]
    text_cols = [c for c in cols if not c.numeric]
    nums = [t for t in tokens if t.numeric]
    texts = [t for t in tokens if not t.numeric]
    out: dict[str, str] = {}
    geometric = all(c.center is not None for c in cols) and all(t.center is not None for t in tokens)
    if geometric:
        free = list(num_cols)
        for t in sorted(nums, key=lambda t: t.center or 0):
            if not free:
                break
            best = min(free, key=lambda c: abs((c.center or 0) - (t.center or 0)))
            out[best.spec.name] = t.text
            free.remove(best)
        for t in texts:
            if not text_cols:
                break
            # A single text column (usually the description) absorbs all text in the row.
            best = (
                text_cols[0]
                if len(text_cols) == 1
                else min(text_cols, key=lambda c: abs((c.center or 0) - (t.center or 0)))
            )
            out[best.spec.name] = (out.get(best.spec.name, "") + " " + t.text).strip()
    else:
        # Right-align numbers to the trailing numeric columns, text to text columns in order.
        if nums:
            ordered = sorted(num_cols, key=lambda c: c.order)
            target = ordered[-len(nums) :] if len(nums) <= len(ordered) else ordered
            for col, tok in zip(target, nums[-len(target) :], strict=False):
                out[col.spec.name] = tok.text
        ordered_text = sorted(text_cols, key=lambda c: c.order)
        for col, tok in zip(ordered_text, texts, strict=False):
            out[col.spec.name] = tok.text
        if len(texts) > len(ordered_text) and ordered_text:
            extra = " ".join(t.text for t in texts[len(ordered_text) :])
            out[ordered_text[-1].spec.name] = (out[ordered_text[-1].spec.name] + " " + extra).strip()
    return out


@dataclass
class _Row:
    values: dict[str, Any]
    raw: dict[str, str]
    page: int
    text: str
    bbox: BBoxT | None
    confidence: float | None
    notes: list[str] = field(default_factory=list)


def _coerce_row(raw: dict[str, str], spec: TableSpec, index: DocIndex) -> tuple[dict[str, Any], list[str]]:
    values: dict[str, Any] = {}
    notes: list[str] = []
    for col in spec.columns:
        text = raw.get(col.name)
        if text is None:
            values[col.name] = None
            continue
        if col.type == "string" and not col.format and not col.enum:
            values[col.name] = text.strip()[:500] or None
            continue
        co = index.coerce(col, text)
        values[col.name] = co[0] if co else None
        if co and co[4]:
            notes.extend(f"{col.name}: {n}" for n in co[4])
    return values, notes


def _rows_from_lines(spec: TableSpec, index: DocIndex) -> list[_Row]:
    stop_norms = [norm_label(s) for s in spec.stop if norm_label(s)]
    rows: list[_Row] = []
    for page_no, refs in index.by_page.items():
        i = 0
        while i < len(refs):
            cols = _header_columns(refs[i], spec)
            if cols is None:
                i += 1
                continue
            header = refs[i]
            prev_bottom = header.line.bbox[3] if header.line.bbox else None
            line_h = (header.line.bbox[3] - header.line.bbox[1]) if header.line.bbox else None
            no_number_streak = 0
            pitches: list[float] = []
            prev_top = header.line.bbox[1] if header.line.bbox else None
            j = i + 1
            while j < len(refs):
                ref = refs[j]
                text = ref.line.text.strip()
                first = ref.segments[0].text if ref.segments else text
                if _is_stop(first, stop_norms):
                    break
                if (
                    prev_bottom is not None
                    and ref.line.bbox
                    and line_h
                    and ref.line.bbox[1] - prev_bottom > line_h * 4
                ):
                    break
                if prev_top is not None and ref.line.bbox:
                    pitch = ref.line.bbox[1] - prev_top
                    if len(pitches) >= 2 and pitch > 1.6 * sorted(pitches)[len(pitches) // 2]:
                        break  # a visibly larger gap ends the table (e.g. before the totals block)
                    pitches.append(pitch)
                    prev_top = ref.line.bbox[1]
                if _header_columns(ref, spec) is not None:
                    break
                tokens = _row_tokens(ref, index.decimal_hint)
                if not any(t.numeric for t in tokens):
                    no_number_streak += 1
                    if rows and no_number_streak == 1 and rows[-1].page == page_no:
                        desc_col = next((c for c in cols if not c.numeric), None)
                        if (
                            desc_col
                            and rows[-1].values.get(desc_col.spec.name)
                            and not index.looks_like_label(text)
                        ):
                            rows[-1].values[desc_col.spec.name] += " " + text
                            rows[-1].raw[desc_col.spec.name] = rows[-1].values[desc_col.spec.name]
                            rows[-1].text += " / " + text
                            rows[-1].bbox = union_bbox([rows[-1].bbox, ref.line.bbox])
                    if no_number_streak >= 2:
                        break
                    j += 1
                    if ref.line.bbox:
                        prev_bottom = ref.line.bbox[3]
                    continue
                no_number_streak = 0
                raw = _assign_row(tokens, cols)
                values, notes = _coerce_row(raw, spec, index)
                if any(values.get(c.spec.name) is not None for c in cols if c.numeric):
                    rows.append(
                        _Row(values, raw, page_no, ref.line.text, ref.line.bbox, ref.line.confidence, notes)
                    )
                if ref.line.bbox:
                    prev_bottom = ref.line.bbox[3]
                j += 1
            i = j
    return rows


def _rows_from_tables(spec: TableSpec, index: DocIndex) -> list[_Row]:
    stop_norms = [norm_label(s) for s in spec.stop if norm_label(s)]
    rows: list[_Row] = []
    for page in index.doc.pages:
        for table in page.tables:
            rows.extend(_rows_from_table(table, spec, index, stop_norms))
    return rows


def _rows_from_table(table: Table, spec: TableSpec, index: DocIndex, stop_norms: list[str]) -> list[_Row]:
    mapping: dict[int, FieldSpec] = {}
    header_idx = None
    for hi, header in enumerate(table.rows[:3]):
        mapping = {}
        for ci, cell in enumerate(header):
            if not cell:
                continue
            cover = _cover_with_aliases(cell.replace("\n", " "), spec.columns)
            if cover and len(cover) == 1 and cover[0][0] not in mapping.values():
                mapping[ci] = cover[0][0]
        if len(mapping) >= 2 and any(c.type in ("number", "integer") for c in mapping.values()):
            header_idx = hi
            break
    if header_idx is None:
        return []
    out: list[_Row] = []
    for ri in range(header_idx + 1, len(table.rows)):
        row = table.rows[ri]
        cells = [(c or "").replace("\n", " ").strip() for c in row]
        first = next((c for c in cells if c), "")
        if not first:
            continue
        if _is_stop(first, stop_norms):
            break
        raw = {mapping[ci].name: cells[ci] for ci in mapping if ci < len(cells) and cells[ci]}
        values, notes = _coerce_row(raw, spec, index)
        if not any(v is not None for v in values.values()):
            continue
        bbox = table.row_bboxes[ri] if table.row_bboxes and ri < len(table.row_bboxes) else None
        out.append(_Row(values, raw, table.page, " | ".join(c for c in cells if c), bbox, None, notes))
    return out


def _rows_headerless(spec: TableSpec, index: DocIndex) -> list[_Row]:
    """Receipt-style items without a header row: 'Item name ..... 4.50'."""
    stop_norms = [norm_label(s) for s in spec.stop if norm_label(s)]
    amount_col = next((c for c in spec.columns if c.name in ("amount", "total", "line_total", "price")), None)
    desc_col = next((c for c in spec.columns if c.type == "string"), None)
    qty_col = next((c for c in spec.columns if c.name in ("quantity", "qty")), None)
    unit_col = next(
        (c for c in spec.columns if c.name in ("unit_price", "price") and c is not amount_col), None
    )
    if amount_col is None or desc_col is None:
        return []
    rows: list[_Row] = []
    # An amount with cents (4.50, 1,234.56), or a whole amount with thousands grouping as
    # printed in zero-decimal currencies (16,500 or 40.000 in IDR). A leading zero is not an
    # amount (phone numbers such as 021.555.123); plain integers stay quantities.
    money_rx = re.compile(
        r"(?:(?:[$€£₹]|[Rr][Pp]\.?)\s?)?-?"
        r"(?:\d{1,3}(?:[,.]\d{3})*[.,]\d{2}\b|(?<![\d.,])[1-9]\d{0,2}(?:[,.]\d{3})+(?![\d.,]))"
    )
    started = False
    for ref in index.all:
        text = ref.line.text.strip()
        # "4 Total 31.000": a leading item count does not hide the totals label.
        if _is_stop(text, stop_norms) or _is_stop(re.sub(r"^\d{1,3}\s+", "", text), stop_norms):
            if started or money_rx.search(text):
                break  # items come before the totals block; what follows is payment detail
            continue
        if index.looks_like_label(text.split(":")[0] + ":") and ":" in text:
            continue
        monies = list(money_rx.finditer(text))
        if not monies:
            continue
        last = monies[-1]
        if re.sub(r"[ *A-Za-z]", "", text[last.end() :]) != "":  # only flags like "A"/"*" may follow
            continue
        desc = text[: monies[0].start()].strip(" .-*\t")
        if not desc or not re.search(r"[A-Za-z]{2,}", desc):
            continue
        qty = None
        m = re.match(r"^(\d+(?:[.,]\d+)?)\s*(?:x|×|@|pcs?\b)\s*(.*)$", desc, re.I) or re.match(
            r"^(\d+)\s+(.*)$", desc
        )
        if m and qty_col is not None:
            qty, desc = m.group(1), m.group(2).strip()
        raw = {desc_col.name: desc, amount_col.name: last.group(0)}
        if qty is not None and qty_col is not None:
            raw[qty_col.name] = qty
        if len(monies) >= 2 and unit_col is not None:
            raw[unit_col.name] = monies[-2].group(0)
        values, notes = _coerce_row(raw, spec, index)
        if values.get(amount_col.name) is None:
            continue
        started = True
        rows.append(
            _Row(values, raw, ref.page.number, ref.line.text, ref.line.bbox, ref.line.confidence, notes)
        )
    return rows


def extract_table(spec: TableSpec, index: DocIndex) -> tuple[list[dict[str, Any]] | None, list[FieldResult]]:
    rows = _rows_from_tables(spec, index)
    method = "table"
    if not rows:
        rows = _rows_from_lines(spec, index)
    if not rows and spec.headerless:
        rows = _rows_headerless(spec, index)
        method = "table_headerless"
    if not rows:
        return None, [
            FieldResult(
                path=spec.path,
                status="missing",
                quality=Quality(score=0.0, level="low", signals=["no_table_found"]),
            )
        ]
    items: list[dict[str, Any]] = []
    results: list[FieldResult] = []
    for i, row in enumerate(rows):
        items.append({c.name: row.values.get(c.name) for c in spec.columns})
        for col in spec.columns:
            v = row.values.get(col.name)
            base = _METHOD_WEIGHT["table"] - (0.1 if method == "table_headerless" else 0.0)
            if row.confidence is not None:
                base *= 0.55 + 0.45 * row.confidence
            score = round(base, 3) if v is not None else 0.0
            results.append(
                FieldResult(
                    path=f"{spec.path}[{i}].{col.name}",
                    value=v,
                    status="extracted" if v is not None else "missing",
                    method=f"deterministic:{method}" if v is not None else None,
                    evidence=Evidence(page=row.page, text=row.text[:500], bbox=row.bbox)
                    if v is not None
                    else None,
                    quality=Quality(score=score, level=level_for(score), signals=[f"method={method}"]),
                    notes=[n for n in row.notes if n.startswith(col.name + ":")],
                )
            )
    return items, results


# --- entry point ------------------------------------------------------------------------------


def extract_deterministic(
    doc: ParsedDocument, schema: dict, *, date_order: str = "MDY"
) -> tuple[dict[str, Any], list[FieldResult], list[str]]:
    plan = build_plan(schema)
    index = DocIndex(doc, plan, date_order=date_order)
    data: dict[str, Any] = empty_instance(schema) or {}
    results: list[FieldResult] = []
    warnings: list[str] = []

    for spec in plan.fields:
        cands: list[Candidate] = []
        if spec.strategy in ("label", "header_block", "currency", "pattern"):
            cands = _label_candidates(spec, index)
        if not cands and spec.strategy == "pattern":
            cands = _pattern_candidates(spec, index)
        if not cands and spec.strategy == "header_block":
            cands = _supplier_candidates(spec, index)
        if not cands and spec.strategy == "currency":
            cands = _currency_candidates(spec, index)
        if spec.strategy == "section_text":
            c = _section_candidate(spec, index)
            cands = [c] if c else _label_candidates(spec, index)
        chosen = _choose(cands, spec.pick)
        if chosen is not None and spec.conflict == "review":
            reason = _conflict_review(cands, chosen)
            if reason:
                chosen.review.append(reason)
        fr = _to_field_result(spec.path, chosen)
        if chosen is None and index.review.get(spec.path):
            fr.review = list(index.review[spec.path])
        results.append(fr)
        if chosen is not None:
            set_path(data, spec.path, chosen.value)

    for spec in plan.lists:
        c = _section_candidate(spec, index)
        fr = _to_field_result(spec.path, c)
        results.append(fr)
        if c is not None:
            set_path(data, spec.path, c.value)

    for tspec in plan.tables:
        items, table_results = extract_table(tspec, index)
        results.extend(table_results)
        set_path(data, tspec.path, items)

    if index.date_hint is None and any(
        r.notes and any("ambiguous day/month" in n for n in r.notes) for r in results
    ):
        warnings.append("Some dates are ambiguous (day/month order could not be inferred from the document)")
    return data, results, warnings
