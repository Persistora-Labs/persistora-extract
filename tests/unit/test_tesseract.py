"""Tesseract engine: argument handling and TSV parsing (fake process), plus a real run when installed."""

import shutil
import subprocess

import pytest
from PIL import Image

from persistora_extract.errors import OCRUnavailable
from persistora_extract.ocr import TesseractEngine, get_ocr_engine
from tests.conftest import FIXTURES

TSV = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
    "1\t1\t0\t0\t0\t0\t0\t0\t400\t300\t-1\t\n"
    "5\t1\t1\t1\t1\t1\t10\t20\t50\t12\t96.5\tTOTAL\n"
    "5\t1\t1\t1\t1\t2\t70\t20\t40\t12\t91\t$14.79\n"
    "5\t1\t1\t1\t1\t3\tbad\t20\t40\t12\t91\tskipped\n"
)


def test_missing_binary_and_bad_language_are_clear_errors(monkeypatch):
    with pytest.raises(OCRUnavailable, match="not found"):
        get_ocr_engine("tesseract", tesseract_cmd="definitely-not-installed-tesseract")
    monkeypatch.setattr(shutil, "which", lambda cmd: "/usr/bin/tesseract")
    with pytest.raises(OCRUnavailable, match="language"):
        TesseractEngine("tesseract", "eng; rm -rf /")


def test_tsv_output_becomes_words_with_boxes(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda cmd: "/usr/bin/tesseract")
    seen = {}

    def fake_run(args, **kwargs):
        seen["args"], seen["kwargs"] = args, kwargs
        return subprocess.CompletedProcess(args, 0, stdout=TSV.encode(), stderr=b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    words = TesseractEngine("tesseract", "eng+deu").recognize(Image.new("RGB", (400, 300), "white"))
    assert seen["args"] == ["/usr/bin/tesseract", "stdin", "stdout", "-l", "eng+deu", "--psm", "3", "tsv"]
    assert "shell" not in seen["kwargs"]
    assert [w.text for w in words] == ["TOTAL", "$14.79"]
    assert words[0].bbox == (10.0, 20.0, 60.0, 32.0) and words[0].confidence == pytest.approx(0.965)


def test_tesseract_failure_is_reported(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda cmd: "/usr/bin/tesseract")
    monkeypatch.setattr(
        subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 1, stdout=b"", stderr=b"boom")
    )
    with pytest.raises(OCRUnavailable, match="boom"):
        TesseractEngine().recognize(Image.new("RGB", (10, 10)))


@pytest.mark.ocr
@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract binary not installed")
def test_real_tesseract_reads_a_receipt():
    with Image.open(FIXTURES / "receipt_scanned.jpg") as img:
        words = get_ocr_engine("tesseract").recognize(img)
    text = " ".join(w.text for w in words).upper()
    assert "TOTAL" in text
