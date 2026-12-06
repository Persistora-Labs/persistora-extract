"""Generate the fictional supplier invoices for the clean-install batch acceptance test.

    python scripts/generate_acceptance_invoices.py

Writes ``tests/fixtures/acceptance/``: 20 one-page PDF invoices from 10 made-up suppliers to
one made-up client, one file that is not a readable PDF, and ``truth.json`` with the values a
bookkeeper would approve. Four layouts:

- ``classic``: letterhead top left, totals with "Sales Tax (8.25%)" and similar wordings.
- ``band``: centred letterhead with a web address, "Billed To" on the right, VAT 20%.
- ``client_first``: the client's "Bill To" block is the first and largest text on the page and
  the supplier's letterhead sits top right: the supplier-versus-customer case.
- ``two_taxes``: GST and PST on separate lines; the tax to approve is their sum.

One classic invoice prints its tax as "State levy (8%)", a wording the engine does not read:
the missed-tax case. Every name and address is fictional; domains use ``.example``.
Output is byte-for-byte reproducible (reportlab ``invariant=1``).
"""

from __future__ import annotations

import io
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "acceptance"
CLIENT = ("Juniper Street Bakery", "77 Juniper Street", "Brookfield, OR 97000")
FOOTER = "Fictional sample for testing. The businesses named on this invoice are not real."


@dataclass
class Supplier:
    name: str
    street: str
    city: str
    domain: str
    prefix: str


SUPPLIERS = [
    Supplier(
        "Larkspur Paper & Print Co.",
        "418 Alder Row, Suite 2",
        "Brookfield, OR 97000",
        "larkspur-print",
        "LPP",
    ),
    Supplier("Harbor & Pine Supply Co.", "9 Wharf Lane", "Port Ellis, OR 97010", "harborpine", "HPS"),
    Supplier("Kestrel Engineering Ltd", "Unit 4, Mill Yard", "Danfield DN4 7QX", "kestrel-eng", "KE"),
    Supplier("Bramblewood Catering LLC", "250 Orchard Avenue", "Brookfield, OR 97002", "bramblewood", "BWC"),
    Supplier(
        "Tidewater Office Supplies Inc.", "1200 Commerce Way", "Salton, OR 97030", "tidewater-office", "TOS"
    ),
    Supplier("Quillfeather Design Studio", "31 Lantern Street", "Harrowgate HG2 9PL", "quillfeather", "QDS"),
    Supplier(
        "Ashgrove Electrical Contractors Inc.",
        "88 Foundry Road",
        "Brookfield, OR 97004",
        "ashgrove-electric",
        "AEC",
    ),
    Supplier("Silverbirch Logistics Ltd", "Dock 7, Eastgate Park", "Calder CR1 3TT", "silverbirch", "SBL"),
    Supplier(
        "Northfield Cleaning Services LLC", "15 Elm Court", "Brookfield, OR 97001", "northfield-clean", "NCS"
    ),
    Supplier("Maple Ridge Hardware Ltd.", "640 Ridge Road", "Kelvale, BC V2X 1A1", "mapleridge-hw", "MRH"),
]


@dataclass
class Invoice:
    file: str
    layout: str
    supplier: str
    invoice_number: str
    invoice_date: str
    subtotal: float
    tax: float
    total_amount: float
    tax_label: str
    note: str = ""


def _items(seed: int) -> list[tuple[str, int, float]]:
    catalogue = [
        ("Printed menus, A4 card", 200, 1.25),
        ("Delivery boxes, medium", 150, 0.84),
        ("Labour, electrician (hours)", 6, 72.50),
        ("Office chairs", 2, 189.00),
        ("Cleaning, kitchen deep clean", 1, 340.00),
        ("Pallet transport, local", 3, 95.00),
        ("Brand guidelines revision", 1, 450.00),
        ("Flour sacks, 25 kg", 12, 18.40),
        ("Copy paper, 5-ream box", 8, 31.90),
        ("Hinges and fixings set", 10, 6.35),
        ("Catering, staff lunch", 24, 14.75),
        ("Window cleaning, front of shop", 1, 120.00),
    ]
    n = 2 + seed % 3
    return [catalogue[(seed * 5 + k * 7) % len(catalogue)] for k in range(n)]


def _money(v: float) -> str:
    return f"{v:,.2f}"


def _iso(day: int) -> str:
    return f"2026-11-{day:02d}"


def _long_date(day: int) -> str:
    return f"{day} November 2026"


def _table(c: canvas.Canvas, y: float, items: list[tuple[str, int, float]]) -> tuple[float, float]:
    c.setFont("Helvetica-Bold", 10)
    c.drawString(72, y, "Description")
    c.drawRightString(380, y, "Qty")
    c.drawRightString(460, y, "Unit Price")
    c.drawRightString(540, y, "Amount")
    c.line(72, y - 6, 540, y - 6)
    c.setFont("Helvetica", 10)
    subtotal = 0.0
    for desc, qty, price in items:
        y -= 22
        amount = round(qty * price, 2)
        subtotal += amount
        c.drawString(72, y, desc)
        c.drawRightString(380, y, str(qty))
        c.drawRightString(460, y, _money(price))
        c.drawRightString(540, y, _money(amount))
    c.line(72, y - 10, 540, y - 10)
    return y - 32, round(subtotal, 2)


def _totals(c: canvas.Canvas, y: float, rows: list[tuple[str, float, bool]]) -> float:
    for label, value, bold in rows:
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 10)
        c.drawString(360, y, label)
        c.drawRightString(540, y, _money(value))
        y -= 18
    return y


def _finish(c: canvas.Canvas) -> bytes:
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(72, 60, FOOTER)
    c.showPage()
    c.save()
    return c.getpdfdata()


def _canvas(title: str) -> canvas.Canvas:
    c = canvas.Canvas(io.BytesIO(), pagesize=LETTER, invariant=1)
    c.setTitle(title)
    return c


def _meta(c: canvas.Canvas, x_label: float, x_value: float, y: float, rows: list[tuple[str, str]]) -> None:
    c.setFont("Helvetica", 10)
    for i, (label, value) in enumerate(rows):
        c.drawString(x_label, y - 15 * i, label)
        c.drawRightString(x_value, y - 15 * i, value)


def classic(
    s: Supplier, number: str, day: int, items, rate: float, tax_label: str
) -> tuple[bytes, float, float]:
    c = _canvas(f"Invoice {number}")
    c.setFont("Helvetica-Bold", 18)
    c.drawString(72, 720, s.name)
    c.setFont("Helvetica", 10)
    c.drawString(72, 704, f"{s.street}, {s.city}")
    c.drawString(72, 690, f"billing@{s.domain}.example")
    c.setFont("Helvetica-Bold", 22)
    c.drawRightString(540, 716, "INVOICE")
    _meta(
        c,
        380,
        540,
        690,
        [("Invoice Number:", number), ("Invoice Date:", _iso(day)), ("Due Date:", _iso(min(day + 30, 30)))],
    )
    c.setFont("Helvetica-Bold", 10)
    c.drawString(72, 630, "Bill To:")
    c.setFont("Helvetica", 10)
    for i, line in enumerate(CLIENT):
        c.drawString(72, 615 - 14 * i, line)
    y, subtotal = _table(c, 550, items)
    tax = round(subtotal * rate, 2)
    _totals(
        c,
        y,
        [("Subtotal", subtotal, False), (tax_label, tax, False), ("Total Due (USD)", subtotal + tax, True)],
    )
    return _finish(c), subtotal, tax


def band(
    s: Supplier, number: str, day: int, items, rate: float, tax_label: str
) -> tuple[bytes, float, float]:
    c = _canvas(f"Invoice {number}")
    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(306, 730, s.name)
    c.setFont("Helvetica", 9)
    c.drawCentredString(306, 716, f"{s.street} · {s.city} · www.{s.domain}.example")
    c.line(72, 706, 540, 706)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(72, 680, "Tax Invoice")
    _meta(c, 72, 250, 660, [("Invoice No.", number), ("Date", _long_date(day))])
    c.setFont("Helvetica-Bold", 10)
    c.drawString(360, 680, "Billed To")
    c.setFont("Helvetica", 10)
    for i, line in enumerate(CLIENT):
        c.drawString(360, 665 - 14 * i, line)
    y, subtotal = _table(c, 590, items)
    tax = round(subtotal * rate, 2)
    _totals(
        c, y, [("Net Total", subtotal, False), (tax_label, tax, False), ("Amount Due", subtotal + tax, True)]
    )
    return _finish(c), subtotal, tax


def client_first(
    s: Supplier, number: str, day: int, items, rate: float, tax_label: str
) -> tuple[bytes, float, float]:
    c = _canvas(f"Invoice {number}")
    c.setFont("Helvetica-Bold", 10)
    c.drawString(72, 730, "BILL TO")
    c.setFont("Helvetica-Bold", 16)
    c.drawString(72, 712, CLIENT[0])
    c.setFont("Helvetica", 10)
    c.drawString(72, 697, CLIENT[1])
    c.drawString(72, 683, CLIENT[2])
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(540, 730, s.name)
    c.setFont("Helvetica", 9)
    c.drawRightString(540, 716, s.street)
    c.drawRightString(540, 704, s.city)
    c.drawRightString(540, 692, f"accounts@{s.domain}.example")
    c.setFont("Helvetica-Bold", 20)
    c.drawString(72, 640, "INVOICE")
    _meta(c, 72, 300, 615, [("Invoice #", number), ("Invoice Date:", _iso(day))])
    y, subtotal = _table(c, 560, items)
    tax = round(subtotal * rate, 2)
    _totals(c, y, [("Subtotal", subtotal, False), (tax_label, tax, False), ("Total", subtotal + tax, True)])
    return _finish(c), subtotal, tax


def two_taxes(
    s: Supplier, number: str, day: int, items, rate: float, tax_label: str
) -> tuple[bytes, float, float]:
    c = _canvas(f"Invoice {number}")
    c.setFont("Helvetica-Bold", 18)
    c.drawString(72, 720, s.name)
    c.setFont("Helvetica", 10)
    c.drawString(72, 704, f"{s.street}, {s.city}")
    c.drawString(72, 690, f"orders@{s.domain}.example")
    c.setFont("Helvetica-Bold", 22)
    c.drawRightString(540, 716, "INVOICE")
    _meta(c, 380, 540, 690, [("Invoice Number:", number), ("Invoice Date:", _iso(day))])
    c.setFont("Helvetica-Bold", 10)
    c.drawString(72, 630, "Bill To:")
    c.setFont("Helvetica", 10)
    for i, line in enumerate(CLIENT):
        c.drawString(72, 615 - 14 * i, line)
    y, subtotal = _table(c, 550, items)
    gst, pst = round(subtotal * 0.05, 2), round(subtotal * 0.07, 2)
    _totals(
        c,
        y,
        [
            ("Subtotal", subtotal, False),
            ("GST (5%)", gst, False),
            ("PST (7%)", pst, False),
            ("Total", subtotal + gst + pst, True),
        ],
    )
    return _finish(c), subtotal, round(gst + pst, 2)


LAYOUTS = {"classic": classic, "band": band, "client_first": client_first, "two_taxes": two_taxes}

# (supplier index, layout, tax rate, tax label, note). Order is the upload order.
PLAN = [
    (0, "classic", 0.0825, "Sales Tax (8.25%)", ""),
    (1, "classic", 0.0825, "Sales Tax (8.25%)", ""),
    (2, "band", 0.20, "VAT 20%", ""),
    (3, "classic", 0.08, "8% Sales Tax", ""),
    (4, "classic", 0.0825, "Sales Tax (8.25%)", ""),
    (6, "client_first", 0.0825, "Sales Tax (8.25%)", "supplier_vs_customer"),
    (5, "band", 0.20, "VAT 20%", ""),
    (0, "classic", 0.08, "State levy (8%)", "missed_tax"),
    (8, "classic", 0.0, "Tax", ""),
    (7, "band", 0.20, "VAT 20%", ""),
    (3, "client_first", 0.08, "Sales Tax (8%)", "supplier_vs_customer"),
    (9, "two_taxes", 0.0, "", "two_taxes"),
    (1, "classic", 0.0825, "Sales Tax (8.25%)", ""),
    (4, "client_first", 0.0825, "Tax (8.25%)", "supplier_vs_customer"),
    (2, "band", 0.20, "VAT 20%", ""),
    (6, "classic", 0.0825, "Sales Tax (8.25%)", ""),
    (8, "classic", 0.0, "Tax", ""),
    (5, "band", 0.20, "VAT 20%", ""),
    (7, "band", 0.20, "VAT 20%", ""),
    (9, "classic", 0.0825, "Sales Tax (8.25%)", "left_unapproved"),
]

INVALID = "scan_2026-11-28.pdf"  # a PDF cut off mid-stream: cannot be read, retrying does not help


def build() -> tuple[dict[str, bytes], list[Invoice]]:
    files: dict[str, bytes] = {}
    truth: list[Invoice] = []
    counters: dict[int, int] = {}
    for k, (si, layout, rate, label, note) in enumerate(PLAN):
        s = SUPPLIERS[si]
        counters[si] = counters.get(si, 0) + 1
        number = f"{s.prefix}-{2040 + 7 * si + counters[si]}"
        day = 1 + (k * 3) % 27
        pdf, subtotal, tax = LAYOUTS[layout](s, number, day, _items(k + si), rate, label)
        name = f"{k + 1:02d}_{s.domain}_{number}.pdf"
        files[name] = pdf
        truth.append(
            Invoice(
                name, layout, s.name, number, _iso(day), subtotal, tax, round(subtotal + tax, 2), label, note
            )
        )
    good = files[truth[0].file]
    files[INVALID] = good[: len(good) // 3]
    return files, truth


def main() -> None:
    files, truth = build()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (OUT / name).write_bytes(data)
    doc = {
        "about": "Fictional invoices for the batch acceptance test; values a bookkeeper would approve.",
        "client": CLIENT[0],
        "invalid_file": INVALID,
        "invoices": [asdict(t) for t in truth],
    }
    (OUT / "truth.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(files)} files and truth.json to {OUT}")


if __name__ == "__main__":
    main()
