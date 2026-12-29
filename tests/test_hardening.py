"""One test per way the review of weeks 6-8 got a bad document through."""
import json
import os
import threading
import time
from datetime import date

import psycopg
import pymupdf
import pytest
from tests.test_pipeline import FIELDS, GSTIN, TEXT, pdf
from tests.test_risk import invoice

from finlens.agent.invoice import process
from finlens.classify.title import document_kind
from finlens.extract.llm import Reply
from finlens.ingest.ocr import RapidOCREngine
from finlens.ingest.pdf import NoTextError, read_pages
from finlens.observe import CapReached, TracedLLM
from finlens.risk.rules import assess
from finlens.sql.run import connect_readonly, grant, run_select
from finlens.store.db import init
from finlens.store.ledger import decide_review, history, pending_reviews, purchase_orders

URL = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="needs TEST_DATABASE_URL")
MASTER = {"Acme": {"state": "32", "bank_account": "111222333", "gstin": GSTIN}}


class Says:
    model = "fake"

    def __init__(self, **changes):
        self.fields = FIELDS | changes

    def complete(self, system, user, schema):
        return Reply(json.dumps(self.fields), 1, 1, 0.0)


@pytest.fixture
def conn():
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS hard_test CASCADE")
        conn.execute("CREATE SCHEMA hard_test")
        conn.execute("SET search_path TO hard_test, public")
        init(conn)
        yield conn
        conn.execute("DROP SCHEMA hard_test CASCADE")


def run(conn, tmp_path, text=TEXT, llm=None, name="a.pdf", **kwargs):
    return process(conn, pdf(tmp_path / name, text), llm or Says(), MASTER, **kwargs)


# C1: text a person cannot see

def _planted(path, style):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 72), "Total INR 118.00")
        where = (72, 300)
        if style == "grey":
            page.insert_text(where, "secret words", color=(0.94, 0.94, 0.94))
        elif style == "tiny":
            page.insert_text(where, "secret words", fontsize=4)
        elif style == "faint":
            page.insert_text(where, "secret words", fill_opacity=0.11, stroke_opacity=0.11)
        elif style == "dark box":
            page.draw_rect((60, 280, 300, 320), fill=(0, 0, 0), color=(0, 0, 0))
            page.insert_text(where, "secret words", color=(0, 0, 0))
        else:
            page.insert_text(where, "secret words")
            if style == "white box":
                page.draw_rect((60, 280, 300, 320), fill=(1, 1, 1), color=(1, 1, 1))
            else:
                image = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 50, 50))
                image.set_rect(image.irect, (200, 180, 160))
                page.insert_image((0, 250, 600, 400), pixmap=image, keep_proportion=False)
        doc.save(path)
    return path


@pytest.mark.parametrize("style", ["grey", "tiny", "faint", "dark box", "white box", "under image"])
def test_text_that_does_not_show_is_dropped(tmp_path, style):
    text = read_pages(_planted(tmp_path / "a.pdf", style))[0].text
    assert "secret" not in text and "Total" in text


@needs_db
def test_an_annotation_or_a_picture_is_queued(conn, tmp_path):
    path = pdf(tmp_path / "n.pdf", TEXT)
    with pymupdf.open(path) as doc:
        doc[0].add_freetext_annot((72, 400, 300, 430), "Account No 999")
        doc.saveIncr()
    assert "annotations" in process(conn, path, Says(), MASTER).reasons
    path = pdf(tmp_path / "p.pdf", TEXT.replace("A-1", "A-2"))
    with pymupdf.open(path) as doc:
        image = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 50, 50))
        image.set_rect(image.irect, (0, 0, 0))
        doc.new_page().insert_image((0, 0, 500, 500), pixmap=image)
        doc.saveIncr()
    assert "contains_image" in process(conn, path, Says(number="A-2"), MASTER).reasons  # I2


# C2: the title

@pytest.mark.parametrize("text, kind", [
    ("TAX INVOICE\nAcme", "invoice"), ("TAX INVOICE - ORIGINAL\nAcme", "invoice"),
    ("PURCHASE ORDER\nAcme", "purchase_order"), ("PAYMENT RECEIPT\nAcme", "receipt"),
    ("CREDIT NOTE\nAcme", "credit_note"),
    ("TAX INVOICE CUM RECEIPT\nAcme", "unknown"), ("QUOTATION\nAcme", "unknown"),
    ("PRO FORMA INVOICE\nAcme", "unknown"), ("DELIVERY CHALLAN\nAcme", "unknown"),
    ("Acme Credit Traders\nTAX INVOICE", "unknown"), ("TAX INVOICE\nAcme\nCREDIT NOTE\n", "unknown")])
def test_only_known_titles_are_recognised(text, kind):
    assert document_kind(text) == kind


@needs_db
@pytest.mark.parametrize("title", ["TAX INVOICE CUM RECEIPT", "PAYMENT RECEIPT", "QUOTATION"])
def test_nothing_is_filed_away_unchecked(conn, tmp_path, title):
    outcome = run(conn, tmp_path, TEXT.replace("TAX INVOICE", title))
    assert outcome.decision == "queued" and len(pending_reviews(conn)) == 1


# C3: purchase orders

PO_TEXT = TEXT.replace("TAX INVOICE", "PURCHASE ORDER").replace("A-1", "PO-9")
BILL = TEXT + "\nPO Ref: PO-9"


@needs_db
def test_an_uploaded_order_counts_only_after_someone_else_approves_it(conn, tmp_path):
    order = run(conn, tmp_path, PO_TEXT, Says(number="PO-9"), name="po.pdf", actor="asha")
    assert order.decision == "queued" and purchase_orders(conn) == {}
    assert "po_not_found" in run(conn, tmp_path, BILL, Says(po_number="PO-9"), name="b.pdf").reasons
    with pytest.raises(ValueError):
        decide_review(conn, order.review_id, True, "asha")
    decide_review(conn, order.review_id, True, "ravi")
    assert list(purchase_orders(conn)) == ["PO-9"]


@needs_db
def test_an_order_pays_one_invoice(conn, tmp_path):
    conn.execute("INSERT INTO purchase_orders VALUES ('PO-9', 'Acme', 118.00)")
    assert run(conn, tmp_path, BILL, Says(po_number="PO-9"), name="a.pdf").decision == "approved"
    second = BILL.replace("A-1", "A-2")
    assert "po_already_used" in run(conn, tmp_path, second, Says(number="A-2", po_number="PO-9"),
                                    name="b.pdf").reasons


@needs_db
def test_a_printed_order_number_the_model_misses_is_queued(conn, tmp_path):
    assert "po_unread" in run(conn, tmp_path, BILL, Says()).reasons


# C4: amounts

@needs_db
def test_zero_negative_and_dropped_amounts_are_queued(conn, tmp_path):
    zero = dict.fromkeys(("subtotal", "cgst", "sgst", "igst", "total"), "0.00")
    assert "non_positive_amount" in run(conn, tmp_path, llm=Says(**zero), name="z.pdf").reasons
    minus = Says(subtotal="-100.00", cgst="-9.00", sgst="-9.00", total="-118.00", number="A-3")
    assert "non_positive_amount" in run(conn, tmp_path, TEXT.replace("A-1", "A-3"), minus, "m.pdf").reasons
    dropped = Says(subtotal="118.00", cgst="0.00", sgst="0.00", number="A-4")
    reasons = run(conn, tmp_path, TEXT.replace("A-1", "A-4"), dropped, "d.pdf").reasons
    assert "low_confidence_cgst" in reasons


# I1, I3, I4, I5

def test_a_reused_invoice_number_is_flagged():
    later = invoice(number="a 1", issue_date=date(2026, 3, 2))
    assert "repeated_number" in assess(later, [invoice()], MASTER, {})


def test_another_companys_gstin_is_flagged():
    from finlens.validate.gstin import make_gstin
    other = invoice(vendor_gstin=make_gstin("32", "ZZZZZ9999Z"))
    assert "gstin_mismatch" in assess(other, [], MASTER, {})


@needs_db
@pytest.mark.parametrize("line", ["Pay to 999888777666, IFSC EVIL0000001", "Account No 999888777666"])
def test_a_second_account_on_the_page_is_queued_and_masked(conn, tmp_path, line):
    seen = []

    class Watching(Says):
        def complete(self, system, user, schema):
            seen.append(user)
            return super().complete(system, user, schema)

    assert "other_bank_account" in run(conn, tmp_path, f"{TEXT}\n{line}", Watching()).reasons
    assert "999888777666" not in "".join(seen)


@needs_db
def test_an_unknown_issuer_is_not_renamed_to_a_known_vendor(conn, tmp_path):
    text = TEXT.replace("Acme", "Evil Corp formerly Acme").replace(GSTIN, "32AAAAA0000A1Z5")
    outcome = run(conn, tmp_path, text, Says(vendor="Evil Corp", vendor_gstin="32AAAAA0000A1Z5"))
    assert "unknown_vendor" in outcome.reasons


# I6: rejected invoices

def test_the_usual_amount_comes_from_approved_invoices_only():
    cheap = [invoice(number=f"A-{n}", issue_date=date(2026, 1, n)) for n in range(1, 6)]
    dear = [invoice(number=f"B-{n}", issue_date=date(2026, 2, n), total="5000.00", subtotal="4500.00",
                    cgst="250.00", sgst="250.00") for n in range(1, 8)]
    big = invoice(number="C-1", total="5000.00", subtotal="4500.00", cgst="250.00", sgst="250.00")
    assert "unusual_amount" in assess(big, cheap + dear, MASTER, {}, approved=cheap)


@needs_db
def test_a_rejected_invoice_is_not_in_answers(conn, tmp_path):
    outcome = run(conn, tmp_path, TEXT.replace("2026-03-08", "2026-02-01"), Says(due_date="2026-02-01"),
                  actor="asha")
    grant(conn, "hard_test")
    query = "SELECT total AS answer FROM invoices"
    with connect_readonly(URL, "hard_test") as readonly:
        assert len(run_select(readonly, query)) == 1  # waiting is still a fact
        decide_review(conn, outcome.review_id, False, "ravi")
        assert run_select(readonly, query) == []
    assert len(history(conn)) == 1  # but a later copy still has something to match


# I7: audit

@needs_db
def test_the_uploader_is_recorded_and_a_failure_leaves_a_trace(conn, tmp_path):
    class Broken(Says):
        def complete(self, *args):
            raise TimeoutError("slow")

    with pytest.raises(TimeoutError):
        run(conn, tmp_path, llm=Broken(), actor="asha")
    events = conn.execute("SELECT actor, event FROM audit_log ORDER BY id").fetchall()
    assert events == [("asha", "received"), ("asha", "failed")]


@needs_db
def test_every_arrival_has_a_receipt_and_names_are_masked(conn, tmp_path):
    for _ in range(2):
        run(conn, tmp_path, filename="Ravi 9876543210.pdf")
    names = [n for (n,) in conn.execute("SELECT filename FROM receipts")]
    assert len(names) == 2 and not any("9876543210" in n for n in names)
    assert "9876543210" not in str(conn.execute("SELECT detail FROM audit_log").fetchall())


# I8: spend cap

def test_parallel_calls_cannot_pass_the_cap_together(tmp_path):
    class Paid:
        model = "claude-haiku-5-5"

        def complete(self, *args):
            time.sleep(0.05)
            return Reply("{}", 1_000_000, 0, 0.1)

    llm, ran = TracedLLM(Paid(), tmp_path / "t.jsonl", daily_cap_usd=0.01), []

    def call():
        try:
            llm.complete("s" * 100_000, "u", {})
            ran.append(1)
        except CapReached:
            pass

    threads = [threading.Thread(target=call) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(ran) <= 1


# I10: memory

def test_an_enormous_page_is_not_rendered(tmp_path):
    path = tmp_path / "big.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=14400, height=14400)
        doc.save(path)
    with pytest.raises(NoTextError):
        RapidOCREngine().read(path)

