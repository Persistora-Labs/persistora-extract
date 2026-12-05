"""PNG / JPEG parsing via local OCR."""

from __future__ import annotations

import io

from PIL import Image, ImageOps

from ..errors import OCRUnavailable
from ..layout import build_lines
from ..models import Page, ParsedDocument
from ..security.filetype import Detection
from ..security.limits import open_image_safely

MAX_OCR_SIDE = 4000


def prepare_image(data: bytes, max_pixels: int) -> Image.Image:
    img = open_image_safely(data, max_pixels)
    img = ImageOps.exif_transpose(img)  # respect camera orientation
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    return img


def image_to_png(data: bytes, max_pixels: int, max_side: int = 2000) -> bytes:
    img = prepare_image(data, max_pixels)
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def parse_image(data: bytes, det: Detection, options, progress) -> ParsedDocument:
    progress("parsing")
    img = prepare_image(data, options.max_image_pixels)
    width, height = img.size
    metadata = {"width_px": width, "height_px": height}
    page = Page(number=1, width=float(width), height=float(height), unit="px")
    warnings: list[str] = []
    ocr_used = False
    if options.ocr == "off":
        warnings.append("OCR disabled: no text extracted from image")
    else:
        engine = None
        try:
            engine = options.ocr_engine()
        except OCRUnavailable as exc:
            warnings.append(f"OCR unavailable: {exc.message}")
        if engine is not None:
            progress("ocr")
            scale = 1.0
            work = img
            if max(width, height) > MAX_OCR_SIDE:
                scale = MAX_OCR_SIDE / max(width, height)
                work = img.resize((int(width * scale), int(height * scale)))
            words = engine.recognize(work)
            if scale != 1.0:
                for w in words:
                    if w.bbox:
                        w.bbox = tuple(round(v / scale, 2) for v in w.bbox)  # type: ignore[assignment]
            page.lines = build_lines(words, float(width))
            page.ocr = True
            confs = [w.confidence for w in words if w.confidence is not None]
            page.ocr_confidence = round(sum(confs) / len(confs), 4) if confs else None
            ocr_used = True
    return ParsedDocument(
        file_type=det.file_type.value,
        media_type=det.media_type,
        parser="pillow+ocr",
        page_count=1,
        pages=[page],
        metadata=metadata,
        warnings=warnings,
        ocr_used=ocr_used,
        ocr_engine=options.ocr_engine_name if ocr_used else None,
    )
