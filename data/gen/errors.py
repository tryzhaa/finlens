"""Planted errors, and the reference rule checker that must find exactly those."""
import copy
import random
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from statistics import median

from finlens.validate.money import money

from .documents import (
    add_purchase_order,
    held_out_split,
    line,
    make_doc,
    set_amounts,
    set_dates,
    use_contact,
)
from .world import VENDORS

ERROR_TYPES = ("tampered_total", "missing_tax_id", "due_before_issue", "wrong_currency",
               "unusual_amount", "duplicate", "near_duplicate", "bank_mismatch", "wrong_tax_type")
PER_TYPE = 15
_BANK = {v.name: v.bank_account for v in VENDORS}


def _tampered_total(doc, rng):
    delta = rng.choice((-1, 1)) * Decimal(rng.randrange(10000, 900000)) / 100
    if Decimal(doc["total"]) + delta <= 0:
        delta = -delta
    doc["total"] = str(money(Decimal(doc["total"]) + delta))


def _missing_tax_id(doc, rng):
    doc["vendor_gstin"] = None


def _due_before_issue(doc, rng):
    doc["due_date"] = (date.fromisoformat(doc["issue_date"]) - timedelta(days=rng.randint(1, 20))).isoformat()


def _wrong_currency(doc, rng):
    doc["currency"] = "USD"


def _unusual_amount(doc, rng):
    # Late enough that the vendor already has the five invoices a median needs.
    set_dates(doc, date(2026, 3, 1) + timedelta(days=rng.randrange(116)), rng)
    doc["split"] = held_out_split(doc["vendor"], doc["issue_date"])
    use_contact(doc, next(v for v in VENDORS if v.name == doc["vendor"]))
    vendor = next(v for v in VENDORS if v.name == doc["vendor"])
    item, price = rng.choice(vendor.catalog)
    doc["items"] = [line(item, 1000 + rng.randrange(500), price)]
    set_amounts(doc)


def _bank_mismatch(doc, rng):
    doc["bank_account"] = f"000111{rng.randrange(10**6):06d}"
    for entry in doc["pii"]:
        if entry["type"] == "BANK_ACCOUNT":
            entry["value"] = doc["bank_account"]


def _wrong_tax_type(doc, rng):
    """Charge the other kind of GST. The arithmetic still adds up."""
    tax = sum(Decimal(doc[k]) for k in ("cgst", "sgst", "igst"))
    if doc["vendor_state"] == doc["buyer_state"]:
        doc.update(cgst="0.00", sgst="0.00", igst=str(money(tax)))
    else:
        half = str(money(tax / 2))
        doc.update(cgst=half, sgst=half, igst="0.00")
        doc["total"] = str(money(Decimal(doc["subtotal"]) + 2 * Decimal(half)))


_MUTATE = {
    "tampered_total": _tampered_total, "missing_tax_id": _missing_tax_id,
    "due_before_issue": _due_before_issue, "wrong_currency": _wrong_currency,
    "unusual_amount": _unusual_amount, "bank_mismatch": _bank_mismatch,
    "wrong_tax_type": _wrong_tax_type,
}


def plant(docs: list[dict], seed: int) -> list[dict]:
    """Add 15 bad invoices of each error type, then number everything in the order received."""
    rng = random.Random(seed + 1)
    out = copy.deepcopy(docs)
    originals = [d for d in out if d["doc_type"] == "invoice" and d["split"] != "train"]
    rng.shuffle(originals)

    copies, count = [], 0
    for error in ERROR_TYPES:
        for n in range(PER_TYPE):
            if error in ("duplicate", "near_duplicate"):
                original = originals.pop()
                doc = copy.deepcopy(original)
                later = date.fromisoformat(original["received_at"]) + timedelta(days=rng.randint(1, 20))
                doc.update(received_at=later.isoformat(), planted_errors=[error], _copy_of=original["id"],
                           _suffix=("A", "-R", "/1", "B")[n % 4] if error == "near_duplicate" else "")
                copies.append(doc)
                continue
            vendor = VENDORS[count % 12]
            doc = make_doc(rng, out, "invoice", vendor, ("T5", "T6")[n % 2], "held_out")
            if count % 5 == 0:  # some bad invoices have a purchase order too
                add_purchase_order(rng, out, doc, "PO2")
            _MUTATE[error](doc, rng)
            doc["planted_errors"] = [error]
            out.append(doc)
            count += 1
    return _number(out, copies)


def _number(docs: list[dict], copies: list[dict]) -> list[dict]:
    """Assign ids and sequence numbers by arrival, so neither hints at which invoices are bad."""
    invoices = [d for d in docs if d["doc_type"] == "invoice"]
    # Sorting is stable and copies come last with a later date, so an original precedes its copy.
    ordered = sorted(invoices + copies, key=lambda d: d["received_at"])
    sequence: Counter = Counter()
    numbers = {}
    for position, doc in enumerate(ordered, 1):
        original = doc.pop("_copy_of", None)
        if original:
            doc["number"] = numbers[original] + doc.pop("_suffix")
        else:
            prefix = doc["number"].split("-")[0]
            sequence[prefix] += 1
            numbers[doc["id"]] = doc["number"] = f"{prefix}-2026-{sequence[prefix]:03d}"
        doc["_new_id"] = f"INV{position:04d}"
    for doc in ordered:
        doc["id"] = doc.pop("_new_id")
        doc["file"] = f"{doc['id']}.pdf"
    return ordered + [d for d in docs if d["doc_type"] != "invoice"]


def violations(doc: dict, earlier: list[dict]) -> set[str]:
    """Every rule `doc` breaks, given the invoices received before it."""
    found = set()
    parts = sum(Decimal(doc[k]) for k in ("subtotal", "cgst", "sgst", "igst"))
    if parts != Decimal(doc["total"]):
        found.add("tampered_total")
    if not doc["vendor_gstin"]:
        found.add("missing_tax_id")
    if doc["due_date"] < doc["issue_date"]:
        found.add("due_before_issue")
    if doc["currency"] != "INR":
        found.add("wrong_currency")
    same_state = doc["vendor_state"] == doc["buyer_state"]
    wrong = ("igst",) if same_state else ("cgst", "sgst")
    if any(Decimal(doc[k]) for k in wrong):
        found.add("wrong_tax_type")
    if doc["bank_account"] != _BANK[doc["vendor"]]:
        found.add("bank_mismatch")

    history = [d for d in earlier if d["vendor"] == doc["vendor"]]
    if len(history) >= 5 and Decimal(doc["total"]) > 10 * median(Decimal(d["total"]) for d in history):
        found.add("unusual_amount")
    copies = [d for d in history if (d["total"], d["issue_date"]) == (doc["total"], doc["issue_date"])]
    if any(d["number"] == doc["number"] for d in copies):
        found.add("duplicate")
    elif copies:
        found.add("near_duplicate")
    return found
