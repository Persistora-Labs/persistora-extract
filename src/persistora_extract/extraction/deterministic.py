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
    "document_scan": 0.5,
    "section": 0.7,
    "pattern_scan": 0.62,
}
_PHONE_RX = re.compile(r"(\+?\d[\d\s().-]{7,}\d)")
_EMAIL_URL_RX = re.compile(r"@|www\.|https?://|\.com\b|\.org\b|\.net\b", re.I)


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
        self.date_order = date_order
        text = doc.text
        self.decimal_hint = detect_decimal_separator(text)
        self.date_hint = detect_date_order(text)
        self.label_norms = sorted(plan.all_label_norms(), key=len, reverse=True)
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
        for alias in self.label_norms:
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
            pn = parse_number(text, self.decimal_hint)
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
    for ref in index.all:
        for si, seg in enumerate(ref.segments):
            starts = [0] + [m.end() for m in re.finditer(r"\s+", seg.text)]
            for st in starts:
                sub = seg.text[st:]
                hit = None
                for rank, alias in aliases:
                    pos = match_label_at(sub, alias)
                    if pos is not None:
                        hit = (rank, pos)
                        break
                if hit is None:
                    continue
                rank, pos = hit
                inline = st > 0
                rem_raw = sub[pos:]
                has_colon = rem_raw.lstrip().startswith((":", "："))
                if (
                    inline
                    and not has_colon
                    and spec.type not in ("number", "integer")
                    and spec.format != "date"
                ):
                    continue
                rem = strip_seps(rem_raw)
                if rem:
                    co = index.coerce(spec, rem)
                    if co:
                        start_char = st + pos + (len(rem_raw) - len(rem_raw.lstrip(_LEAD_SEPS)))
                        cands.append(
                            _cand(
                                co,
                                "inline" if inline else "same_line",
                                rank,
                                ref,
                                seg,
                                _value_bbox(seg, start_char),
                            )
                        )
                        break
                    # e.g. "Tax (8%)  $12.00": a short qualifier, value in the next segment.
                    if inline or len(rem) > 12 or si + 1 >= len(ref.segments):
                        break
                if inline:
                    break
                # Label without a value in the same segment: look right, then below.
                if si + 1 < len(ref.segments):
                    nxt = ref.segments[si + 1]
                    if not index.looks_like_label(nxt.text):
                        co = index.coerce(spec, nxt.text)
                        if co:
                            cands.append(_cand(co, "next_segment", rank, ref, nxt, nxt.bbox))
                            break
                if rem:
                    break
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
                            cands.append(c)
                    else:
                        bref, bseg = below[0]
                        co = index.coerce(spec, bseg.text)
                        if co:
                            cands.append(_cand(co, "below", rank, bref, bseg, bseg.bbox))
                break
    return cands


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


def _header_block_candidates(spec: FieldSpec, index: DocIndex) -> list[Candidate]:
    if not index.doc.pages:
        return []
    page = index.doc.pages[0]
    refs = index.by_page.get(page.number, [])
    if page.height and refs and refs[0].line.bbox:
        region = [r for r in refs if r.line.bbox and r.line.bbox[1] < page.height * 0.3]
    else:
        region = refs[:6]
    # Only the masthead: stop after the first line that carries a recognised label.
    for k, r in enumerate(region):
        if any(index.looks_like_label(sg.text) or ":" in sg.text for sg in r.segments):
            region = region[: k + 1]
            break
    eligible: list[tuple[float, LineRef, Segment]] = []
    for ref in region:
        for seg in ref.segments:
            text = seg.text.strip()
            n = norm_label(text)
            if (
                len(n) < 3
                or n in _TITLE_WORDS
                or any(n.startswith(t) and len(n) - len(t) < 3 for t in _TITLE_WORDS)
            ):
                continue
            if index.looks_like_label(text) or ":" in text:
                continue
            digits = sum(ch.isdigit() for ch in text)
            if digits > len(text) * 0.3 or _EMAIL_URL_RX.search(text) or _PHONE_RX.search(text):
                continue
            if re.match(r"^\d+\s", text):  # street address
                continue
            heights = [w.bbox[3] - w.bbox[1] for w in seg.words if w.bbox]
            eligible.append((max(heights) if heights else 0.0, ref, seg))
    if not eligible:
        return []
    tallest = max(h for h, _, _ in eligible)
    h, ref, seg = next(e for e in eligible if e[0] >= tallest * 0.95)
    c = Candidate(
        value=seg.text.strip(),
        raw=seg.text.strip(),
        method="header_block",
        rank=0,
        order=ref.order,
        page=ref.page.number,
        text=ref.line.text,
        bbox=seg.bbox,
        confidence=seg.confidence,
        notes=["taken from the prominent text at the top of the first page (no label found)"],
    )
    return [c]


def _currency_candidates(spec: FieldSpec, index: DocIndex) -> list[Candidate]:
    code = find_currency_code(index.doc.text)
    if not code:
        return []
    symbol_for = {v: k for k, v in {"€": "EUR", "£": "GBP", "₹": "INR"}.items()}
    for ref in index.all:
        text = ref.line.text
        if (
            re.search(rf"\b{code}\b", text)
            or (code in symbol_for and symbol_for[code] in text)
            or (code == "IDR" and re.search(r"\b[Rr][Pp]\.?\s?\d", text))  # "Rp 39.600"
        ):
            return [
                Candidate(
                    value=code,
                    raw=code,
                    method="document_scan",
                    rank=0,
                    order=ref.order,
                    page=ref.page.number,
                    text=ref.line.text,
                    bbox=ref.line.bbox,
                    confidence=ref.line.confidence,
                    notes=["currency code or unambiguous symbol found in the document text"],
                )
            ]
    return []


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
    return FieldResult(
        path=path,
        value=cand.value,
        status="extracted",
        method=f"{method_prefix}:{cand.method}",
        evidence=Evidence(page=cand.page, text=cand.text[:500], bbox=cand.bbox),
        quality=Quality(score=score, level=level_for(score), signals=signals),
        notes=cand.notes,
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
            cands = _header_block_candidates(spec, index)
        if not cands and spec.strategy == "currency":
            cands = _currency_candidates(spec, index)
        if spec.strategy == "section_text":
            c = _section_candidate(spec, index)
            cands = [c] if c else _label_candidates(spec, index)
        chosen = _choose(cands, spec.pick)
        fr = _to_field_result(spec.path, chosen)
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
