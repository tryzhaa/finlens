import json
import os
from datetime import date

import psycopg
import pymupdf
import pytest

from finlens.agent.invoice import process
from finlens.extract.llm import Reply
from finlens.store.db import init
from finlens.store.ledger import pending_reviews
from finlens.validate.gstin import make_gstin

URL = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="needs TEST_DATABASE_URL")
GSTIN = make_gstin("32", "ABCDE1234F")
MASTER = {"Acme": {"state": "32", "bank_account": "111222333"}}
FIELDS = {"number": "A-1", "vendor": "Acme", "vendor_gstin": GSTIN, "issue_date": "2026-03-01",
          "due_date": "2026-03-08", "currency": "INR", "subtotal": "100.00", "cgst": "9.00", "sgst": "9.00",
          "igst": "0.00", "total": "118.00", "bank_account": "111222333", "po_number": None}
TEXT = f"""TAX INVOICE
Acme
GSTIN {GSTIN}
Invoice No A-1
Date 2026-03-01
Due 2026-03-08
Subtotal INR 100.00
CGST INR 9.00
SGST INR 9.00
Total INR 118.00
Account No 111222333"""


class Fixed:
    model = "fake"

    def complete(self, system, user, schema):
        return Reply(json.dumps(FIELDS), 1, 1, 0.0)


def pdf(path, text):
    with pymupdf.open() as doc:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
        else:
            page.draw_rect((72, 72, 200, 200))
        doc.save(path)
    return path


@pytest.fixture
def conn():
    with psycopg.connect(URL) as conn:
        conn.execute("DROP SCHEMA IF EXISTS pipe_test CASCADE")
        conn.execute("CREATE SCHEMA pipe_test")
        conn.execute("SET search_path TO pipe_test, public")
        conn.commit()
        init(conn)
        yield conn
        conn.rollback()
        conn.execute("DROP SCHEMA pipe_test CASCADE")


@needs_db
def test_clean_invoice_is_approved_and_the_same_file_again_is_queued(conn, tmp_path):
    path = pdf(tmp_path / "a.pdf", TEXT)
    first = process(conn, path, Fixed(), MASTER)
    assert (first.decision, first.reasons) == ("approved", [])
    again = process(conn, path, Fixed(), MASTER)
    assert (again.decision, again.reasons) == ("queued", ["duplicate"])
    assert [r["reasons"] for r in pending_reviews(conn)] == [["duplicate"]]
    events = [e for (e,) in conn.execute("SELECT event FROM audit_log ORDER BY id")]
    assert events == ["received", "approved", "received", "queued"]


@needs_db
def test_a_scan_is_queued_not_guessed(conn, tmp_path):
    outcome = process(conn, pdf(tmp_path / "s.pdf", ""), Fixed(), MASTER)
    assert outcome.reasons == ["unreadable"] and outcome.decision == "queued"


@needs_db
def test_a_value_not_on_the_page_is_queued(conn, tmp_path):
    outcome = process(conn, pdf(tmp_path / "b.pdf", TEXT.replace("Invoice No A-1", "Invoice No B-7")),
                      Fixed(), MASTER)
    assert outcome.reasons == ["low_confidence_number"]


@needs_db
def test_the_audit_entry_names_model_and_prompt_version_and_holds_no_account(conn, tmp_path):
    process(conn, pdf(tmp_path / "a.pdf", TEXT), Fixed(), MASTER, received_at=date(2026, 3, 2).isoformat())
    detail = "".join(json.dumps(d) for (d,) in conn.execute("SELECT detail FROM audit_log"))
    assert "fake" in detail and "v3" in detail and "111222333" not in detail
