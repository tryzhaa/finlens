import os
from decimal import Decimal

import psycopg
import pytest

from finlens.extract.schema import InvoiceFields
from finlens.store.db import init, save

URL = os.environ.get("TEST_DATABASE_URL")  # never DATABASE_URL: that holds real stored data
pytestmark = pytest.mark.skipif(not URL, reason="needs TEST_DATABASE_URL")

FIELDS = InvoiceFields(
    number="A-1", vendor="V", vendor_gstin=None, issue_date="2026-01-02", due_date="2026-01-17",
    currency="INR", subtotal="100.10", cgst="9.01", sgst="9.01", igst="0", total="118.12",
    bank_account=None, po_number=None)


@pytest.fixture
def conn():
    """A throwaway schema, so no existing table is ever touched."""
    with psycopg.connect(URL, autocommit=True) as connection:
        connection.execute("CREATE SCHEMA test_store")
        try:
            connection.execute("SET search_path TO test_store, public")
            init(connection)
            yield connection
        finally:
            connection.execute("DROP SCHEMA test_store CASCADE")


def one(conn, query):
    return conn.execute(query).fetchone()


def test_amounts_keep_their_paise(conn):
    save(conn, "hash1", "a.pdf", 1, FIELDS, "m", "v1")
    assert one(conn, "SELECT total FROM invoices")[0] == Decimal("118.12")


def test_a_file_received_twice_is_one_document_and_two_receipts(conn):
    first = save(conn, "hash1", "a.pdf", 1, FIELDS, "m", "v1", "2026-01-05")
    assert save(conn, "hash1", "copy.pdf", 1, FIELDS, "m", "v1", "2026-01-09") == first
    assert one(conn, "SELECT count(*) FROM documents")[0] == 1
    assert one(conn, "SELECT count(*), max(received_at)::date::text FROM receipts") == (2, "2026-01-09")


def test_ingesting_the_same_arrival_again_adds_nothing(conn):
    save(conn, "hash1", "a.pdf", 1, FIELDS, "m", "v1", "2026-01-05")
    save(conn, "hash1", "a.pdf", 1, FIELDS, "m", "v1", "2026-01-05")
    assert one(conn, "SELECT count(*) FROM receipts")[0] == 1


def test_a_later_good_extraction_replaces_a_failure(conn):
    save(conn, "h", "scan.pdf", 1, None, "m", "v1")
    assert one(conn, "SELECT count(*) FROM invoices")[0] == 0
    save(conn, "h", "scan.pdf", 1, FIELDS, "m", "v2")
    assert one(conn, "SELECT status, prompt_version FROM documents") == ("extracted", "v2")
    assert one(conn, "SELECT count(*) FROM invoices")[0] == 1


def test_a_later_failure_keeps_the_good_extraction(conn):
    save(conn, "h", "a.pdf", 1, FIELDS, "m", "v1")
    save(conn, "h", "a.pdf", 1, None, "m", "v2")
    assert one(conn, "SELECT status, prompt_version FROM documents") == ("extracted", "v1")
    assert one(conn, "SELECT count(*) FROM invoices")[0] == 1


def test_originals_are_kept_apart_and_follow_their_document(conn):
    vault = {"<PHONE_1>": ("PHONE", "+91 90000 00001")}
    save(conn, "h", "a.pdf", 1, FIELDS, "m", "v3", vault=vault)
    save(conn, "h", "a.pdf", 1, FIELDS, "m", "v3", vault=vault)
    assert conn.execute("SELECT token, kind, value FROM pii").fetchall() == [
        ("<PHONE_1>", "PHONE", "+91 90000 00001")]
