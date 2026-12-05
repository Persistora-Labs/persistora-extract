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


def _xlsx_with_entity(secret_path) -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    wb.active["A1"] = "placeholder"
    buf = io.BytesIO()
    wb.save(buf)
    src = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                xml = data.decode("utf-8")
                doctype = f'<!DOCTYPE x [<!ENTITY xxe SYSTEM "{secret_path.as_uri()}">]>'
                start, end = xml.index("<sheetData"), xml.index("</sheetData>") + len("</sheetData>")
                row = '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>&xxe;</t></is></c></row></sheetData>'
                xml = doctype + xml[:start] + row + xml[end:]
                data = xml.encode("utf-8")
            dst.writestr(item, data)
    return out.getvalue()


def test_xlsx_external_entities_are_not_resolved(tmp_path, settings):
    from persistora_extract.errors import CorruptDocument
    from persistora_extract.pipeline import parse_document

    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET-XXE-CONTENT", encoding="utf-8")
    data = _xlsx_with_entity(secret)
    assert b"<!ENTITY xxe" in zipfile.ZipFile(io.BytesIO(data)).read("xl/worksheets/sheet1.xml")
    try:
        doc = parse_document(data, "book.xlsx", settings)
    except CorruptDocument:
        return  # refused: fine
    assert "TOP-SECRET-XXE-CONTENT" not in doc.text


def test_tsv_is_parsed_as_a_table(settings):
    from persistora_extract.pipeline import parse_document

    data = b"Item\tQty\tPrice\nWidget\t2\t4.50\nGadget\t1\t10.00\n"
    assert detect_file_type(data, "items.tsv").file_type == FileType.CSV
    doc = parse_document(data, "items.tsv", settings)
    rows = doc.pages[0].tables[0].rows
    assert rows[0] == ["Item", "Qty", "Price"] and rows[2] == ["Gadget", "1", "10.00"]
