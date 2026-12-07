"""DOCX (python-docx) and XLSX (openpyxl) parsing.

Office formats carry no reliable page geometry, so they are exposed as a single logical page
without bounding boxes. Archive limits are enforced by file-type detection and checked again
here; the text limit is applied while reading, so an oversized document stops before python-docx
builds its full XML tree or before openpyxl has read every sheet.
"""

from __future__ import annotations

import io
import zipfile

from ..errors import CorruptDocument, LimitExceeded
from ..layout import text_to_lines
from ..models import Line, Page, ParsedDocument, Table

_W_T = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"


def _text_limit_error(max_chars: int) -> LimitExceeded:
    return LimitExceeded(
        f"Document text exceeds the limit of {max_chars} characters",
        details={"limit_chars": max_chars},
    )


def _check_archive(data: bytes, options, kind: str, main_part: str = "") -> zipfile.ZipInfo | None:
    """Re-check the expansion limit and return ``main_part``'s entry (None if absent)."""
    limit = getattr(options, "max_zip_uncompressed", None)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
    except (zipfile.BadZipFile, ValueError) as exc:
        raise CorruptDocument(f"The {kind} file could not be read") from exc
    total = sum(i.file_size for i in infos)
    if limit is not None and total > limit:
        raise LimitExceeded(
            "Archive expands beyond the configured limit (possible zip bomb)",
            details={"uncompressed_bytes": total, "limit_bytes": limit},
        )
    return next((i for i in infos if main_part and i.filename == main_part), None)


def _prescan_docx_text(data: bytes, part: zipfile.ZipInfo, max_chars: int) -> None:
    """Stream word/document.xml and stop once its text passes ``max_chars``.

    Runs only when the part is larger than the text limit (text cannot be longer than the XML
    holding it), with memory bounded by clearing elements as they are read.
    """
    if part.file_size <= max_chars:
        return
    from lxml import etree

    chars = 0
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf, zf.open(part) as stream:
            for _event, elem in etree.iterparse(
                stream, events=("end",), resolve_entities=False, no_network=True, load_dtd=False
            ):
                if elem.tag == _W_T and elem.text:
                    chars += len(elem.text)
                    if chars > max_chars:
                        raise _text_limit_error(max_chars)
                elem.clear(keep_tail=True)
                parent = elem.getparent()
                if parent is not None:
                    while elem.getprevious() is not None:
                        del parent[0]
    except LimitExceeded:
        raise
    except Exception as exc:
        raise CorruptDocument("The DOCX file could not be read") from exc


def _cell_text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text = str(value).strip()
    return text or None


def parse_docx(data: bytes, options) -> ParsedDocument:
    part = _check_archive(data, options, "DOCX", "word/document.xml")
    if part is not None:
        _prescan_docx_text(data, part, options.max_text_chars)
    try:
        import docx  # python-docx
        from docx.document import Document as _Doc  # noqa: F401
        from docx.table import Table as DocxTable
        from docx.text.paragraph import Paragraph

        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise CorruptDocument("The DOCX file could not be read") from exc

    lines: list[Line] = []
    tables: list[Table] = []
    body = document.element.body
    # Walk the body in order so paragraphs and tables keep their reading order.
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = Paragraph(child, document).text
            lines.extend(text_to_lines(text))
        elif tag == "tbl":
            tbl = DocxTable(child, document)
            rows = [[_cell_text(c.text) for c in row.cells] for row in tbl.rows]
            rows = [r for r in rows if any(r)]
            if rows:
                tables.append(Table(page=1, rows=rows, source="docx"))
                for r in rows:
                    lines.append(Line(text="\t".join(c or "" for c in r)))
    props = document.core_properties
    metadata = {
        k: v
        for k, v in {
            "title": props.title,
            "author": props.author,
            "created": props.created.isoformat() if props.created else None,
            "modified": props.modified.isoformat() if props.modified else None,
        }.items()
        if v
    }
    return ParsedDocument(
        file_type="docx",
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        parser="python-docx",
        page_count=1,
        pages=[Page(number=1, lines=lines, tables=tables)],
        metadata=metadata,
        warnings=["DOCX has no fixed pagination; content is reported as one logical page"],
    )


def parse_xlsx(data: bytes, options) -> ParsedDocument:
    _check_archive(data, options, "XLSX")
    try:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise CorruptDocument("The XLSX file could not be read") from exc
    pages: list[Page] = []
    warnings: list[str] = []
    max_cells = 200_000
    cells_seen = 0
    chars_seen = 0
    try:
        for idx, ws in enumerate(wb.worksheets, start=1):
            if idx > options.max_pages:
                warnings.append(f"Only the first {options.max_pages} sheets were processed")
                break
            rows: list[list[str | None]] = []
            for row in ws.iter_rows(values_only=True):
                cells_seen += len(row)
                if cells_seen > max_cells:
                    warnings.append("Spreadsheet truncated at 200,000 cells")
                    break
                cleaned = [_cell_text(v) for v in row]
                chars_seen += sum(len(c) for c in cleaned if c)
                if chars_seen > options.max_text_chars:
                    raise _text_limit_error(options.max_text_chars)
                if any(cleaned):
                    rows.append(cleaned)
            # Trim fully empty trailing columns.
            width = max((max((i + 1 for i, c in enumerate(r) if c), default=0) for r in rows), default=0)
            rows = [r[:width] for r in rows]
            lines = [Line(text="\t".join(c or "" for c in r)) for r in rows]
            tables = [Table(page=idx, rows=rows, source="xlsx")] if rows else []
            pages.append(Page(number=idx, lines=lines, tables=tables))
            if cells_seen > max_cells:
                break
        sheet_names = list(wb.sheetnames)
    except LimitExceeded:
        raise
    except Exception as exc:  # malformed sheet XML is only read lazily, while iterating
        raise CorruptDocument("The XLSX file could not be read") from exc
    finally:
        wb.close()
    return ParsedDocument(
        file_type="xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        parser="openpyxl",
        page_count=len(pages),
        pages=pages,
        metadata={"sheets": sheet_names},
        warnings=warnings,
    )
