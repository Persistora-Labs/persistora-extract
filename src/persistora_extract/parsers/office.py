"""DOCX (python-docx) and XLSX (openpyxl) parsing.

Office formats carry no reliable page geometry, so they are exposed as a single logical page
without bounding boxes. Archive limits are enforced earlier by file-type detection.
"""

from __future__ import annotations

import io

from ..errors import CorruptDocument
from ..layout import text_to_lines
from ..models import Line, Page, ParsedDocument, Table


def _cell_text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text = str(value).strip()
    return text or None


def parse_docx(data: bytes, options) -> ParsedDocument:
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
    try:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise CorruptDocument("The XLSX file could not be read") from exc
    pages: list[Page] = []
    warnings: list[str] = []
    max_cells = 200_000
    cells_seen = 0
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
