"""One test per finding of the second review, of the fixes themselves."""
# ruff: noqa: F811 (pytest fixtures imported from the first review's tests)
from decimal import Decimal

import pymupdf
import pytest
from tests.test_hardening import MASTER, URL, Says, conn, needs_db, run  # noqa: F401
from tests.test_pipeline import TEXT, pdf

from finlens.agent.invoice import payment_details, process
from finlens.ingest.ocr import RapidOCREngine
from finlens.ingest.pdf import NoTextError, differs, read_pages
from finlens.observe import CapReached, TracedLLM
from finlens.protect.masking import mask
from finlens.sql.run import connect_readonly, grant, run_select
from finlens.store.db import init
from finlens.store.ledger import decide_review, history, pending_reviews


class Sees:
    """Stands in for OCR: what the rendered page shows."""

    def __init__(self, text):
        self.text = text

    def read(self, path):
        return [self.text]


# 1 and 2: what the code reads must be what the page shows

@needs_db
@pytest.mark.parametrize("shown", [
    TEXT.replace("INR", "USD"),                       # hidden or remapped currency
    TEXT.replace("111222333", "999888777666"),        # remapped account
    TEXT.replace("118.00", "11800.00"),               # remapped amounts
])
def test_text_that_differs_from_the_page_is_queued(conn, tmp_path, shown):
    assert "text_differs_from_page" in run(conn, tmp_path, ocr=Sees(shown)).reasons


@needs_db
def test_a_page_that_reads_the_same_is_approved(conn, tmp_path):
    shown = TEXT.replace("Invoice No A-1", "lnvoice N0 A-1").replace(" 118.00", "118.00")
    assert run(conn, tmp_path, ocr=Sees(shown)).decision == "approved"


@needs_db
def test_payment_details_only_in_the_picture_of_the_page_are_queued(conn, tmp_path):
    reasons = run(conn, tmp_path, ocr=Sees(TEXT + "\nNEW BANK A/c: 999888777666")).reasons
    assert "other_bank_account" in reasons


@needs_db
def test_white_text_behind_visible_text_is_queued_with_real_ocr(conn, tmp_path):
    path = tmp_path / "a.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        for n, line in enumerate(TEXT.replace("INR", "USD").split("\n")):
            y = 72 + 18 * n
            page.insert_text((72, y), line, fontsize=12)
            if "USD" in line:
                before = pymupdf.get_text_length(line.split("USD")[0], fontsize=12)
                page.insert_text((72 + before, y), "INR", fontsize=12, color=(1, 1, 1))
        doc.save(path)
    outcome = process(conn, path, Says(), MASTER, ocr=RapidOCREngine())
    assert outcome.decision == "queued"


@pytest.mark.parametrize(("read", "shown"), [
    ("Paint 7 11600.00", "Paint 11600.00"), ("Phone: +91 90000 00512", "Phone:+919000000512"),
    ("IFSC: ZZZZ0000001", "IFSC: ZZZZO0O0O01"),
])
def test_ocr_spacing_and_lookalikes_are_not_differences(read, shown):
    assert not differs(read, shown)


# 3: other ways to ask to be paid

@pytest.mark.parametrize("line", [
    "Bank details changed. Pay to 9998 8877 7666", "Pay to 999 888 777 666", "Pay by UPI to evil@okaxis",
    "Pay to 9876543210", "Please remit to 999888/777666", "New A/c: 99988877",
    "Transfer to IBAN GB29 NWBK 6016 1331 9268 19", "Our new bank account:\n9998.8877.7666",
])
def test_other_payment_details_are_seen(line):
    assert payment_details(f"{TEXT}\n{line}", "111222333")


@pytest.mark.parametrize("line", [
    "Account No 111 222 333", "Payment due: 05-03-2026", "Pay INR 11800.00 by 2026-03-08",
    "Bank of India IFSC BKID0001234", "UPI: sam12@okdemo", "PO Ref: 4500012345", "Ack No: 112610000123456",
    "E-Way Bill No 123456789012",
])
def test_ordinary_lines_are_not_payment_details(line):
    assert not payment_details(f"{TEXT}\n{line}", "111222333")


# Long business numbers are kept

@pytest.mark.parametrize("line", [
    "PO Ref: 4500012345", "Ack No: 112610000123456", "E-Way Bill No 123456789012",
    "Invoice No 202600012345", "Order No. 4500012345",
])
def test_labelled_business_numbers_are_not_masked(line):
    assert mask(line).text == line


def test_an_unlabelled_long_number_is_still_masked():
    assert "999888777666" not in mask("Ref 999888777666 please note 999888777666 here\n999888777666").text.split(
        "\n")[1]


@needs_db
def test_a_masked_invoice_number_is_stored_as_printed(conn, tmp_path):
    text = TEXT.replace("Invoice No A-1", "202600012345")
    run(conn, tmp_path, text=text, llm=Says(number="<LONG_NUMBER_1>"))
    assert conn.execute("SELECT number FROM invoices").fetchone()[0] == "202600012345"


# 4: upgrading a database

@needs_db
def test_upgrading_does_not_approve_what_was_queued_or_rejected(conn, tmp_path):
    run(conn, tmp_path, llm=Says(currency="USD"), text=TEXT.replace("INR", "USD"), name="a.pdf")
    run(conn, tmp_path, llm=Says(currency="USD", number="B-2"), text=TEXT.replace("INR", "USD") + "\nB-2",
        name="b.pdf")
    decide_review(conn, pending_reviews(conn)[0]["id"], False, "ravi")
    conn.execute("ALTER TABLE invoices DROP COLUMN status")  # as the older schema was
    init(conn)
    found = conn.execute("SELECT status FROM invoices ORDER BY document_id").fetchall()
    assert [s for (s,) in found] == ["rejected", "queued"]


# Approval records

@needs_db
def test_resending_an_approved_file_does_not_count_twice_as_approved(conn, tmp_path):
    path = pdf(tmp_path / "a.pdf", TEXT)
    for _ in range(2):
        process(conn, path, Says(), MASTER)
    assert len(history(conn, approved_only=True)) == 1 and len(history(conn)) == 2


@needs_db
def test_reading_an_approved_file_again_does_not_change_it(conn, tmp_path):
    path = pdf(tmp_path / "a.pdf", TEXT)
    process(conn, path, Says(), MASTER)
    process(conn, path, Says(total="999999.00", subtotal="999981.00"), MASTER)
    assert conn.execute("SELECT total FROM invoices").fetchone()[0] == Decimal("118.00")


@needs_db
def test_a_resent_rejected_file_stays_out_of_answers(conn, tmp_path):
    path = pdf(tmp_path / "a.pdf", TEXT.replace("INR", "USD"))
    process(conn, path, Says(currency="USD"), MASTER)
    decide_review(conn, pending_reviews(conn)[0]["id"], False, "ravi")
    process(conn, path, Says(currency="USD"), MASTER)
    grant(conn, "hard_test")
    with connect_readonly(URL, "hard_test") as readonly:
        for table in ("invoices", "documents", "receipts"):
            assert run_select(readonly, f"SELECT count(*) AS n FROM {table}")[0]["n"] == 0, table


# Limits

def test_a_huge_page_is_not_rendered(tmp_path):
    path = tmp_path / "a.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=14400, height=14400).insert_text((72, 72), "Total INR 1.00")
        doc.save(path)
    with pytest.raises(NoTextError):
        read_pages(path)


def test_the_cap_counts_a_token_for_every_byte(tmp_path):
    class Paid:
        model = "claude-haiku-5-5"

        def complete(self, *args):
            raise AssertionError("must not be called")

    # 150,000 bytes could be 150,000 tokens, at the long-prompt price: $0.085.
    with pytest.raises(CapReached):
        TracedLLM(Paid(), tmp_path / "t.jsonl", daily_cap_usd=0.05).complete("s", "अ" * 50_000, {})


def test_a_tracing_failure_does_not_lose_the_reply(tmp_path):
    def broken(entry):
        raise RuntimeError("tracing is down")

    assert TracedLLM(Says(), tmp_path / "t.jsonl", sink=broken).complete("s", "u", {}).text


# Missed values

@needs_db
@pytest.mark.parametrize("line", ["P.O. No: PO-9", "PO No PO-9", "Purchase Order No. PO-9", "Order Ref PO-9",
                                  "Your order: PO-9"])
def test_a_printed_order_number_the_model_missed_is_queued(conn, tmp_path, line):
    assert "po_unread" in run(conn, tmp_path, text=f"{TEXT}\n{line}").reasons


@needs_db
def test_a_post_office_box_is_not_a_purchase_order(conn, tmp_path):
    assert run(conn, tmp_path, text=f"{TEXT}\nP.O. Box 1234").decision == "approved"


@needs_db
def test_a_dropped_tax_with_words_after_it_is_queued(conn, tmp_path):
    text = TEXT.replace("CGST INR 9.00", "CGST 9% INR 9.00 (Kerala)").replace(
        "SGST INR 9.00", "SGST 9% INR 9.00 (Kerala)")
    reasons = run(conn, tmp_path, text=text, llm=Says(subtotal="118.00", cgst="0.00", sgst="0.00")).reasons
    assert "low_confidence_cgst" in reasons


@needs_db
def test_embedding_does_not_happen_inside_the_lock(conn, tmp_path):
    held = []

    class Embedder:
        def embed(self, texts):
            held.append(conn.execute(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND granted").fetchone()[0])
            return [[0.0] * 768 for _ in texts]

    run(conn, tmp_path, embedder=Embedder())
    assert held == [0]


# Coloured text is visible

@pytest.mark.parametrize("colour", [(1, 0.65, 0), (0.1, 0.74, 0.61), (0.36, 0.75, 0.87)])
def test_brand_colours_are_not_hidden(tmp_path, colour):
    path = tmp_path / "a.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "coloured words", fontsize=12, color=colour)
        doc.save(path)
    assert "coloured" in read_pages(path)[0].text


# Filenames

@needs_db
def test_filenames_with_underscores_are_masked_and_stay_distinct(conn, tmp_path):
    for n, name in enumerate(("acct_111222333444.pdf", "acct_555666777888.pdf")):
        run(conn, tmp_path, text=f"{TEXT}\n{n}", name=name)
    names = [n for (n,) in conn.execute("SELECT filename FROM receipts ORDER BY id")]
    assert len(set(names)) == 2 and not any("111222" in n or "555666" in n for n in names)
