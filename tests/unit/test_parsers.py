import pytest

from persistora_extract.config import Settings
from persistora_extract.errors import CorruptDocument, EmptyDocument, EncryptedDocument, LimitExceeded
from persistora_extract.pipeline import parse_document
from tests.conftest import load_fixture

S = Settings(_env_file=None)


def parse(name: str, **kw):
    return parse_document(load_fixture(name), name, kw.pop("settings", S), **kw)


def test_native_pdf_words_have_bboxes_and_metadata():
    doc = parse("invoice.pdf")
    assert doc.file_type == "pdf" and doc.page_count == 1 and not doc.ocr_used
    page = doc.pages[0]
    assert page.unit == "pt" and page.width == pytest.approx(612)
    assert "INVOICE" in page.text
    assert all(w.bbox for line in page.lines for w in line.words)
    # Reading order: masthead before line items before totals.
    text = page.text
    assert text.index("Bill To") < text.index("Description") < text.index("Subtotal")
    assert doc.metadata["page_count"] == 1
    assert doc.metadata.get("author") == "Persistora Extract synthetic generator"


def test_ruled_pdf_table_is_detected():
    doc = parse("invoice_ruled.pdf")
    tables = doc.pages[0].tables
    assert tables and tables[0].source == "pdf_ruling"
    assert tables[0].rows[0][0] == "Item Description"


def test_corrupt_truncated_encrypted_blank():
    with pytest.raises(CorruptDocument):
        parse("corrupt.pdf")
    with pytest.raises(CorruptDocument):
        parse("truncated.pdf")
    with pytest.raises(EncryptedDocument):
        parse("encrypted.pdf")
    blank = parse("blank.pdf", ocr="off")
    assert any("OCR is disabled" in w for w in blank.warnings)


@pytest.mark.ocr
def test_blank_pdf_is_empty_after_ocr():
    with pytest.raises(EmptyDocument):
        parse("blank.pdf")


def test_page_limit():
    with pytest.raises(LimitExceeded):
        parse("invoice.pdf", settings=Settings(max_pages=0, _env_file=None))


def test_docx_keeps_tables_and_order():
    doc = parse("invoice.docx")
    assert doc.file_type == "docx"
    assert doc.pages[0].tables[0].rows[0] == ["Description", "Qty", "Unit Price", "Amount"]
    assert doc.metadata["title"] == "Synthetic invoice"
    assert all(line.bbox is None for line in doc.pages[0].lines)  # no fabricated geometry


def test_xlsx_csv_txt_html():
    xlsx = parse("invoice.xlsx")
    assert xlsx.metadata["sheets"] == ["Invoice"]
    assert ["Cloud hosting (monthly)", "3", "120", "360"] in xlsx.pages[0].tables[0].rows
    csv_doc = parse("items.csv")
    assert csv_doc.pages[0].tables[0].rows[1][0] == "Office chairs"
    txt = parse("invoice.txt")
    assert "Invoice Number: MG-3301" in txt.text
    html = parse("invoice.html")
    assert "alert" not in html.text and "color:red" not in html.text  # scripts/styles stripped
    assert html.metadata["title"] == "Invoice HB-77"
    assert html.pages[0].tables[0].rows[1] == ["Steel brackets", "10", "12.00", "120.00"]


def test_text_limit():
    with pytest.raises(LimitExceeded):
        parse("invoice.txt", settings=Settings(max_text_chars=10, _env_file=None))


@pytest.mark.ocr
def test_scanned_png_is_ocred_with_boxes():
    doc = parse("invoice_scanned.png")
    page = doc.pages[0]
    assert doc.ocr_used and page.ocr and page.unit == "px"
    assert page.ocr_confidence and page.ocr_confidence > 0.8
    assert "INVOICE" in page.text.upper()
    assert all(w.bbox and w.confidence is not None for ln in page.lines for w in ln.words)


@pytest.mark.ocr
def test_image_only_pdf_uses_ocr_in_pdf_points():
    doc = parse("invoice_scanned.pdf")
    page = doc.pages[0]
    assert page.ocr and page.unit == "pt"
    xs = [w.bbox[2] for ln in page.lines for w in ln.words]
    assert max(xs) <= page.width + 1  # OCR boxes converted back to PDF points


def test_ocr_off_skips_images():
    doc = parse("receipt_scanned.jpg", ocr="off")
    assert not doc.ocr_used and doc.pages[0].text == ""
    assert any("OCR disabled" in w for w in doc.warnings)
