"""Draw a document as a PDF. Six invoice layouts differ in labels, date style and column order."""
import io
import random
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pymupdf
from PIL import Image, ImageChops
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


@dataclass(frozen=True)
class Layout:
    title: str
    number: str
    issued: str
    due: str
    total: str
    date_format: str
    columns: tuple = ("item", "qty", "unit_price", "amount")
    vendor_on_right: bool = False
    font: str = "Helvetica"


LAYOUTS = {
    "T1": Layout("TAX INVOICE", "Invoice No", "Invoice Date", "Due Date", "Total", "%Y-%m-%d"),
    "T2": Layout("INVOICE", "Bill #", "Billed On", "Pay By", "Total Due", "%d/%m/%Y",
                 vendor_on_right=True),
    "T3": Layout("Tax Invoice", "Reference", "Date", "Payment Due", "Balance Due", "%d %b %Y",
                 font="Times-Roman"),
    "T4": Layout("GST INVOICE", "Document No", "Issued", "Due", "Grand Total", "%d.%m.%Y",
                 columns=("item", "unit_price", "qty", "amount")),
    "T5": Layout("TAX INVOICE - ORIGINAL", "Inv. Number", "Dated", "Settle Before", "Amount Payable", "%b %d, %Y",
                 vendor_on_right=True, font="Courier"),
    "T6": Layout("SALES INVOICE", "Ref No.", "Raised", "Clear By", "Net Payable", "%d-%m-%Y",
                 columns=("qty", "item", "unit_price", "amount")),
}
INVOICE_TEMPLATES = tuple(LAYOUTS)
LAYOUTS |= {
    "PO1": Layout("PURCHASE ORDER", "PO Number", "Order Date", "Deliver By", "Order Value", "%Y-%m-%d"),
    "PO2": Layout("PURCHASE ORDER", "Order Ref", "Raised", "Needed By", "Order Total", "%d %b %Y",
                  vendor_on_right=True),
    "CN1": Layout("CREDIT NOTE", "Credit Note No", "Date", "Valid Until", "Total Credit", "%d/%m/%Y"),
    "CN2": Layout("CREDIT NOTE", "Note Ref", "Issued", "Apply By", "Amount Credited", "%d-%m-%Y",
                  columns=("qty", "item", "unit_price", "amount"), font="Times-Roman"),
    "RC1": Layout("PAYMENT RECEIPT", "Receipt No", "Received On", "Period End", "Amount Received",
                  "%Y-%m-%d"),
    "RC2": Layout("RECEIPT", "Voucher", "Paid On", "Period End", "Paid in Full", "%b %d, %Y",
                  font="Courier"),
}
_HEADINGS = {"item": "Item", "qty": "Qty", "unit_price": "Rate", "amount": "Amount"}


def amount_text(currency: str, value: str) -> str:
    return f"{currency} {float(value):,.2f}"


def render(doc: dict, path: Path) -> int:
    """Write the PDF and return its page count. Header is on page 1, totals on the last page."""
    layout = LAYOUTS[doc["template"]]
    pdf = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    y, pages = 800, 1

    def text(x, value, bold=False):
        bold_font = "Times-Bold" if layout.font == "Times-Roman" else f"{layout.font}-Bold"
        pdf.setFont(bold_font if bold else layout.font, 10)
        pdf.drawString(x, y, str(value))

    def row(value, x=50, bold=False, gap=16):
        nonlocal y
        text(x, value, bold)
        y -= gap

    def day(iso):
        return date.fromisoformat(iso).strftime(layout.date_format)

    row(layout.title, bold=True, gap=26)
    fields = (("GSTIN", "vendor_gstin"), ("Phone", "vendor_phone"), ("Email", "vendor_email"),
              ("Contact", "contact_person"), ("PAN", "contact_pan"))
    block = [f"{label}: {doc[key]}" for label, key in fields if doc[key]]
    side = 50
    if layout.vendor_on_right:  # start far enough left that the widest line still fits
        widest = max(pdf.stringWidth(s, layout.font, 10) for s in [doc["vendor"], *block])
        side = min(330, A4[0] - 40 - widest)
    row(doc["vendor"], x=side, bold=True)
    for entry in block:
        row(entry, x=side)
    y -= 10
    row(f"{layout.number}: {doc['number']}")
    row(f"{layout.issued}: {day(doc['issue_date'])}")
    row(f"{layout.due}: {day(doc['due_date'])}")
    if doc["doc_type"] == "invoice" and doc["po_number"]:
        row(f"PO Ref: {doc['po_number']}")
    row(f"Bill To: {doc['buyer']}")
    row(f"Buyer state code: {doc['buyer_state']}", gap=26)

    xs = [50, 110, 370, 460] if layout.columns[0] == "qty" else [50, 300, 370, 460]

    def table_row(values, bold=False):
        nonlocal y
        for x, value in zip(xs, values):
            text(x, value, bold)
        y -= 16

    def new_page():
        nonlocal y, pages
        pdf.showPage()
        pages += 1
        y = 800

    table_row([_HEADINGS[c] for c in layout.columns], bold=True)
    doc["item_pages"] = []
    for item in doc["items"]:
        if y < 80:
            new_page()
            table_row([_HEADINGS[c] for c in layout.columns], bold=True)
        doc["item_pages"].append(pages)
        table_row([item[c] if c in ("item", "qty") else f"{float(item[c]):,.2f}" for c in layout.columns])

    if y < 200:  # keep totals and payment details together
        new_page()
    y -= 12
    taxes = [("CGST 9%", "cgst"), ("SGST 9%", "sgst")] if float(doc["igst"]) == 0 else [("IGST 18%", "igst")]
    for label, key in [("Subtotal", "subtotal"), *taxes, (layout.total, "total")]:
        text(300, label, key == "total")
        row(amount_text(doc["currency"], doc[key]), x=420, bold=key == "total")
    y -= 12
    row(f"Bank A/c: {doc['bank_account']}   IFSC: {doc['ifsc']}")
    if doc["upi"]:
        row(f"UPI: {doc['upi']}")
    if doc["aadhaar"]:
        row(f"Payer Aadhaar: {doc['aadhaar']}")
    pdf.save()
    return pages


def scan(path: Path, seed: int) -> None:
    """Replace the PDF with slightly rotated, noisy page images, like a cheap office scanner."""
    rng = random.Random(seed)
    images = []
    with pymupdf.open(path) as source:
        for page in source:
            pix = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
            image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
            image = image.rotate(rng.uniform(-2, 2), resample=Image.Resampling.BICUBIC, fillcolor=255)
            noise = Image.frombytes("L", image.size, rng.randbytes(pix.width * pix.height))
            image = ImageChops.subtract(image, noise.point(lambda v: v // 10))
            buffer = io.BytesIO()
            image.save(buffer, "JPEG", quality=70)
            images.append((page.rect, buffer.getvalue()))
    out = canvas.Canvas(str(path), invariant=1)  # same input, same bytes, so file hashes are stable
    for rect, data in images:
        out.setPageSize((rect.width, rect.height))
        out.drawImage(ImageReader(io.BytesIO(data)), 0, 0, rect.width, rect.height)
        out.showPage()
    out.save()
