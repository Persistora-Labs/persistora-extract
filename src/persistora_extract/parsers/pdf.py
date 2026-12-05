"""PDF parsing with pdfplumber (text, words, tables) and pypdfium2 (rendering for OCR).

PyMuPDF is intentionally not used: it is AGPL-licensed, which is incompatible with
distributing Persistora Extract under Apache-2.0 without imposing AGPL obligations.
"""

from __future__ import annotations

import contextlib
import io
import logging
from datetime import datetime

import pdfplumber
import pypdfium2 as pdfium
from PIL import Image

from ..errors import CorruptDocument, EmptyDocument, EncryptedDocument, LimitExceeded, OCRUnavailable
from ..layout import build_lines
from ..models import Page, ParsedDocument, Table, Word, union_bbox

log = logging.getLogger(__name__)

MIN_TEXT_CHARS_PER_PAGE = 20


def _open_pdfium(data: bytes) -> pdfium.PdfDocument:
    try:
        return pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        msg = str(exc).lower()
        if "password" in msg:
            raise EncryptedDocument("The PDF is password-protected") from exc
        raise CorruptDocument("The PDF is malformed and could not be opened") from exc


def _metadata(pdf: pdfium.PdfDocument) -> dict:
    meta: dict = {}
    try:
        raw = pdf.get_metadata_dict(skip_empty=True)
    except Exception:  # pragma: no cover - metadata is best effort
        return meta
    for key, value in raw.items():
        if not isinstance(value, str):
            continue
        value = value.strip()[:500]
        if key in ("CreationDate", "ModDate") and value.startswith("D:"):
            with contextlib.suppress(ValueError):
                value = datetime.strptime(value[2:16], "%Y%m%d%H%M%S").isoformat()
        meta[key[0].lower() + key[1:]] = value
    return meta


def render_page(pdf: pdfium.PdfDocument, index: int, dpi: int, max_pixels: int) -> tuple[Image.Image, float]:
    page = pdf[index]
    width_pt, height_pt = page.get_size()
    scale = dpi / 72.0
    if width_pt * height_pt * scale * scale > max_pixels:
        scale = (max_pixels / max(width_pt * height_pt, 1)) ** 0.5
    bitmap = page.render(scale=scale)
    return bitmap.to_pil(), scale


def render_page_png(data: bytes, page_number: int, dpi: int = 110, max_pixels: int = 20_000_000) -> bytes:
    """Render one page (1-based) to PNG bytes for previews."""
    pdf = _open_pdfium(data)
    try:
        if page_number < 1 or page_number > len(pdf):
            raise LimitExceeded("Page number out of range")
        img, _ = render_page(pdf, page_number - 1, dpi, max_pixels)
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()
    finally:
        pdf.close()


def _plumber_words(page) -> list[Word]:
    words = page.extract_words(keep_blank_chars=False, use_text_flow=False, x_tolerance=1.5, y_tolerance=3)
    return [
        Word(
            text=w["text"],
            bbox=(round(w["x0"], 2), round(w["top"], 2), round(w["x1"], 2), round(w["bottom"], 2)),
        )
        for w in words
        if w["text"].strip()
    ]


def _plumber_tables(page, page_number: int) -> list[Table]:
    tables: list[Table] = []
    try:
        found = page.find_tables()
    except Exception:  # pragma: no cover - pdfplumber edge cases
        return tables
    for t in found:
        try:
            rows = t.extract()
        except Exception:  # noqa: S112  # pragma: no cover - skip a malformed table
            continue
        clean = [[(c.strip() if isinstance(c, str) else None) for c in row] for row in rows]
        clean = [r for r in clean if any(c for c in r)]
        if len(clean) < 2 or max(len(r) for r in clean) < 2:
            continue
        row_boxes = []
        for r in t.rows:
            cells = [c for c in r.cells if c is not None]
            row_boxes.append(union_bbox([tuple(round(v, 2) for v in c) for c in cells]))  # type: ignore[misc]
        tables.append(
            Table(
                page=page_number,
                rows=clean,
                bbox=tuple(round(v, 2) for v in t.bbox),  # type: ignore[arg-type]
                source="pdf_ruling",
                row_bboxes=row_boxes if len(row_boxes) == len(rows) else None,
            )
        )
    return tables


def parse_pdf(data: bytes, options, progress) -> ParsedDocument:
    progress("parsing")
    pdf = _open_pdfium(data)
    warnings: list[str] = []
    try:
        page_count = len(pdf)
        if page_count == 0:
            raise EmptyDocument("The PDF has no pages")
        if page_count > options.max_pages:
            raise LimitExceeded(
                f"The PDF has {page_count} pages; the limit is {options.max_pages}",
                details={"page_count": page_count, "limit": options.max_pages},
            )
        metadata = _metadata(pdf)
        metadata["page_count"] = page_count
        pages: list[Page] = []
        try:
            plumber = pdfplumber.open(io.BytesIO(data))
        except Exception as exc:
            msg = str(exc).lower()
            if "password" in msg or "encrypt" in msg:
                raise EncryptedDocument("The PDF is encrypted and cannot be read") from exc
            raise CorruptDocument("The PDF text layer could not be read") from exc
        with plumber:
            for idx in range(page_count):
                ppage = plumber.pages[idx]
                width, height = float(ppage.width), float(ppage.height)
                try:
                    words = _plumber_words(ppage)
                    tables = _plumber_tables(ppage, idx + 1)
                except Exception as exc:
                    warnings.append(f"Page {idx + 1}: text layer unreadable ({type(exc).__name__})")
                    words, tables = [], []
                text_chars = sum(len(w.text) for w in words)
                page = Page(
                    number=idx + 1, width=round(width, 2), height=round(height, 2), unit="pt", tables=tables
                )
                needs_ocr = options.ocr == "force" or (
                    options.ocr == "auto" and text_chars < MIN_TEXT_CHARS_PER_PAGE
                )
                if needs_ocr:
                    engine = None
                    try:
                        engine = options.ocr_engine()
                    except OCRUnavailable as exc:
                        warnings.append(f"OCR unavailable: {exc.message}")
                    if engine is not None:
                        progress("ocr")
                        img, scale = render_page(pdf, idx, options.ocr_dpi, options.max_image_pixels)
                        ocr_words = engine.recognize(img)
                        # Convert pixel coordinates back to PDF points so the page has one unit.
                        words = [
                            Word(
                                text=w.text,
                                bbox=tuple(round(v / scale, 2) for v in w.bbox) if w.bbox else None,  # type: ignore[arg-type]
                                confidence=w.confidence,
                            )
                            for w in ocr_words
                        ]
                        page.ocr = True
                        confs = [w.confidence for w in words if w.confidence is not None]
                        page.ocr_confidence = round(sum(confs) / len(confs), 4) if confs else None
                        progress("parsing")
                page.lines = build_lines(words, width)
                pages.append(page)
    finally:
        pdf.close()
    ocr_used = any(p.ocr for p in pages)
    return ParsedDocument(
        file_type="pdf",
        media_type="application/pdf",
        parser="pdfplumber+pypdfium2",
        page_count=page_count,
        pages=pages,
        metadata=metadata,
        warnings=warnings,
        ocr_used=ocr_used,
        ocr_engine=options.ocr_engine_name if ocr_used else None,
    )
