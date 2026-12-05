"""TXT, CSV and HTML parsing (standard library only)."""

from __future__ import annotations

import csv
import io
from html.parser import HTMLParser

from ..layout import text_to_lines
from ..models import Line, Page, ParsedDocument, Table
from ..security.filetype import Detection, FileType, decode_text

_BLOCK_TAGS = {
    "p",
    "div",
    "br",
    "li",
    "tr",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "section",
    "article",
    "header",
    "footer",
    "table",
    "ul",
    "ol",
    "dt",
    "dd",
    "pre",
    "blockquote",
    "address",
    "title",
}
_SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "head"}


class _HTMLExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.tables: list[list[list[str | None]]] = []
        self._table_stack: list[list[list[str | None]]] = []
        self._cell: list[str] | None = None
        self._skip = 0
        self.title: str | None = None
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP_TAGS and tag != "head":
            self._skip += 1
        if tag == "title":
            self._in_title = True
        if tag == "table":
            self._table_stack.append([])
        elif tag == "tr" and self._table_stack:
            self._table_stack[-1].append([])
        elif tag in ("td", "th") and self._table_stack:
            self._cell = []
        if tag in _BLOCK_TAGS:
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP_TAGS and tag != "head" and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in_title = False
        if tag in ("td", "th") and self._table_stack and self._cell is not None:
            text = " ".join("".join(self._cell).split()) or None
            if not self._table_stack[-1]:
                self._table_stack[-1].append([])
            self._table_stack[-1][-1].append(text)
            self._cell = None
            self.chunks.append("\t")
        elif tag == "table" and self._table_stack:
            rows = [r for r in self._table_stack.pop() if any(r)]
            if rows:
                self.tables.append(rows)
        if tag in _BLOCK_TAGS:
            self.chunks.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title = (self.title or "") + data.strip()
            return
        if self._skip:
            return
        if self._cell is not None:
            self._cell.append(data)
        self.chunks.append(data)


def _normalise_ws(text: str) -> str:
    out = []
    for raw in text.split("\n"):
        parts = [" ".join(p.split()) for p in raw.split("\t")]
        line = "\t".join(p for p in parts if p)
        if line.strip():
            out.append(line)
    return "\n".join(out)


def parse_text_like(data: bytes, det: Detection, options) -> ParsedDocument:
    text = decode_text(data)
    if det.file_type == FileType.HTML:
        extractor = _HTMLExtractor()
        extractor.feed(text)
        extractor.close()
        body = _normalise_ws("".join(extractor.chunks))
        tables = [Table(page=1, rows=rows, source="html") for rows in extractor.tables]
        page = Page(number=1, lines=text_to_lines(body), tables=tables)
        meta = {"title": extractor.title} if extractor.title else {}
        return ParsedDocument(
            file_type="html",
            media_type="text/html",
            parser="html.parser",
            page_count=1,
            pages=[page],
            metadata=meta,
        )
    if det.file_type == FileType.CSV:
        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        rows: list[list[str | None]] = []
        for row in csv.reader(io.StringIO(text), dialect):
            cleaned = [c.strip() or None for c in row]
            if any(cleaned):
                rows.append(cleaned)
        lines = [Line(text="\t".join(c or "" for c in r)) for r in rows]
        tables = [Table(page=1, rows=rows, source="csv")] if rows else []
        return ParsedDocument(
            file_type="csv",
            media_type="text/csv",
            parser="csv",
            page_count=1,
            pages=[Page(number=1, lines=lines, tables=tables)],
            metadata={"rows": len(rows), "delimiter": getattr(dialect, "delimiter", ",")},
        )
    # Plain text: form feeds delimit pages when present.
    chunks = text.split("\f") if "\f" in text else [text]
    pages = [Page(number=i + 1, lines=text_to_lines(chunk)) for i, chunk in enumerate(chunks)]
    return ParsedDocument(
        file_type="txt",
        media_type="text/plain",
        parser="text",
        page_count=len(pages),
        pages=pages,
        metadata={},
    )
