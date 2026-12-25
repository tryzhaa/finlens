from datetime import date

import pytest

from finlens.extract.schema import InvoiceFields
from finlens.validate.checks import check
from finlens.validate.gstin import make_gstin

GOOD = {"number": "A-1", "vendor": "V", "vendor_gstin": make_gstin("32", "ZZZCB0001Z"), "issue_date": date(2026, 3, 1),
            "due_date": date(2026, 3, 15), "currency": "INR", "subtotal": "100.00", "cgst": "9.00", "sgst": "9.00",
            "igst": "0.00", "total": "118.00", "bank_account": "1", "po_number": None}


def run(state="32", **changes):
    return check(InvoiceFields(**{**GOOD, **changes}), state)


def test_clean_invoice_has_no_findings():
    assert run() == set()
    assert run(state="29", cgst="0.00", sgst="0.00", igst="18.00") == set()
    assert run(due_date=date(2026, 3, 1)) == set()


@pytest.mark.parametrize("changes,expected", [
    ({"total": "118.01"}, "tampered_total"),
    ({"due_date": date(2026, 2, 28)}, "due_before_issue"),
    ({"vendor_gstin": None}, "missing_tax_id"),
    ({"vendor_gstin": "32ZZZCB0001Z1Z0"}, "invalid_tax_id"),
    ({"currency": "USD"}, "wrong_currency"),
    ({"cgst": "0.00", "sgst": "0.00", "igst": "18.00"}, "wrong_tax_type"),
])
def test_each_rule(changes, expected):
    assert run(**changes) == {expected}


def test_unequal_cgst_and_sgst_is_a_tax_error():
    assert run(cgst="10.00", sgst="8.00") == {"wrong_tax_type"}


def test_unknown_vendor_state_skips_the_tax_type_rule():
    assert run(state=None, cgst="0.00", sgst="0.00", igst="18.00") == set()
