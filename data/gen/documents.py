"""Clean documents. Everything random comes from the Random instance passed in."""
import random
from datetime import date, timedelta
from decimal import Decimal

from finlens.validate.money import money

from .world import BUYER, BUYER_STATE, VENDORS, Vendor

TRAIN_INVOICE_TEMPLATES = ("T1", "T2", "T3", "T4")
HELD_OUT_INVOICE_TEMPLATES = ("T5", "T6")
_GST = Decimal("0.09")
_PREFIX = {"invoice": "", "purchase_order": "PO-", "credit_note": "CN-", "receipt": "RC-"}
_ID = {"invoice": "INV", "purchase_order": "PO", "credit_note": "CN", "receipt": "RC"}


def set_amounts(doc: dict) -> None:
    """Recompute subtotal, tax and total from the line items."""
    subtotal = money(sum(Decimal(i["amount"]) for i in doc["items"]))
    zero = money(0)
    if doc["vendor_state"] == doc["buyer_state"]:
        cgst = sgst = money(subtotal * _GST)
        igst = zero
    else:
        cgst = sgst = zero
        igst = money(subtotal * _GST * 2)
    doc.update(subtotal=str(subtotal), cgst=str(cgst), sgst=str(sgst), igst=str(igst),
               total=str(subtotal + cgst + sgst + igst))


def line(item: str, qty: int, price: int) -> dict:
    return {"item": item, "qty": qty, "unit_price": str(money(price)), "amount": str(money(qty * price))}


def _pii(doc: dict) -> list[dict]:
    fields = [("PERSON", "contact_person"), ("PHONE", "vendor_phone"), ("EMAIL", "vendor_email"),
              ("PAN", "contact_pan"), ("UPI", "upi"), ("BANK_ACCOUNT", "bank_account"),
              ("AADHAAR", "aadhaar")]
    return [{"type": kind, "value": doc[key]} for kind, key in fields if doc[key]]


def held_out_split(vendor: str, issued: str) -> str:
    """One split per vendor and month, so a question about a month never mixes dev and test."""
    number = next(n for n, v in enumerate(VENDORS) if v.name == vendor)
    return ("dev", "test")[(number + int(issued[5:7])) % 2]


def set_dates(doc: dict, issued: date, rng: random.Random) -> None:
    doc.update(issue_date=issued.isoformat(),
               due_date=(issued + timedelta(days=rng.choice((7, 15, 30)))).isoformat(),
               received_at=(issued + timedelta(days=rng.randint(0, 5))).isoformat())


def use_contact(doc: dict, vendor: Vendor) -> None:
    """Set the personal details. Call again after the split changes."""
    if doc["split"] == "train":
        person = {"contact_person": vendor.contact_person, "vendor_phone": vendor.phone,
                  "vendor_email": vendor.email, "contact_pan": vendor.pan, "upi": vendor.upi}
    else:
        person = vendor.other_contact
    for key, value in person.items():
        if key not in ("contact_pan", "upi") or doc[key]:
            doc[key] = value
    doc["pii"] = _pii(doc)


def make_doc(rng: random.Random, docs: list[dict], doc_type: str, vendor: Vendor, template: str,
             split: str, long: bool = False) -> dict:
    """One clean document whose (vendor, total) is new for its type, so it cannot look like a copy."""
    same_type = [d for d in docs if d["doc_type"] == doc_type]
    seen = {d["total"] for d in same_type if d["vendor"] == vendor.name}
    seq = sum(d["vendor"] == vendor.name for d in same_type) + 1
    while True:
        if long:  # many small lines, so the total stays in the usual range
            picks = [rng.choice(vendor.catalog) for _ in range(40)]
            items = [line(f"{name} #{n}", 1, price) for n, (name, price) in enumerate(picks, 1)]
        else:
            picks = rng.sample(vendor.catalog, rng.randint(1, 3))
            items = [line(name, rng.randint(5, 15), price) for name, price in picks]
        issued = date(2026, 1, 5) + timedelta(days=rng.randrange(172))
        number = len(same_type) + 1
        doc = {
            "id": f"{_ID[doc_type]}{number:04d}", "file": f"{_ID[doc_type]}{number:04d}.pdf",
            "doc_type": doc_type, "number": f"{_PREFIX[doc_type]}{vendor.prefix}-2026-{seq:03d}",
            "template": template, "split": split,
            "vendor": vendor.name, "vendor_gstin": vendor.gstin, "vendor_state": vendor.state,
            "vendor_phone": None, "vendor_email": None, "contact_person": None,
            # True only marks that the field is printed; use_contact fills it in.
            "contact_pan": True if rng.random() < 0.5 else None,
            "upi": True if rng.random() < 0.5 else None,
            "bank_account": vendor.bank_account, "ifsc": vendor.ifsc,
            # Real Aadhaar numbers never start with 0, so these cannot belong to anyone.
            "aadhaar": f"0{rng.randrange(100, 1000)} {rng.randrange(10000):04d} {rng.randrange(10000):04d}"
            if doc_type == "receipt" else None,
            "buyer": BUYER, "buyer_state": BUYER_STATE,
            "currency": "INR", "items": items, "po_number": None, "planted_errors": [],
        }
        set_amounts(doc)
        if doc["total"] not in seen:
            set_dates(doc, issued, rng)
            if split != "train" and doc_type == "invoice":
                doc["split"] = held_out_split(vendor.name, doc["issue_date"])
            use_contact(doc, vendor)
            return doc


def add_purchase_order(rng: random.Random, docs: list[dict], invoice: dict, template: str) -> None:
    """Append the order this invoice bills for, and put its number on the invoice."""
    vendor = next(v for v in VENDORS if v.name == invoice["vendor"])
    po = make_doc(rng, docs, "purchase_order", vendor, template, invoice["split"])
    po["items"] = [dict(i) for i in invoice["items"]]
    set_amounts(po)
    issued = date.fromisoformat(invoice["issue_date"]) - timedelta(days=rng.randint(3, 20))
    po.update(issue_date=issued.isoformat(), due_date=invoice["issue_date"], received_at=issued.isoformat())
    invoice["po_number"] = po["number"]
    docs.append(po)


def build_clean(seed: int) -> list[dict]:
    rng = random.Random(seed)
    docs: list[dict] = []
    # Vendor and template are chosen independently, so every vendor uses every template.
    for n in range(200):
        docs.append(make_doc(rng, docs, "invoice", VENDORS[n % 12], TRAIN_INVOICE_TEMPLATES[n // 12 % 4],
                             "train"))
    for n in range(100):
        docs.append(make_doc(rng, docs, "invoice", VENDORS[n % 12], HELD_OUT_INVOICE_TEMPLATES[n // 12 % 2],
                             "held_out", long=n % 10 < 3))

    # Purchase orders come from real invoices, so PO matching has something to match.
    ordered = docs[0:40] + [d for d in docs[200:300] if len(d["items"]) < 40][:20]
    for n, invoice in enumerate(ordered):
        add_purchase_order(rng, docs, invoice, "PO1" if n < 40 else "PO2")

    for doc_type, prefix in (("credit_note", "CN"), ("receipt", "RC")):
        for n in range(60):
            held_out = n >= 40
            split = ("dev" if n < 50 else "test") if held_out else "train"
            docs.append(make_doc(rng, docs, doc_type, VENDORS[n % 12], f"{prefix}{2 if held_out else 1}", split))
    return docs
