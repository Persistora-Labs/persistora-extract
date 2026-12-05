import io
import zipfile

import pytest

from persistora_extract.errors import LimitExceeded, UnsupportedFileType
from persistora_extract.security.filetype import FileType, detect_file_type
from persistora_extract.security.limits import open_image_safely, sanitize_filename
from tests.conftest import load_fixture


@pytest.mark.parametrize(
    "name,expected",
    [
        ("invoice.pdf", FileType.PDF),
        ("invoice_scanned.png", FileType.PNG),
        ("receipt_scanned.jpg", FileType.JPEG),
        ("invoice.docx", FileType.DOCX),
        ("invoice.xlsx", FileType.XLSX),
        ("items.csv", FileType.CSV),
        ("invoice.txt", FileType.TXT),
        ("invoice.html", FileType.HTML),
    ],
)
def test_detects_supported_types(name, expected):
    assert detect_file_type(load_fixture(name), name).file_type == expected


def test_content_wins_over_extension():
    # A PDF named .png is still a PDF; a PNG named .pdf is still a PNG.
    assert detect_file_type(load_fixture("invoice.pdf"), "photo.png").file_type == FileType.PDF
    assert detect_file_type(load_fixture("invoice_scanned.png"), "doc.pdf").file_type == FileType.PNG


@pytest.mark.parametrize("name", ["program.exe", "legacy.doc"])
def test_rejects_unsupported(name):
    with pytest.raises(UnsupportedFileType):
        detect_file_type(load_fixture(name), name)


def test_rejects_empty_file():
    from persistora_extract.errors import EmptyDocument

    with pytest.raises(EmptyDocument):
        detect_file_type(load_fixture("empty.txt"), "empty.txt")


def test_rejects_random_binary():
    with pytest.raises(UnsupportedFileType):
        detect_file_type(bytes(range(256)) * 20, "x.bin")


def test_zip_bomb_is_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", b"\0" * (3 * 1024 * 1024))
    with pytest.raises(LimitExceeded):
        detect_file_type(buf.getvalue(), "bomb.docx", max_zip_uncompressed=1024 * 1024)


def test_plain_zip_is_unsupported():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("a.txt", "hello")
    with pytest.raises(UnsupportedFileType):
        detect_file_type(buf.getvalue(), "a.zip")


def test_decompression_bomb_image_rejected_before_decode():
    with pytest.raises(LimitExceeded):
        open_image_safely(load_fixture("bomb.png"), max_pixels=50_000_000)


@pytest.mark.parametrize(
    "raw,clean",
    [
        ("../../etc/passwd", "passwd"),
        ("..\\..\\windows\\system32\\cmd.exe", "cmd.exe"),
        ("invoice<script>.pdf", "invoice_script_.pdf"),
        ("", "document"),
        (None, "document"),
        ("....", "document"),
    ],
)
def test_sanitize_filename(raw, clean):
    assert sanitize_filename(raw) == clean
