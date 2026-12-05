"""Seeded synthetic document generator with ground truth.

Generates business documents (PDF via reportlab) for every built-in template, in several
layouts and locale conventions, plus "scanned" raster variants (rendered, rotated, noised).
All content is fictional. Ground truth follows the product's policy: values that are not
printed in the document (e.g. a currency shown only as "$") are null.

Usage:
    python -m benchmarks.synthetic --out benchmarks/data --per-template 10 --seed 7
"""

from __future__ import annotations

import argparse
import io
import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import A4, LETTER
from reportlab.pdfgen import canvas

COMPANIES = [
    "Northwind Traders",
    "Bluebird Analytics LLC",
    "Copperleaf Studio",
    "Harbor & Pine Supply Co.",
    "Quantum Ledger Inc.",
    "Silverline Logistics",
    "Maple Grove Bakery",
    "Redwood Systems GmbH",
    "Orchid Health Partners",
    "Atlas Fabrication Ltd",
    "Juniper Cloud Services",
    "Kestrel Engineering",
    "Lumen Office Furniture",
    "Granite Peak Outfitters",
    "Riverbend Coffee Roasters",
    "Sable Security Group",
]
PEOPLE = [
    "Avery Johnson",
    "Priya Raman",
    "Mateo Alvarez",
    "Sofia Rossi",
    "Kenji Watanabe",
    "Amara Okafor",
    "Lena Fischer",
    "Noah Williams",
    "Chloe Dubois",
    "Arjun Mehta",
]
STREETS = ["Market Street", "Oak Avenue", "Harbor Road", "Elm Drive", "King Street", "Industrial Way"]
CITIES = [
    "Springfield, IL 62704",
    "Portland, OR 97205",
    "Austin, TX 78701",
    "Berlin 10115",
    "Leeds LS1 4AP",
    "Toronto, ON M5V 2T6",
]
PRODUCTS = [
    "Consulting services",
    "Cloud hosting (monthly)",
    "Office chairs",
    "Laser printer toner",
    "Network switch 24-port",
    "Website maintenance",
    "Design workshop",
    "USB-C docking station",
    "Annual software license",
    "Copy paper A4 (box)",
    "Data migration",
    "Security audit",
    "Standing desk",
    "Wireless keyboard",
    "Training session (half day)",
]
RECEIPT_ITEMS = [
    "Latte",
    "Blueberry muffin",
    "Croissant",
    "Espresso",
    "Bagel w/ cream cheese",
    "Orange juice",
    "Turkey sandwich",
    "Green tea",
    "Chocolate cookie",
    "Granola bowl",
    "Cappuccino",
    "Water bottle",
]
SKILLS = [
    "Python",
    "SQL",
    "FastAPI",
    "Docker",
    "Kubernetes",
    "TypeScript",
    "React",
    "AWS",
    "Data analysis",
    "Machine learning",
    "Project management",
    "Git",
]


# --- formatting -------------------------------------------------------------------------------


@dataclass
class Locale:
    name: str
    decimal: str
    currency_prefix: str
    currency_code: str | None  # ground truth currency (only when explicit)
    date_style: str


LOCALES = {
    "us": Locale("us", ".", "$", None, "us"),
    "us_code": Locale("us_code", ".", "USD ", "USD", "long"),
    "eu": Locale("eu", ",", "EUR ", "EUR", "dot"),
    "uk": Locale("uk", ".", "£", "GBP", "dmy_text"),
    "iso": Locale("iso", ".", "", None, "iso"),
}


def fmt_money(v: float, loc: Locale, symbol: bool = True) -> str:
    s = f"{v:,.2f}"
    if loc.decimal == ",":
        s = s.replace(",", "X").replace(".", ",").replace("X", ".")
    return (loc.currency_prefix if symbol else "") + s


def fmt_date(d: date, loc: Locale) -> str:
    if loc.date_style == "us":
        return d.strftime("%m/%d/%Y")
    if loc.date_style == "long":
        return d.strftime("%B %d, %Y").replace(" 0", " ")
    if loc.date_style == "dot":
        return d.strftime("%d.%m.%Y")
    if loc.date_style == "dmy_text":
        return d.strftime("%d %b %Y")
    return d.isoformat()


def fmt_qty(q: float) -> str:
    return str(int(q)) if float(q).is_integer() else f"{q:.1f}"


# --- PDF helper -------------------------------------------------------------------------------


class Doc:
    def __init__(self, pagesize=LETTER):
        self.buf = io.BytesIO()
        self.c = canvas.Canvas(self.buf, pagesize=pagesize, invariant=1)
        self.c.setTitle("Synthetic document")
        self.c.setAuthor("Persistora Extract synthetic generator")
        self.w, self.h = pagesize

    def text(self, x, y, s, size=10, bold=False, align="left"):
        font = "Helvetica-Bold" if bold else "Helvetica"
        self.c.setFont(font, size)
        top_y = self.h - y
        if align == "right":
            self.c.drawRightString(x, top_y, s)
        elif align == "center":
            self.c.drawCentredString(x, top_y, s)
        else:
            self.c.drawString(x, top_y, s)

    def line(self, x0, y0, x1, y1, width=0.6):
        self.c.setLineWidth(width)
        self.c.line(x0, self.h - y0, x1, self.h - y1)

    def rect(self, x, y, w, h):
        self.c.rect(x, self.h - y - h, w, h)

    def finish(self) -> bytes:
        self.c.showPage()
        self.c.save()
        return self.buf.getvalue()


@dataclass
class Sample:
    template: str
    layout: str
    pdf: bytes
    truth: dict[str, Any]
    meta: dict[str, Any] = field(default_factory=dict)


def _items(rng: random.Random, n: int, pool=PRODUCTS, int_qty=True) -> list[dict[str, Any]]:
    chosen = rng.sample(pool, n)
    items = []
    for name in chosen:
        qty = rng.choice([1, 1, 2, 3, 4, 5, 10, 12]) if int_qty else rng.choice([1, 2, 1.5, 3, 7.5])
        price = round(
            rng.choice([4.5, 12, 19.99, 35, 49.5, 89, 120, 250, 480, 1250]) * rng.choice([1, 1, 1.5]), 2
        )
        items.append(
            {"description": name, "quantity": qty, "unit_price": price, "amount": round(qty * price, 2)}
        )
    return items


def _addr(rng: random.Random) -> tuple[str, str]:
    return f"{rng.randint(10, 9800)} {rng.choice(STREETS)}", rng.choice(CITIES)


# --- invoice ----------------------------------------------------------------------------------


def gen_invoice(rng: random.Random, layout: str) -> Sample:
    loc = LOCALES[
        {"classic": "us", "ruled": "us_code", "compact": "eu", "minimal": "uk", "holdout": "iso"}[layout]
    ]
    vendor, customer = rng.sample(COMPANIES, 2)
    inv_no = rng.choice(["INV-", "", "A", "2024-"]) + str(rng.randint(1000, 99999))
    issued = date(2024, 1, 1) + timedelta(days=rng.randint(0, 600))
    due = issued + timedelta(days=rng.choice([14, 30, 45]))
    items = _items(rng, rng.randint(2, 5))
    subtotal = round(sum(i["amount"] for i in items), 2)
    rate = rng.choice([0.0, 0.05, 0.08, 0.1, 0.19, 0.2])
    tax = round(subtotal * rate, 2)
    total = round(subtotal + tax, 2)
    po = f"PO-{rng.randint(10000, 99999)}" if rng.random() < 0.5 else None
    terms = rng.choice(["Net 30", "Net 15", "Due on receipt"]) if layout != "minimal" else None
    d = Doc(A4 if loc.name == "eu" else LETTER)
    va, vc = _addr(rng)
    ca, cc = _addr(rng)
    L = 50
    R = d.w - 50
    if layout in ("classic", "ruled", "holdout"):
        d.text(L, 60, vendor, 18, True)
        d.text(L, 78, va, 9)
        d.text(L, 90, vc, 9)
        d.text(R, 60, "INVOICE", 22, True, "right")
        labels = {
            "classic": ("Invoice Number:", "Invoice Date:", "Due Date:", "PO Number:", "Terms:"),
            "ruled": ("Invoice No.", "Date of Issue", "Payment Due", "Purchase Order", "Payment Terms"),
            "holdout": ("Reference:", "Issued:", "Pay By:", "Your Order:", "Terms:"),
        }[layout]
        rows = [(labels[0], inv_no), (labels[1], fmt_date(issued, loc)), (labels[2], fmt_date(due, loc))]
        if po:
            rows.append((labels[3], po))
        if terms:
            rows.append((labels[4], terms))
        y = 120
        for lab, val in rows:
            d.text(R - 170, y, lab, 9, True)
            d.text(R, y, val, 9, False, "right")
            y += 14
        d.text(L, 120, "Bill To:" if layout != "holdout" else "Prepared for:", 9, True)
        d.text(L, 134, customer, 10)
        d.text(L, 147, ca, 9)
        d.text(L, 160, cc, 9)
        ty = max(y, 175) + 30
    elif layout == "compact":
        d.text(L, 60, vendor, 16, True)
        d.text(L, 76, f"{va}, {vc}", 8)
        d.text(L, 110, "Rechnung / Invoice", 14, True)
        d.text(L, 135, f"Invoice # {inv_no}", 10)
        d.text(L + 200, 135, f"Date: {fmt_date(issued, loc)}", 10)
        d.text(L, 150, f"Billed To: {customer}", 10)
        d.text(L + 200, 150, f"Due Date: {fmt_date(due, loc)}", 10)
        if po:
            d.text(L, 165, f"PO No: {po}", 10)
        d.text(L + 200, 165, f"Currency: {loc.currency_code}", 10)
        if terms:
            d.text(L, 180, f"Terms: {terms}", 10)
        ty = 215
    else:  # minimal: label/value pairs separated by whitespace, no colons
        d.text(L, 60, vendor, 16, True)
        d.text(L, 76, va, 9)
        d.text(L, 88, "Tax Invoice", 12, True)
        pairs = [
            ("Invoice Number", inv_no),
            ("Invoice Date", fmt_date(issued, loc)),
            ("Due Date", fmt_date(due, loc)),
            ("Customer", customer),
        ]
        if po:
            pairs.append(("PO Number", po))
        y = 120
        for lab, val in pairs:
            d.text(L, y, lab, 10, True)
            d.text(L + 140, y, val, 10)
            y += 15
        ty = y + 25

    # line items
    col_labels = {
        "classic": ("Description", "Qty", "Unit Price", "Amount"),
        "ruled": ("Item Description", "Quantity", "Rate", "Line Total"),
        "compact": ("Item", "Hours", "Rate", "Total"),
        "minimal": ("Description", "Qty", "Price", "Amount"),
        "holdout": ("Service", "Units", "Unit Cost", "Ext. Price"),
    }[layout]
    xs = [L, R - 185, R - 95, R] if layout == "ruled" else [L, R - 230, R - 140, R]
    d.text(xs[0], ty, col_labels[0], 9, True)
    d.text(xs[1], ty, col_labels[1], 9, True, "right")
    d.text(xs[2], ty, col_labels[2], 9, True, "right")
    d.text(xs[3], ty, col_labels[3], 9, True, "right")
    if layout == "ruled":
        top = ty - 12
        row_h = 18
        n_rows = len(items) + 1
        d.rect(L - 5, top, R - L + 10, row_h * n_rows)
        for i in range(1, n_rows):
            d.line(L - 5, top + i * row_h, R + 5, top + i * row_h)
        for x in (R - 270, R - 180, R - 90):
            d.line(x, top, x, top + row_h * n_rows)
        row_y = ty + row_h
    else:
        d.line(L, ty + 5, R, ty + 5)
        row_y = ty + 20
        row_h = 16
    for it in items:
        d.text(xs[0], row_y, it["description"], 9)
        d.text(xs[1], row_y, fmt_qty(it["quantity"]), 9, False, "right")
        d.text(xs[2], row_y, fmt_money(it["unit_price"], loc, symbol=False), 9, False, "right")
        d.text(xs[3], row_y, fmt_money(it["amount"], loc, symbol=False), 9, False, "right")
        row_y += row_h
    y = row_y + 20
    tot_labels = {
        "classic": ("Subtotal", f"Tax ({int(rate * 100)}%)", "Total Due"),
        "ruled": ("Sub Total", "Sales Tax", "Grand Total"),
        "compact": ("Net Total", "VAT", "Amount Due"),
        "minimal": ("Subtotal", "GST", "Balance Due"),
        "holdout": ("Net", "Levies", "Please Remit"),
    }[layout]
    for lab, val in ((tot_labels[0], subtotal), (tot_labels[1], tax), (tot_labels[2], total)):
        d.text(R - 170, y, lab, 10, lab == tot_labels[2])
        d.text(R, y, fmt_money(val, loc), 10, lab == tot_labels[2], "right")
        y += 16
    d.text(L, y + 30, "Thank you for your business.", 9)
    truth = {
        "invoice_number": inv_no,
        "invoice_date": issued.isoformat(),
        "due_date": due.isoformat(),
        "vendor_name": vendor,
        "customer_name": customer,
        "po_number": po,
        "payment_terms": terms,
        "currency": loc.currency_code,
        "line_items": [
            {k: it[k] for k in ("description", "quantity", "unit_price", "amount")} for it in items
        ],
        "subtotal": subtotal,
        "tax": tax,
        "total_amount": total,
    }
    return Sample("invoice", layout, d.finish(), truth, {"locale": loc.name})


# --- receipt ----------------------------------------------------------------------------------


def gen_receipt(rng: random.Random, layout: str) -> Sample:
    loc = LOCALES["us" if layout == "cafe" else "uk"]
    store = rng.choice(
        ["Riverbend Coffee Roasters", "Maple Grove Bakery", "Corner Deli & Grill", "Granite Peak Outfitters"]
    )
    n = rng.randint(2, 5)
    items = []
    for name in rng.sample(RECEIPT_ITEMS, n):
        qty = rng.choice([1, 1, 1, 2, 3])
        price = rng.choice([2.5, 3.25, 3.75, 4.5, 5.0, 6.95, 8.5, 11.0])
        items.append({"description": name, "quantity": qty, "amount": round(qty * price, 2), "_unit": price})
    subtotal = round(sum(i["amount"] for i in items), 2)
    tax = round(subtotal * 0.0825, 2)
    tip = round(subtotal * 0.15, 2) if layout == "cafe" and rng.random() < 0.5 else None
    total = round(subtotal + tax + (tip or 0), 2)
    when = date(2024, 1, 1) + timedelta(days=rng.randint(0, 600))
    rno = str(rng.randint(100000, 999999))
    width = 226  # 80mm
    height = 420 + 16 * n
    d = Doc((width, height))
    cx = width / 2
    d.text(cx, 30, store, 11, True, "center")
    a, c = _addr(rng)
    d.text(cx, 44, a, 7, False, "center")
    d.text(cx, 54, c, 7, False, "center")
    d.text(12, 80, f"Date: {fmt_date(when, loc)}", 8)
    d.text(width - 12, 80, f"{rng.randint(7, 21):02d}:{rng.randint(0, 59):02d}", 8, False, "right")
    d.text(12, 92, f"Receipt #: {rno}", 8)
    d.text(12, 104, f"Cashier: {rng.choice(PEOPLE).split()[0]}", 8)
    y = 128
    for it in items:
        label = it["description"] if it["quantity"] == 1 else f"{it['quantity']} x {it['description']}"
        d.text(12, y, label, 8)
        d.text(width - 12, y, fmt_money(it["amount"], loc, symbol=False), 8, False, "right")
        y += 14
    y += 8
    d.line(12, y - 8, width - 12, y - 8)
    rows = [("Subtotal", subtotal), ("Sales Tax", tax)]
    if tip is not None:
        rows.append(("Tip", tip))
    rows.append(("TOTAL", total))
    for lab, val in rows:
        d.text(12, y, lab, 9 if lab == "TOTAL" else 8, lab == "TOTAL")
        d.text(width - 12, y, fmt_money(val, loc), 9 if lab == "TOTAL" else 8, lab == "TOTAL", "right")
        y += 14
    method = rng.choice(["VISA", "Mastercard", "Cash", "Debit"])
    d.text(12, y + 10, f"Paid by: {method}", 8)
    d.text(cx, y + 40, "Thank you for visiting!", 8, False, "center")
    truth = {
        "merchant_name": store,
        "receipt_number": rno,
        "transaction_date": when.isoformat(),
        "payment_method": method,
        "currency": loc.currency_code,
        "line_items": [
            {
                "description": i["description"],
                "quantity": i["quantity"] if i["quantity"] > 1 else None,
                "amount": i["amount"],
            }
            for i in items
        ],
        "subtotal": subtotal,
        "tax": tax,
        "tip": tip,
        "total_amount": total,
    }
    return Sample("receipt", layout, d.finish(), truth, {"locale": loc.name})


# --- purchase order ---------------------------------------------------------------------------


def gen_purchase_order(rng: random.Random, layout: str) -> Sample:
    loc = LOCALES["us_code" if layout == "standard" else "iso"]
    buyer, supplier = rng.sample(COMPANIES, 2)
    po = f"PO-{rng.randint(2024000, 2024999)}"
    od = date(2024, 1, 1) + timedelta(days=rng.randint(0, 600))
    dd = od + timedelta(days=rng.choice([7, 14, 21, 30]))
    items = _items(rng, rng.randint(2, 5))
    for it in items:
        it["item_code"] = f"SKU-{rng.randint(1000, 9999)}"
    subtotal = round(sum(i["amount"] for i in items), 2)
    tax = round(subtotal * 0.07, 2)
    shipping = rng.choice([0.0, 25.0, 49.0])
    total = round(subtotal + tax + shipping, 2)
    d = Doc()
    L, R = 50, d.w - 50
    d.text(L, 60, buyer, 16, True)
    ba, bc = _addr(rng)
    d.text(L, 76, f"{ba}, {bc}", 8)
    d.text(R, 60, "PURCHASE ORDER", 18, True, "right")
    labels = (
        ("PO Number:", "Order Date:", "Delivery Date:")
        if layout == "standard"
        else ("P.O. Number", "PO Date", "Required By")
    )
    y = 100
    for lab, val in ((labels[0], po), (labels[1], fmt_date(od, loc)), (labels[2], fmt_date(dd, loc))):
        d.text(R - 180, y, lab, 9, True)
        d.text(R, y, val, 9, False, "right")
        y += 14
    d.text(L, 150, "Vendor:", 9, True)
    d.text(L, 164, supplier, 10)
    sa, sc = _addr(rng)
    d.text(L + 260, 150, "Ship To:", 9, True)
    d.text(L + 260, 164, sa, 9)
    d.text(L + 260, 176, sc, 9)
    d.text(L, 200, "Payment Terms: Net 30", 9)
    ty = 235
    xs = [L, L + 80, R - 200, R - 110, R]
    heads = ("Item Code", "Description", "Qty", "Unit Price", "Amount")
    for i, h in enumerate(heads):
        d.text(xs[i], ty, h, 9, True, "left" if i < 2 else "right")
    d.line(L, ty + 5, R, ty + 5)
    y = ty + 20
    for it in items:
        d.text(xs[0], y, it["item_code"], 9)
        d.text(xs[1], y, it["description"], 9)
        d.text(xs[2], y, fmt_qty(it["quantity"]), 9, False, "right")
        d.text(xs[3], y, fmt_money(it["unit_price"], loc, False), 9, False, "right")
        d.text(xs[4], y, fmt_money(it["amount"], loc, False), 9, False, "right")
        y += 16
    y += 20
    for lab, val in (("Subtotal", subtotal), ("Tax", tax), ("Shipping", shipping), ("Total", total)):
        d.text(R - 170, y, lab, 10, lab == "Total")
        d.text(R, y, fmt_money(val, loc), 10, lab == "Total", "right")
        y += 16
    d.text(L, y + 30, "Authorized by: " + rng.choice(PEOPLE), 9)
    truth = {
        "po_number": po,
        "order_date": od.isoformat(),
        "delivery_date": dd.isoformat(),
        "buyer_name": buyer,
        "supplier_name": supplier,
        "ship_to": f"{sa}, {sc}",
        "payment_terms": "Net 30",
        "currency": loc.currency_code,
        "line_items": [
            {k: it[k] for k in ("item_code", "description", "quantity", "unit_price", "amount")}
            for it in items
        ],
        "subtotal": subtotal,
        "tax": tax,
        "shipping": shipping,
        "total_amount": total,
    }
    return Sample("purchase_order", layout, d.finish(), truth, {"locale": loc.name})


# --- P1 templates -----------------------------------------------------------------------------


def gen_bank_statement(rng: random.Random, layout: str) -> Sample:
    loc = LOCALES["us"]
    bank = rng.choice(["First Harbor Bank", "Summit Federal Credit Union", "Evergreen Savings Bank"])
    holder = rng.choice(PEOPLE)
    acct = str(rng.randint(10**9, 10**10 - 1))
    start = date(2024, rng.randint(1, 11), 1)
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    opening = round(rng.uniform(500, 8000), 2)
    bal = opening
    txs = []
    credits = debits = 0.0
    day = start
    for _ in range(rng.randint(4, 8)):
        day = day + timedelta(days=rng.randint(1, 4))
        if day > end:
            break
        if rng.random() < 0.35:
            amt = round(rng.uniform(200, 3000), 2)
            bal = round(bal + amt, 2)
            credits += amt
            txs.append(
                {
                    "date": day.isoformat(),
                    "description": rng.choice(["Payroll deposit", "Transfer from savings", "Refund"]),
                    "debit": None,
                    "credit": amt,
                    "balance": bal,
                }
            )
        else:
            amt = round(rng.uniform(5, 400), 2)
            bal = round(bal - amt, 2)
            debits += amt
            txs.append(
                {
                    "date": day.isoformat(),
                    "description": rng.choice(
                        [
                            "Grocery store",
                            "Electric utility",
                            "Card purchase",
                            "ATM withdrawal",
                            "Online subscription",
                        ]
                    ),
                    "debit": amt,
                    "credit": None,
                    "balance": bal,
                }
            )
    d = Doc()
    L, R = 50, d.w - 50
    d.text(L, 60, bank, 16, True)
    d.text(R, 60, "Account Statement", 13, True, "right")
    d.text(L, 100, f"Account Holder: {holder}", 10)
    d.text(L, 115, f"Account Number: {acct}", 10)
    d.text(L, 130, f"Statement Period: {fmt_date(start, loc)} to {fmt_date(end, loc)}", 10)
    y = 165
    for lab, val in (
        ("Opening Balance", opening),
        ("Total Credits", round(credits, 2)),
        ("Total Debits", round(debits, 2)),
        ("Closing Balance", bal),
    ):
        d.text(L, y, lab, 10, True)
        d.text(L + 250, y, fmt_money(val, loc), 10, False, "right")
        y += 15
    ty = y + 25
    xs = [L, L + 80, R - 170, R - 90, R]
    for i, h in enumerate(("Date", "Description", "Debit", "Credit", "Balance")):
        d.text(xs[i], ty, h, 9, True, "left" if i < 2 else "right")
    d.line(L, ty + 5, R, ty + 5)
    y = ty + 20
    for t in txs:
        d.text(xs[0], y, fmt_date(date.fromisoformat(t["date"]), loc), 9)
        d.text(xs[1], y, t["description"], 9)
        if t["debit"] is not None:
            d.text(xs[2], y, fmt_money(t["debit"], loc, False), 9, False, "right")
        if t["credit"] is not None:
            d.text(xs[3], y, fmt_money(t["credit"], loc, False), 9, False, "right")
        d.text(xs[4], y, fmt_money(t["balance"], loc, False), 9, False, "right")
        y += 15
    truth = {
        "bank_name": bank,
        "account_holder": holder,
        "account_number": acct,
        "statement_date": None,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "currency": None,
        "opening_balance": opening,
        "total_credits": round(credits, 2),
        "total_debits": round(debits, 2),
        "closing_balance": bal,
        "transactions": txs,
    }
    return Sample("bank_statement", layout, d.finish(), truth, {"locale": loc.name})


def gen_resume(rng: random.Random, layout: str) -> Sample:
    name = rng.choice(PEOPLE)
    email = name.lower().replace(" ", ".") + "@example.com"
    phone = f"+1 555 {rng.randint(100, 999)} {rng.randint(1000, 9999)}"
    skills = rng.sample(SKILLS, 5)
    summary = "Software engineer with experience building data platforms and APIs for finance teams."
    d = Doc()
    L = 60
    d.text(L, 70, name, 20, True)
    d.text(L, 90, f"{email}  |  {phone}", 9)
    d.text(L, 104, "Location: " + rng.choice(CITIES), 9)
    d.text(L, 140, "SUMMARY", 11, True)
    d.text(L, 156, summary, 9)
    d.text(L, 190, "SKILLS", 11, True)
    d.text(L, 206, ", ".join(skills), 9)
    d.text(L, 240, "EXPERIENCE", 11, True)
    d.text(L, 256, f"Senior Engineer, {rng.choice(COMPANIES)} (2021 - Present)", 9)
    d.text(L, 270, f"Engineer, {rng.choice(COMPANIES)} (2017 - 2021)", 9)
    d.text(L, 304, "EDUCATION", 11, True)
    d.text(L, 320, "B.Sc. Computer Science, State University", 9)
    truth = {"full_name": name, "email": email, "phone": phone, "summary": summary, "skills": skills}
    return Sample("resume", layout, d.finish(), truth, {})


def gen_contract(rng: random.Random, layout: str) -> Sample:
    a, b = rng.sample(COMPANIES, 2)
    eff = date(2024, 1, 1) + timedelta(days=rng.randint(0, 300))
    exp = eff + timedelta(days=365)
    value = rng.choice([12000, 48000, 150000])
    loc = LOCALES["us_code"]
    law = rng.choice(["State of Delaware", "State of New York", "England and Wales"])
    d = Doc()
    L = 60
    d.text(d.w / 2, 70, "MASTER SERVICES AGREEMENT", 15, True, "center")
    d.text(L, 110, f"Effective Date: {fmt_date(eff, loc)}", 10)
    d.text(L, 125, f"Expiration Date: {fmt_date(exp, loc)}", 10)
    d.text(L, 150, f"Client: {a}", 10)
    d.text(L, 165, f"Service Provider: {b}", 10)
    d.text(L, 190, f"Contract Value: {fmt_money(value, loc)}", 10)
    d.text(L, 205, "Payment Terms: Net 30", 10)
    d.text(L, 220, "Termination Notice: 30 days", 10)
    d.text(L, 255, "GOVERNING LAW", 11, True)
    d.text(L, 271, f"This Agreement is governed by the laws of the {law}.", 9)
    d.text(L, 305, "SIGNATURES", 11, True)
    d.text(L, 321, f"For {a}: ____________________", 9)
    truth = {
        "title": "MASTER SERVICES AGREEMENT",
        "party_a": a,
        "party_b": b,
        "effective_date": eff.isoformat(),
        "expiration_date": exp.isoformat(),
        "contract_value": float(value),
        "currency": "USD",
        "payment_terms": "Net 30",
        "governing_law": f"This Agreement is governed by the laws of the {law}.",
        "termination_notice_days": 30,
    }
    return Sample("contract", layout, d.finish(), truth, {})


def gen_utility_bill(rng: random.Random, layout: str) -> Sample:
    loc = LOCALES["us"]
    provider = rng.choice(["Cascade Power & Light", "Metro Water Utility", "Sunrise Energy Co."])
    cust = rng.choice(PEOPLE)
    acct = f"{rng.randint(100, 999)}-{rng.randint(100000, 999999)}"
    bill = date(2024, 1, 1) + timedelta(days=rng.randint(0, 600))
    due = bill + timedelta(days=21)
    start = bill - timedelta(days=31)
    usage = rng.randint(180, 1400)
    prev = round(rng.uniform(40, 200), 2)
    paid = prev
    current = round(usage * 0.14 + 12.5, 2)
    total = round(prev - paid + current, 2)
    sa, sc = _addr(rng)
    d = Doc()
    L, R = 50, d.w - 50
    d.text(L, 60, provider, 16, True)
    d.text(R, 60, "Electricity Bill", 12, True, "right")
    rows = [
        ("Account Number:", acct),
        ("Customer Name:", cust),
        ("Service Address:", f"{sa}, {sc}"),
        ("Bill Date:", fmt_date(bill, loc)),
        ("Due Date:", fmt_date(due, loc)),
        ("Billing Period:", f"{fmt_date(start, loc)} - {fmt_date(bill, loc)}"),
        ("Total Usage:", f"{usage} kWh"),
    ]
    y = 100
    for lab, val in rows:
        d.text(L, y, lab, 10, True)
        d.text(L + 130, y, val, 10)
        y += 15
    y += 20
    for lab, val in (
        ("Previous Balance", prev),
        ("Payments Received", paid),
        ("Current Charges", current),
        ("Total Amount Due", total),
    ):
        d.text(L, y, lab, 10, lab.startswith("Total"))
        d.text(L + 330, y, fmt_money(val, loc), 10, lab.startswith("Total"), "right")
        y += 15
    truth = {
        "provider_name": provider,
        "account_number": acct,
        "customer_name": cust,
        "service_address": f"{sa}, {sc}",
        "bill_date": bill.isoformat(),
        "due_date": due.isoformat(),
        "billing_period_start": start.isoformat(),
        "usage_quantity": float(usage),
        "previous_balance": prev,
        "payments_received": paid,
        "current_charges": current,
        "total_amount_due": total,
        "currency": None,
    }
    return Sample("utility_bill", layout, d.finish(), truth, {})


def gen_shipping_document(rng: random.Random, layout: str) -> Sample:
    shipper, consignee = rng.sample(COMPANIES, 2)
    bol = f"BOL{rng.randint(100000, 999999)}"
    ship = date(2024, 1, 1) + timedelta(days=rng.randint(0, 600))
    carrier = rng.choice(["Blue Line Freight", "Northstar Carriers", "Pacific Haulage"])
    tracking = f"1Z{rng.randint(10**9, 10**10 - 1)}"
    items = []
    for name in rng.sample(
        ["Office chairs", "Steel brackets", "Printer paper", "LED panels", "Cable reels"], rng.randint(2, 4)
    ):
        items.append(
            {"description": name, "quantity": float(rng.randint(1, 12)), "weight": float(rng.randint(5, 300))}
        )
    pkgs = int(sum(i["quantity"] for i in items))
    weight = float(sum(i["weight"] for i in items))
    d = Doc()
    L, R = 50, d.w - 50
    d.text(L, 60, "BILL OF LADING", 18, True)
    d.text(L, 95, f"B/L Number: {bol}", 10)
    d.text(L + 260, 95, f"Ship Date: {fmt_date(ship, LOCALES['iso'])}", 10)
    d.text(L, 120, f"Shipper: {shipper}", 10)
    d.text(L, 135, f"Consignee: {consignee}", 10)
    d.text(L, 150, f"Carrier: {carrier}", 10)
    d.text(L, 165, f"Tracking Number: {tracking}", 10)
    ty = 200
    xs = [L, R - 150, R]
    for i, h in enumerate(("Description of Goods", "Quantity", "Weight (kg)")):
        d.text(xs[i], ty, h, 9, True, "left" if i == 0 else "right")
    d.line(L, ty + 5, R, ty + 5)
    y = ty + 20
    for it in items:
        d.text(xs[0], y, it["description"], 9)
        d.text(xs[1], y, fmt_qty(it["quantity"]), 9, False, "right")
        d.text(xs[2], y, fmt_qty(it["weight"]), 9, False, "right")
        y += 15
    y += 15
    d.text(L, y, f"Total Packages: {pkgs}", 10, True)
    d.text(L, y + 15, f"Total Weight: {fmt_qty(weight)} kg", 10, True)
    truth = {
        "document_number": bol,
        "ship_date": ship.isoformat(),
        "shipper_name": shipper,
        "consignee_name": consignee,
        "carrier": carrier,
        "tracking_number": tracking,
        "number_of_packages": pkgs,
        "total_weight": weight,
        "items": items,
    }
    return Sample("shipping_document", layout, d.finish(), truth, {})


def gen_insurance_document(rng: random.Random, layout: str) -> Sample:
    loc = LOCALES["us"]
    insurer = rng.choice(
        ["Keystone Mutual Insurance", "Bright Harbor Assurance", "Oakfield General Insurance"]
    )
    holder = rng.choice(COMPANIES)
    pno = f"POL-{rng.randint(10**6, 10**7 - 1)}"
    eff = date(2024, 1, 1) + timedelta(days=rng.randint(0, 400))
    exp = eff + timedelta(days=365)
    premium = float(rng.choice([1200, 2450, 5300]))
    ded = float(rng.choice([500, 1000, 2500]))
    limit = float(rng.choice([1000000, 2000000]))
    ptype = rng.choice(["General Liability", "Commercial Property", "Professional Liability"])
    d = Doc()
    L = 50
    d.text(L, 60, insurer, 16, True)
    d.text(L, 85, "POLICY DECLARATIONS", 13, True)
    rows = [
        ("Policy Number:", pno),
        ("Named Insured:", holder),
        ("Policy Type:", ptype),
        ("Effective Date:", fmt_date(eff, loc)),
        ("Expiration Date:", fmt_date(exp, loc)),
        ("Annual Premium:", fmt_money(premium, loc)),
        ("Deductible:", fmt_money(ded, loc)),
        ("Coverage Limit:", fmt_money(limit, loc)),
    ]
    y = 120
    for lab, val in rows:
        d.text(L, y, lab, 10, True)
        d.text(L + 140, y, val, 10)
        y += 16
    truth = {
        "insurer_name": insurer,
        "policy_number": pno,
        "policyholder_name": holder,
        "policy_type": ptype,
        "effective_date": eff.isoformat(),
        "expiration_date": exp.isoformat(),
        "premium_amount": premium,
        "deductible": ded,
        "coverage_limit": limit,
        "currency": None,
    }
    return Sample("insurance_document", layout, d.finish(), truth, {})


GENERATORS = {
    "invoice": (gen_invoice, ["classic", "ruled", "compact", "minimal", "holdout"]),
    "receipt": (gen_receipt, ["cafe", "retail"]),
    "purchase_order": (gen_purchase_order, ["standard", "alt_labels"]),
    "bank_statement": (gen_bank_statement, ["standard"]),
    "resume": (gen_resume, ["standard"]),
    "contract": (gen_contract, ["standard"]),
    "utility_bill": (gen_utility_bill, ["standard"]),
    "shipping_document": (gen_shipping_document, ["standard"]),
    "insurance_document": (gen_insurance_document, ["standard"]),
}


def generate(template: str, index: int, seed: int = 7) -> Sample:
    fn, layouts = GENERATORS[template]
    rng = random.Random(f"{seed}:{template}:{index}")
    layout = layouts[index % len(layouts)]
    return fn(rng, layout)


# --- scanned variants -------------------------------------------------------------------------


def rasterize(pdf: bytes, *, dpi: int = 150, seed: int = 0, degrade: bool = True, fmt: str = "PNG") -> bytes:
    """Render page 1 and simulate a scan: slight rotation, blur and noise."""
    import pypdfium2 as pdfium
    from PIL import Image, ImageFilter

    doc = pdfium.PdfDocument(pdf)
    img = doc[0].render(scale=dpi / 72).to_pil().convert("L")
    doc.close()
    if degrade:
        rng = random.Random(seed)
        img = img.rotate(
            rng.uniform(-0.8, 0.8), expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC
        )
        img = img.filter(ImageFilter.GaussianBlur(radius=0.6))
        noise = Image.effect_noise(img.size, 18).convert("L")
        img = Image.blend(img, noise, 0.06)
    buf = io.BytesIO()
    if fmt.upper() == "PDF":
        img.convert("RGB").save(buf, format="PDF", resolution=dpi)
    elif fmt.upper() in ("JPG", "JPEG"):
        img.convert("RGB").save(buf, format="JPEG", quality=82)
    else:
        img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="benchmarks/data")
    ap.add_argument("--per-template", type=int, default=10)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--scanned", type=int, default=0, help="also write N scanned PNGs per template")
    args = ap.parse_args()
    out = Path(args.out)
    for template in GENERATORS:
        tdir = out / template
        tdir.mkdir(parents=True, exist_ok=True)
        for i in range(args.per_template):
            s = generate(template, i, args.seed)
            (tdir / f"{template}-{i:03d}.pdf").write_bytes(s.pdf)
            meta = {"template": template, "layout": s.layout, "seed": args.seed, "index": i, **s.meta}
            (tdir / f"{template}-{i:03d}.json").write_text(
                json.dumps({"meta": meta, "truth": s.truth}, indent=2)
            )
            if i < args.scanned:
                (tdir / f"{template}-{i:03d}.scan.png").write_bytes(rasterize(s.pdf, seed=i))
    print(f"wrote dataset to {out}")


if __name__ == "__main__":
    main()
