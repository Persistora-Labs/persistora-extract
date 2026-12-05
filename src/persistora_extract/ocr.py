"""Local OCR engines.

* ``rapidocr`` (default): RapidOCR with the PP-OCR ONNX models bundled in its wheel. Runs on
  CPU, needs no system packages and never downloads models at runtime.
* ``tesseract``: the Tesseract CLI, invoked without a shell. Requires the ``tesseract``
  binary (installed in the Docker image).

Both return :class:`~persistora_extract.models.Word` objects in image pixel coordinates.
"""

from __future__ import annotations

import csv
import io
import shutil
import subprocess
import threading
from typing import Protocol

from PIL import Image

from .errors import OCRUnavailable, ProcessingTimeout
from .models import Word


class OCREngine(Protocol):
    name: str

    def recognize(self, image: Image.Image) -> list[Word]: ...


class RapidOCREngine:
    name = "rapidocr"
    _lock = threading.Lock()
    _engine = None

    def __init__(self) -> None:
        try:
            import rapidocr  # noqa: F401
        except ImportError as exc:  # pragma: no cover - dependency is required
            raise OCRUnavailable("RapidOCR is not installed") from exc

    @classmethod
    def _get(cls):
        with cls._lock:
            if cls._engine is None:
                from rapidocr import RapidOCR

                cls._engine = RapidOCR(params={"Global.log_level": "error"})
            return cls._engine

    def recognize(self, image: Image.Image) -> list[Word]:
        import numpy as np

        engine = self._get()
        arr = np.asarray(image.convert("RGB"))
        with self._lock:  # the ONNX sessions are shared; serialise calls
            result = engine(arr, return_word_box=True)
        words: list[Word] = []
        word_results = getattr(result, "word_results", None) or ()
        line_scores = list(getattr(result, "scores", None) or ())
        if not getattr(result, "txts", None):
            return words  # nothing detected (e.g. a blank page)
        for idx, line in enumerate(word_results):
            if not isinstance(line, list | tuple):
                continue
            line_score = float(line_scores[idx]) if idx < len(line_scores) else None
            for item in line:
                if not isinstance(item, list | tuple) or len(item) < 3:
                    continue
                text, score, box = item[0], item[1], item[2]
                if not str(text).strip():
                    continue
                xs = [float(p[0]) for p in box]
                ys = [float(p[1]) for p in box]
                conf = float(score) if score is not None else line_score
                words.append(Word(text=str(text), bbox=(min(xs), min(ys), max(xs), max(ys)), confidence=conf))
        return words


class TesseractEngine:
    name = "tesseract"

    def __init__(self, cmd: str = "tesseract", lang: str = "eng", timeout: float = 120) -> None:
        resolved = shutil.which(cmd)
        if not resolved:
            raise OCRUnavailable(f"Tesseract binary '{cmd}' was not found on PATH")
        if not lang.replace("+", "").isalnum():
            raise OCRUnavailable("Invalid Tesseract language code")
        self.cmd = resolved
        self.lang = lang
        self.timeout = timeout

    def recognize(self, image: Image.Image) -> list[Word]:
        buf = io.BytesIO()
        image.convert("RGB").save(buf, format="PNG")
        try:
            # Arguments are a fixed list: no shell, no user-controlled flags.
            proc = subprocess.run(  # noqa: S603
                [self.cmd, "stdin", "stdout", "-l", self.lang, "--psm", "3", "tsv"],
                input=buf.getvalue(),
                capture_output=True,
                timeout=self.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ProcessingTimeout("Tesseract OCR timed out") from exc
        if proc.returncode != 0:
            raise OCRUnavailable("Tesseract failed: " + proc.stderr.decode("utf-8", "replace")[:300])
        words: list[Word] = []
        reader = csv.DictReader(
            io.StringIO(proc.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE
        )
        for row in reader:
            text = (row.get("text") or "").strip()
            if not text:
                continue
            try:
                left, top = float(row["left"]), float(row["top"])
                width, height = float(row["width"]), float(row["height"])
                conf = float(row.get("conf") or -1)
            except (KeyError, ValueError):
                continue
            words.append(
                Word(
                    text=text,
                    bbox=(left, top, left + width, top + height),
                    confidence=conf / 100 if conf >= 0 else None,
                )
            )
        return words


def get_ocr_engine(
    name: str, *, tesseract_cmd: str = "tesseract", tesseract_lang: str = "eng"
) -> OCREngine | None:
    if name == "none":
        return None
    if name == "tesseract":
        return TesseractEngine(tesseract_cmd, tesseract_lang)
    return RapidOCREngine()
