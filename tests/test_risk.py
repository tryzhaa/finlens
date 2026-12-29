import os
from datetime import date
from decimal import Decimal

import psycopg
import pytest

from finlens.classify.title import title_rule
from finlens.extract.schema import InvoiceFields
from finlens.risk.rules import assess
from finlens.store.db import init, save
from finlens.store.ledger import (audit, decide_review, history, open_review, pending_reviews,
                                  purchase_orders, save_purchase_order)
from finlens.validate.gstin import make_gstin

URL = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="needs TEST_DATABASE_URL")
MASTER = {"Acme": {"state": "32", "bank_account": "111"}}


def invoice(**changes):
    values = {"number": "A-1", "vendor": "Acme", "vendor_gstin": make_gstin("32", "ABCDE1234F"),
              "issue_date": date(2026, 3, 1), "due_date": date(2026, 3, 8), "currency": "INR",
              "subtotal": "100.00", "cgst": "9.00", "sgst": "9.00", "igst": "0.00", "total": "118.00",
              "bank_account": "111", "po_number": None}
    return InvoiceFields(**values | changes)


def test_clean_invoice_has_no_flags():
    assert assess(invoice(), [], MASTER, {}) == set()


def test_same_number_total_and_date_is_a_duplicate():
    assert assess(invoice(), [invoice()], MASTER, {}) == {"duplicate"}


def test_changed_number_is_a_near_duplicate():
    assert assess(invoice(number="A-1-R"), [invoice()], MASTER, {}) == {"near_duplicate"}


def test_over_ten_times_the_median_of_five_earlier_is_unusual():
    earlier = [invoice(number=f"A-{n}", issue_date=date(2026, 1, n)) for n in range(1, 6)]
    big = invoice(number="A-9", subtotal="2000.00", cgst="180.00", sgst="180.00", total="2360.00")
    assert assess(big, earlier, MASTER, {}) == {"unusual_amount"}
    assert assess(big, earlier[:4], MASTER, {}) == set()


@pytest.mark.parametrize("change, flag", [
    ({"bank_account": "999"}, "bank_mismatch"),
    ({"bank_account": None}, "missing_bank_account"),
    ({"vendor": "Nobody"}, "unknown_vendor"),
])
def test_vendor_master_checks(change, flag):
    assert flag in assess(invoice(**change), [], MASTER, {})


def test_purchase_order_must_exist_and_agree():
    order = {"vendor": "Acme", "total": Decimal("118.00")}
    assert assess(invoice(po_number="PO-1"), [], MASTER, {"PO-1": order}) == set()
    assert assess(invoice(po_number="PO-1"), [], MASTER, {}) == {"po_not_found"}
    assert assess(invoice(po_number="PO-1"), [], MASTER, {"PO-1": order | {"total": Decimal("1.00")}}) == {
        "po_mismatch"}


def test_title_rule():
    assert title_rule("PURCHASE ORDER\nx") == "purchase_order"
    assert title_rule("TAX INVOICE\nreceipt") == "invoice"


@pytest.fixture
def conn():
    with psycopg.connect(URL) as conn:
        conn.execute("DROP SCHEMA IF EXISTS risk_test CASCADE")
        conn.execute("CREATE SCHEMA risk_test")
        conn.execute("SET search_path TO risk_test, public")
        conn.commit()
        init(conn)
        yield conn
        conn.rollback()
        conn.execute("DROP SCHEMA risk_test CASCADE")


@needs_db
def test_history_has_one_entry_per_arrival(conn):
    save(conn, "h1", "a.pdf", 1, invoice(), "m", "v")
    save(conn, "h1", "b.pdf", 1, invoice(), "m", "v")
    assert history(conn) == [invoice(), invoice()]


@needs_db
def test_purchase_orders_are_stored(conn):
    save_purchase_order(conn, "PO-1", "Acme", Decimal("118.00"))
    assert purchase_orders(conn) == {"PO-1": {"vendor": "Acme", "total": Decimal("118.00")}}


@needs_db
def test_a_review_is_decided_once_and_audited(conn):
    review = open_review(conn, "h1", "a.pdf", ["duplicate"])
    assert [r["id"] for r in pending_reviews(conn)] == [review]
    decide_review(conn, review, approve=False, reviewer="asha")
    assert pending_reviews(conn) == []
    with pytest.raises(ValueError):
        decide_review(conn, review, approve=True, reviewer="asha")
    events = conn.execute("SELECT event, actor FROM audit_log ORDER BY id").fetchall()
    assert ("review_rejected", "asha") in events


@needs_db
@pytest.mark.parametrize("statement", ["UPDATE audit_log SET actor = 'x'", "DELETE FROM audit_log",
                                       "TRUNCATE audit_log"])
def test_audit_log_cannot_be_changed(conn, statement):
    audit(conn, "seen", "h1", {})
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute(statement)
