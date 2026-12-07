"""Document parsers. Each parser turns raw bytes into a :class:`ParsedDocument`."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from ..config import Settings
from ..errors import EmptyDocument, LimitExceeded
from ..models import ParsedDocument
from ..ocr import OCREngine, get_ocr_engine
from ..security.filetype import DEFAULT_MAX_ZIP_UNCOMPRESSED, Detection, FileType, detect_file_type
from ..security.limits import check_upload_size

OCRMode = Literal["auto", "force", "off"]
ProgressFn = Callable[[str], None]


@dataclass
class ParseOptions:
    ocr: OCRMode = "auto"
    max_pages: int = 100
    max_image_pixels: int = 50_000_000
    max_text_chars: int = 5_000_000
    max_zip_uncompressed: int = DEFAULT_MAX_ZIP_UNCOMPRESSED
    ocr_dpi: int = 200
    ocr_engine_name: str = "rapidocr"
    tesseract_cmd: str = "tesseract"
    tesseract_lang: str = "eng"
    _engine: OCREngine | None = field(default=None, repr=False)
    _engine_loaded: bool = field(default=False, repr=False)

    @classmethod
    def from_settings(
        cls, settings: Settings, *, ocr: OCRMode = "auto", max_pages: int | None = None
    ) -> ParseOptions:
        return cls(
            ocr=ocr,
            max_pages=min(max_pages or settings.max_pages, settings.max_pages),
            max_image_pixels=settings.max_image_pixels,
            max_text_chars=settings.max_text_chars,
            max_zip_uncompressed=int(settings.max_zip_uncompressed_mb * 1024 * 1024),
            ocr_dpi=settings.ocr_dpi,
            ocr_engine_name=settings.ocr_engine,
            tesseract_cmd=settings.tesseract_cmd,
            tesseract_lang=settings.tesseract_lang,
        )

    def ocr_engine(self) -> OCREngine | None:
        if not self._engine_loaded:
            self._engine = get_ocr_engine(
                self.ocr_engine_name, tesseract_cmd=self.tesseract_cmd, tesseract_lang=self.tesseract_lang
            )
            self._engine_loaded = True
        return self._engine


def parse_bytes(
    data: bytes,
    filename: str | None,
    options: ParseOptions,
    *,
    detection: Detection | None = None,
    progress: ProgressFn | None = None,
    max_bytes: int | None = None,
) -> ParsedDocument:
    if max_bytes is not None:
        check_upload_size(len(data), max_bytes)
    det = detection or detect_file_type(data, filename, max_zip_uncompressed=options.max_zip_uncompressed)
    progress = progress or (lambda _stage: None)
    if det.file_type == FileType.PDF:
        from .pdf import parse_pdf

        doc = parse_pdf(data, options, progress)
    elif det.file_type in (FileType.PNG, FileType.JPEG):
        from .image import parse_image

        doc = parse_image(data, det, options, progress)
    elif det.file_type == FileType.DOCX:
        from .office import parse_docx

        doc = parse_docx(data, options)
    elif det.file_type == FileType.XLSX:
        from .office import parse_xlsx

        doc = parse_xlsx(data, options)
    else:
        from .text import parse_text_like

        doc = parse_text_like(data, det, options)

    total_chars = sum(len(p.text) for p in doc.pages)
    if total_chars > options.max_text_chars:
        raise LimitExceeded(
            f"Document text exceeds the limit of {options.max_text_chars} characters",
            details={"chars": total_chars},
        )
    if total_chars == 0 and not any(p.tables for p in doc.pages):
        if doc.file_type in ("png", "jpeg", "pdf") and options.ocr == "off":
            doc.warnings.append("No text layer found and OCR is disabled")
        else:
            raise EmptyDocument("No text could be extracted from the document")
    return doc
