import json
import os

import psycopg
import pytest

from finlens.ask.answer import Answer, Context, Source, ask
from finlens.ask.filters import Filters, parse_filters, unknown_vendor
from finlens.ask.text_route import names
from finlens.extract.llm import Reply
from finlens.extract.schema import InvoiceFields
from finlens.index.store import add_pages, correct_vendor
from finlens.sql.run import connect_readonly, grant
from finlens.store.db import init, save

URL = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="needs TEST_DATABASE_URL")
VENDORS = ["Monsoon Cloud Services", "Blue Kite Stationery"]


def test_filters_read_vendor_month_and_number():
    q = "Which monsoon  cloud services invoices from April 2026 include web hosting?"
    assert parse_filters(q, VENDORS) == Filters("Monsoon Cloud Services", 4, None, 2026)
    assert parse_filters("What is the total on invoice mcs-2026-017?", VENDORS) == Filters(
        None, None, "MCS-2026-017")
    assert parse_filters("Is invoice BKS-2026-001-R due?", VENDORS).number == "BKS-2026-001-R"
    assert parse_filters("Which invoice may be late?", VENDORS) == Filters(None, None, None)


def test_unknown_vendor_is_a_capitalised_name_after_from_by_or_did():
    assert unknown_vendor("Which invoices from Nobody Ltd include chairs?", VENDORS)
    assert unknown_vendor("How many invoices did Nobody Ltd issue in May 2026?", VENDORS)
    assert not unknown_vendor("Which invoices from April 2026 include chairs?", VENDORS)
    assert not unknown_vendor("Which invoices from Blue Kite Stationery have no GSTIN?", VENDORS)


class ScriptedLLM:
    """Replies in order; a route, a query, or a page judgement decided by the page text."""
    model = "fake"

    def __init__(self, *replies, page_word=None, quote=None, detail="", asks="detail"):
        self.replies, self.page_word, self.quote, self.calls = list(replies), page_word, quote, []
        self.detail, self.asks = detail, asks

    def complete(self, system, user, schema):
        self.calls.append((system, user, schema))
        if "asks" in schema["properties"]:
            return Reply(json.dumps({"asks": self.asks, "name": self.detail}), 1, 1, 0.0)
        if "found" in schema["properties"]:
            page = user.split("<page>")[1]
            found = bool(self.page_word) and self.page_word in page
            quote = self.quote if self.quote is not None else self.page_word if found else ""
            return Reply(json.dumps({"quote": quote, "found": found}), 1, 1, 0.0)
        return Reply(json.dumps(self.replies.pop(0)), 1, 1, 0.0)


class FakeEmbedder:
    model = "fake"

    def embed(self, texts):
        return [[1.0] + [0.0] * 767 for _ in texts]


def fields(number, vendor, total, day="2026-04-02"):
    return InvoiceFields(number=number, vendor=vendor, vendor_gstin=None, issue_date=day, due_date=day,
                         currency="INR", subtotal=total, cgst="0", sgst="0", igst="0", total=total,
                         bank_account=None, po_number=None)


@pytest.fixture
def context(tmp_path):
    with psycopg.connect(URL, autocommit=True) as admin:
        admin.execute("CREATE SCHEMA test_ask")
        try:
            admin.execute("SET search_path TO test_ask, public")
            init(admin)
            embedder = FakeEmbedder()
            stored = [
                ("MCS-2026-001", "Monsoon Cloud Services", "1000.00",
                 ["Monsoon Cloud Services\nCloud hosting", "Total INR 1,000.00"]),
                # The vendor was extracted wrongly, as happens with one layout.
                ("MCS-2026-002", "TAX INVOICE - ORIGINAL", "500.00",
                 ["Monsoon  Cloud Services\nExtra storage\nTotal INR 500.00"]),
                ("BKS-2026-001", "Blue Kite Stationery", "20.00", ["Blue Kite Stationery\nCloud hosting"]),
            ]
            for number, vendor, total, pages in stored:
                document = save(admin, number, f"{number}.pdf", len(pages), fields(number, vendor, total),
                                "m", "v1")
                add_pages(admin, document, pages, embedder)
            grant(admin, "test_ask")
            with connect_readonly(URL, "test_ask") as readonly:
                yield Context(admin, readonly, None, embedder, VENDORS, tmp_path / "sql.log")
        finally:
            admin.execute("DROP SCHEMA test_ask CASCADE")


def run(context, question, *replies, **kwargs):
    context.llm = ScriptedLLM(*replies, **kwargs)
    return ask(question, context)


SQL, TEXT = {"route": "sql"}, {"route": "text"}
SUM = {"sql": "SELECT sum(total) AS answer, array_agg(document_id) AS document_ids FROM invoices "
              "WHERE number LIKE 'MCS%'", "field": "total"}


@needs_db
@pytest.mark.parametrize("question", ["What is the total on invoice XXX-2026-000?",
                                      "Which invoices from Nobody Ltd include chairs?"])
def test_unknown_vendor_or_number_is_not_found_without_a_model_call(context, question):
    answer = run(context, question)
    assert (answer.value, answer.sources, context.llm.calls) == (None, [], [])


@needs_db
def test_sum_is_taken_from_sql_and_cites_each_document(context):
    answer = run(context, "What did Monsoon Cloud Services bill in April 2026?", SQL, SUM)
    assert answer == Answer("1500.00", [Source("MCS-2026-001.pdf", 2), Source("MCS-2026-002.pdf", 1)], "sql")


@needs_db
@pytest.mark.parametrize("bad", ["SELECT value AS answer, 1 AS document_ids FROM pii",
                                 "SELECT nothing FROM invoices",
                                 "SELECT total FROM invoices",
                                 "SELECT 42 AS answer, ARRAY[1] AS document_ids"])
def test_refused_sql_is_retried_once_then_not_found(context, bad):
    reply = {"sql": bad, "field": "total"}
    answer = run(context, "What did they bill?", SQL, reply, reply)
    assert (answer.value, answer.sources) == (None, [])
    assert "rejected" in context.llm.calls[2][1]
    assert run(context, "What did they bill?", SQL, reply, SUM).value == "1500.00"


@needs_db
@pytest.mark.parametrize("where", ["number = 'none'", "number LIKE 'MCS%' AND currency = 'USD'"])
def test_no_rows_and_null_sum_are_not_found(context, where):
    for select in ("sum(total) AS answer, array_agg(document_id) AS document_ids",
                   "count(*) AS answer, array_agg(document_id) AS document_ids"):
        reply = {"sql": f"SELECT {select} FROM invoices WHERE {where}", "field": "total"}
        answer = run(context, "What did they bill?", SQL, reply)
        assert (answer.value, answer.sources) == (None, [])


@needs_db
def test_line_item_answer_is_invoice_numbers_from_the_database(context):
    answer = run(context, "Which Monsoon Cloud Services invoices from April 2026 include web hosting?", TEXT,
                 page_word="Cloud hosting")
    assert answer == Answer(["MCS-2026-001"], [Source("MCS-2026-001.pdf", 1)], "text")


@needs_db
def test_wrong_stored_vendor_is_still_filtered_by_page_text(context):
    answer = run(context, "Which Monsoon Cloud Services invoices include disk space?", TEXT,
                 page_word="Extra storage")
    assert answer.value == ["MCS-2026-002"]


@needs_db
def test_nothing_on_any_page_is_not_found(context):
    answer = run(context, "What discount was given on invoice MCS-2026-001?", TEXT)
    assert (answer.value, answer.sources) == (None, [])
    assert len(context.llm.calls) == 4  # the route, the detail asked for, then each of its two pages


@needs_db
@pytest.mark.parametrize("quote", ["Discount 10%", "", "  "])
def test_a_match_must_quote_a_line_that_is_on_the_page(context, quote):
    answer = run(context, "What discount was given on invoice MCS-2026-001?", TEXT,
                 page_word="Cloud hosting", quote=quote)
    assert (answer.value, answer.sources) == (None, [])


@needs_db
def test_a_wrongly_extracted_vendor_is_corrected_so_sql_counts_it(context):
    for (document,) in context.admin.execute("SELECT id FROM documents").fetchall():
        correct_vendor(context.admin, document, VENDORS)
    assert [v for (v,) in context.admin.execute("SELECT vendor FROM invoices ORDER BY number")] == [
        "Blue Kite Stationery", "Monsoon Cloud Services", "Monsoon Cloud Services"]


@needs_db
def test_the_model_sees_the_vendor_as_stored_and_no_personal_details(context):
    run(context, "What did MONSOON   cloud services bill? Call +91 90000 00001", SQL, SUM)
    for _, user, _ in context.llm.calls:
        assert user.startswith("What did Monsoon Cloud Services bill?") and "90000" not in user


@pytest.mark.parametrize("question", ["Which Nobody Ltd invoices from April 2026 include web hosting?",
                                      "What is the total billed to Nobody Ltd in April 2026?"])
def test_unknown_vendor_is_seen_in_other_wordings(question):
    assert unknown_vendor(question, VENDORS)


@pytest.mark.parametrize("question", ["How many invoices from Jan 2026 are there?",
                                      "Which GST invoices include chairs?",
                                      "Which invoices were billed to Demo Traders?",
                                      "Which invoices include Cloud hosting?"])
def test_ordinary_words_are_not_an_unknown_vendor(question):
    assert not unknown_vendor(question, VENDORS)


@needs_db
def test_another_year_is_not_found(context):
    answer = run(context, "Which Monsoon Cloud Services invoices from April 2025 include web hosting?", TEXT,
                 page_word="Cloud hosting")
    assert (answer.value, answer.sources) == (None, [])


@needs_db
@pytest.mark.parametrize("select", [
    "999999 AS answer, ARRAY[document_id] AS document_ids FROM invoices",
    "sum(total) * 10 AS answer, array_agg(document_id) AS document_ids FROM invoices",
    "x AS answer, ARRAY[document_id] AS document_ids FROM (SELECT 7 AS x, document_id FROM invoices) t",
    "x.v AS answer, ARRAY[document_id] AS document_ids FROM invoices, (VALUES (7)) x(v)",
    "total AS answer, ARRAY[number] AS document_ids FROM invoices",
    "total AS answer, number AS document_ids FROM invoices",
    "sum(total) AS answer, array_agg(ARRAY[document_id]) AS document_ids FROM invoices"])
def test_typed_numbers_and_bad_document_ids_are_retried_not_crashed(context, select):
    reply = {"sql": f"SELECT {select}", "field": "total"}
    answer = run(context, "What did they bill?", SQL, reply, reply)
    assert (answer.value, answer.sources) == (None, [])
    assert "rejected" in context.llm.calls[2][1]


@needs_db
@pytest.mark.parametrize("detail, line", [("discount", "Total INR 1,000.00"),
                                          ("SWIFT code", "Monsoon Cloud Services")])
def test_a_named_detail_needs_a_line_that_names_it(context, detail, line):
    answer = run(context, f"What {detail} is on invoice MCS-2026-001?", TEXT, page_word=line, detail=detail)
    assert (answer.value, answer.sources) == (None, [])


@needs_db
def test_a_named_detail_is_found_where_the_page_names_it(context):
    answer = run(context, "What total is on invoice MCS-2026-001?", TEXT, page_word="Total INR 1,000.00",
                 detail="Total amount")
    assert answer == Answer(["MCS-2026-001"], [Source("MCS-2026-001.pdf", 2)], "text")


@pytest.mark.parametrize("detail, line, named", [
    ("vehicle number", "Inv. Number: CHC-2026-019", False),
    ("SWIFT code", "Bank A/c: <BANK_ACCOUNT_1> IFSC: ZZZZ0000006", False),
    ("IFSC code", "IFSC: ZZZZ0000006", True),
    ("buyer state code", "Buyer state code: 32", True),
    ("discount", "Discounts: INR 10.00", True),
    ("number", "Inv. Number: 1", True)])  # nothing distinctive to look for, so the model decides
def test_names(detail, line, named):
    assert names(detail, line) is named


@needs_db
def test_an_item_may_be_worded_differently_from_the_line(context):
    answer = run(context, "Which Monsoon Cloud Services invoices include web servers?", TEXT,
                 page_word="Cloud hosting", detail="web servers", asks="item")
    assert answer.value == ["MCS-2026-001"]


@needs_db
def test_each_question_is_audited_with_its_route_and_sql(context):
    query = ("SELECT total AS answer, ARRAY[document_id] AS document_ids FROM invoices "
             "WHERE number = 'MCS-2026-001'")
    answer = run(context, "What is the total on invoice MCS-2026-001? Call 9876543210.",
                 {"route": "sql"}, {"sql": query, "field": "total"})
    assert answer.query == query
    run(context, "Which invoices from Nobody Ltd include chairs?")
    (first,), (second,) = context.admin.execute("SELECT detail FROM audit_log ORDER BY id").fetchall()
    assert first["route"] == "sql" and first["query"] == query and "9876543210" not in first["question"]
    assert second["route"] == "refused" and second["answer"] is None


@needs_db
def test_the_answer_column_may_carry_the_field_name(context):
    query = "SELECT vendor, ARRAY[document_id] AS document_ids FROM invoices WHERE number = 'MCS-2026-001'"
    answer = run(context, "Which vendor issued invoice MCS-2026-001?", {"route": "sql"},
                 {"sql": query, "field": "vendor"})
    assert answer.value == "Monsoon Cloud Services"


@needs_db
def test_a_typed_value_under_another_column_name_is_still_refused(context):
    query = "SELECT 'Nobody' AS vendor, ARRAY[document_id] AS document_ids FROM invoices"
    bad = {"sql": query, "field": "vendor"}
    answer = run(context, "Which vendor issued invoice MCS-2026-001?", {"route": "sql"}, bad, bad)
    assert answer.value is None
