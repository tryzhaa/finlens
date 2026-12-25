from datetime import date

from finlens.extract.confidence import confidence
from finlens.extract.schema import InvoiceFields
from finlens.validate.gstin import make_gstin

GSTIN = make_gstin("32", "ZZZCB0001Z")
VENDORS = {"Blue Kite Stationery": "32"}
TEXT = f"""Blue Kite Stationery
GSTIN: {GSTIN}
Invoice No: BKS-2026-001
Invoice Date: 01 Mar 2026
Due Date: 15/03/2026
Subtotal INR 1,000.00
CGST 9% INR 90.00
SGST 9% INR 90.00
Total INR 1,180.00
Bank A/c: 000111000001"""
GOOD = {"number": "BKS-2026-001", "vendor": "Blue Kite Stationery", "vendor_gstin": GSTIN,
            "issue_date": date(2026, 3, 1), "due_date": date(2026, 3, 15), "currency": "INR", "subtotal": "1000.00",
            "cgst": "90.00", "sgst": "90.00", "igst": "0.00", "total": "1180.00", "bank_account": "000111000001",
            "po_number": None}


def run(**changes):
    return confidence(InvoiceFields(**{**GOOD, **changes}), TEXT, VENDORS)


def test_values_printed_on_the_page_are_high():
    assert set(run().values()) == {"high"}


def test_values_not_on_the_page_are_low():
    result = run(number="BKS-2026-999", due_date=date(2026, 3, 16), bank_account="999", po_number="PO-1")
    assert [result[f] for f in ("number", "due_date", "bank_account", "po_number")] == ["low"] * 4
    assert result["issue_date"] == "high"


def test_vendor_outside_the_master_is_low():
    assert run(vendor="Invoice No")["vendor"] == "low"


def test_amounts_that_do_not_add_up_are_all_low():
    result = run(total="1000.00")
    assert [result[f] for f in ("subtotal", "cgst", "sgst", "igst", "total")] == ["low"] * 5
