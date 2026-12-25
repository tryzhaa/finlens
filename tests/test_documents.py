from collections import Counter
from decimal import Decimal

import pytest

from finlens.validate.gstin import is_valid_gstin
from gen.documents import build_clean
from gen.world import VENDORS


@pytest.fixture(scope="module")
def docs():
    return build_clean(7)


def invoices(docs):
    return [d for d in docs if d["doc_type"] == "invoice"]


def test_counts_by_type(docs):
    assert Counter(d["doc_type"] for d in docs) == {
        "invoice": 300, "purchase_order": 60, "credit_note": 60, "receipt": 60}
    assert Counter(d["split"] == "train" for d in invoices(docs)) == {True: 200, False: 100}
    assert sum(len(d["items"]) == 40 for d in docs) == 30


def test_vendors(docs):
    assert len(VENDORS) == 12
    assert sum(v.state != "32" for v in VENDORS) >= 4
    assert all(is_valid_gstin(v.gstin) for v in VENDORS)


def test_tax_type_follows_state(docs):
    for d in docs:
        if d["vendor_state"] == d["buyer_state"]:
            assert Decimal(d["igst"]) == 0 and d["cgst"] == d["sgst"] != "0.00"
        else:
            assert Decimal(d["cgst"]) == Decimal(d["sgst"]) == 0 and Decimal(d["igst"]) > 0


def test_clean_arithmetic(docs):
    for d in docs:
        assert sum(Decimal(i["amount"]) for i in d["items"]) == Decimal(d["subtotal"])
        parts = sum(Decimal(d[k]) for k in ("subtotal", "cgst", "sgst", "igst"))
        assert parts == Decimal(d["total"])
        assert d["due_date"] >= d["issue_date"]


def test_train_templates_never_in_dev_or_test(docs):
    train = {d["template"] for d in docs if d["split"] == "train"}
    held_out = {d["template"] for d in docs if d["split"] in ("dev", "test")}
    assert not train & held_out
    assert {d["split"] for d in docs} == {"train", "dev", "test"}


def test_same_seed_same_records(docs):
    assert build_clean(7) == docs
    assert build_clean(8) != docs


def test_pii_has_no_pan_taken_from_gstin(docs):
    pans = {p["value"] for d in docs for p in d["pii"] if p["type"] == "PAN"}
    assert pans
    assert not any(pan in v.gstin for pan in pans for v in VENDORS)


def test_every_personal_type_occurs(docs):
    types = {p["type"] for d in docs for p in d["pii"]}
    assert types == {"PERSON", "PHONE", "EMAIL", "PAN", "UPI", "BANK_ACCOUNT", "AADHAAR"}


def test_purchase_orders_match_an_invoice(docs):
    by_po = {d["po_number"]: d for d in invoices(docs) if d["po_number"]}
    for po in (d for d in docs if d["doc_type"] == "purchase_order"):
        inv = by_po[po["number"]]
        assert (po["vendor"], po["items"], po["split"]) == (inv["vendor"], inv["items"], inv["split"])
        assert po["issue_date"] <= inv["issue_date"]
