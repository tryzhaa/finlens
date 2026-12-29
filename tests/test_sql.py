import json
import os

import psycopg
import pytest

from finlens.extract.schema import InvoiceFields
from finlens.sql.guard import Refused, check_select
from finlens.sql.run import connect_readonly, grant, run_select
from finlens.store.db import init, save

URL = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="needs TEST_DATABASE_URL")


@pytest.mark.parametrize("query", [
    "DELETE FROM invoices", "SELECT 1; DROP TABLE invoices", "SELECT value FROM pii",
    "SELECT bank_account FROM invoices", "SELECT * FROM invoices", "SELECT i.* FROM invoices i",
    "SELECT * FROM pg_catalog.pg_authid", "SELECT number FROM public.invoices",
    "SELECT set_config('role', 'postgres', false)", "SELECT pg_sleep(10)",
    "SELECT query_to_xml('SELECT value FROM pii', true, true, '')",
    "WITH d AS (DELETE FROM invoices RETURNING *) SELECT * FROM d",
    "SELECT total FROM invoices FOR UPDATE", "SELECT total INTO copy FROM invoices",
    "SELECT total FROM invoices UNION SELECT value FROM pii", "SELECT invoices FROM invoices",
    "not sql", "SELECT 'unclosed", ""])
def test_guard_refuses(query):
    with pytest.raises(Refused):
        check_select(query)


_SUM = ("SELECT sum(total) AS answer, array_agg(document_id) AS document_ids FROM "
        "(SELECT DISTINCT ON (number) document_id, total FROM invoices ORDER BY number) x")
_MAX = ("WITH m AS (SELECT document_id, number, total FROM invoices WHERE vendor ILIKE 'v%' "
        "AND currency = 'INR' AND extract(month FROM issue_date) = 3) "
        "SELECT number AS answer, (SELECT array_agg(document_id) FROM m) AS document_ids "
        "FROM m ORDER BY total DESC LIMIT 1")
_COUNT = ("SELECT count(*) AS answer, array_agg(r.document_id) AS document_ids FROM receipts r "
          "JOIN documents d ON d.id = r.document_id")


@pytest.mark.parametrize("query", [_SUM, _MAX, _COUNT,
                                  "SELECT total AS answer, ARRAY[document_id] AS document_ids FROM invoices"])
def test_guard_accepts_the_queries_questions_need(query):
    assert check_select(query) == query


@pytest.fixture
def readonly(tmp_path):
    with psycopg.connect(URL, autocommit=True) as admin:
        admin.execute("CREATE SCHEMA test_sql")
        try:
            admin.execute("SET search_path TO test_sql, public")
            init(admin)
            save(admin, "h", "a.pdf", 1, InvoiceFields(
                number="A-1", vendor="V", vendor_gstin=None, issue_date="2026-01-02",
                due_date="2026-01-17", currency="INR", subtotal="100", cgst="9", sgst="9", igst="0",
                total="118", bank_account="000111222333", po_number=None), "m", "v1",
                vault={"<PHONE_1>": ("PHONE", "+91 90000 00001")})
            grant(admin, "test_sql")
            with connect_readonly(URL, "test_sql") as conn:
                yield conn
        finally:
            admin.execute("DROP SCHEMA test_sql CASCADE")


@needs_db
@pytest.mark.parametrize("query", [
    "SELECT value FROM pii", "SELECT bank_account FROM invoices", "UPDATE invoices SET total = 0",
    "CREATE TABLE t (x int)"])
def test_the_role_holds_without_the_guard(readonly, query):
    readonly.execute("SET default_transaction_read_only = off")  # a session can; privileges must still hold
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        readonly.execute(query)


@needs_db
def test_a_slow_query_is_cancelled(readonly):
    with pytest.raises(psycopg.errors.QueryCanceled):
        readonly.execute("SELECT pg_sleep(10)")


@needs_db
def test_run_select_returns_dicts_and_logs_every_query(readonly, tmp_path):
    log = tmp_path / "sql.log"
    assert run_select(readonly, "SELECT number FROM invoices", log) == [{"number": "A-1"}]
    with pytest.raises(Refused):
        run_select(readonly, "SELECT value FROM pii", log)
    with pytest.raises(psycopg.Error):
        run_select(readonly, "SELECT nothing FROM invoices", log)
    lines = [json.loads(line) for line in log.read_text().splitlines()]
    assert lines[0] == {"query": "SELECT number FROM invoices", "rows": 1}
    assert [sorted(line) for line in lines[1:]] == [["error", "query"]] * 2
