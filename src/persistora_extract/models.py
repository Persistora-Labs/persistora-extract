"""Core document model produced by parsers and consumed by extractors.

Coordinates: every page declares its own ``unit``. PDF pages use PDF points (1/72 in) with a
top-left origin; images use pixels. ``bbox`` tuples are ``(x0, top, x1, bottom)`` in that unit,
so a UI can scale them with ``x / page.width``. Formats without geometry (DOCX, HTML, TXT, ...)
have ``bbox = None`` everywhere: we never fabricate coordinates.
"""

from __future__ import annotations

import re
from statistics import median
from typing import Any, Literal

from pydantic import BaseModel, Field

BBoxT = tuple[float, float, float, float]

_TEXT_SEGMENT_SPLIT = re.compile(r"\t+| {2,}| \| ")


def union_bbox(boxes: list[BBoxT | None]) -> BBoxT | None:
    real = [b for b in boxes if b is not None]
    if not real:
        return None
    return (
        round(min(b[0] for b in real), 2),
        round(min(b[1] for b in real), 2),
        round(max(b[2] for b in real), 2),
        round(max(b[3] for b in real), 2),
    )


class Word(BaseModel):
    text: str
    bbox: BBoxT | None = None
    confidence: float | None = None


class Segment(BaseModel):
    """A run of words on one line separated from its neighbours by a large horizontal gap."""

    text: str
    words: list[Word] = Field(default_factory=list)
    bbox: BBoxT | None = None

    @property
    def confidence(self) -> float | None:
        confs = [w.confidence for w in self.words if w.confidence is not None]
        return min(confs) if confs else None


class Line(BaseModel):
    text: str
    words: list[Word] = Field(default_factory=list)
    bbox: BBoxT | None = None

    @property
    def confidence(self) -> float | None:
        confs = [w.confidence for w in self.words if w.confidence is not None]
        return min(confs) if confs else None

    def segments(self) -> list[Segment]:
        """Split the line at large gaps (geometry) or at tabs / runs of spaces (plain text)."""
        if self.words and all(w.bbox is not None for w in self.words):
            heights = [w.bbox[3] - w.bbox[1] for w in self.words if w.bbox]  # type: ignore[index]
            line_h = median(heights) if heights else 10.0
            threshold = max(line_h * 0.85, 4.0)
            segs: list[list[Word]] = [[self.words[0]]]
            for prev, cur in zip(self.words, self.words[1:], strict=False):
                gap = cur.bbox[0] - prev.bbox[2]  # type: ignore[index]
                if gap > threshold:
                    segs.append([cur])
                else:
                    segs[-1].append(cur)
            return [
                Segment(text=" ".join(w.text for w in s), words=s, bbox=union_bbox([w.bbox for w in s]))
                for s in segs
            ]
        parts = [p.strip() for p in _TEXT_SEGMENT_SPLIT.split(self.text) if p.strip()]
        return [Segment(text=p) for p in parts] or (
            [Segment(text=self.text.strip())] if self.text.strip() else []
        )


class Table(BaseModel):
    page: int
    rows: list[list[str | None]]
    bbox: BBoxT | None = None
    source: str = "unknown"
    row_bboxes: list[BBoxT | None] | None = None


class Page(BaseModel):
    number: int
    width: float | None = None
    height: float | None = None
    unit: Literal["pt", "px"] | None = None
    lines: list[Line] = Field(default_factory=list)
    tables: list[Table] = Field(default_factory=list)
    ocr: bool = False
    ocr_confidence: float | None = None

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


class ParsedDocument(BaseModel):
    file_type: str
    media_type: str
    parser: str
    page_count: int
    pages: list[Page]
    metadata: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    ocr_used: bool = False
    ocr_engine: str | None = None

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.pages)

    def iter_lines(self):
        for page in self.pages:
            for idx, line in enumerate(page.lines):
                yield page, idx, line

    def summary(self, include_layout: bool = False) -> dict[str, Any]:
        pages = []
        for p in self.pages:
            entry: dict[str, Any] = {
                "number": p.number,
                "width": p.width,
                "height": p.height,
                "unit": p.unit,
                "ocr": p.ocr,
                "ocr_confidence": p.ocr_confidence,
                "text": p.text,
                "tables": [t.model_dump(exclude={"row_bboxes"}) for t in p.tables],
            }
            if include_layout:
                entry["lines"] = [{"text": ln.text, "bbox": ln.bbox} for ln in p.lines]
            pages.append(entry)
        return {
            "file_type": self.file_type,
            "media_type": self.media_type,
            "parser": self.parser,
            "page_count": self.page_count,
            "ocr_used": self.ocr_used,
            "ocr_engine": self.ocr_engine,
            "metadata": self.metadata,
            "pages": pages,
        }
