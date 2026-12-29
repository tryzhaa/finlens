import pymupdf
import pytest

from finlens.extract.llm import CacheMiss
from finlens.ingest.ocr import CachedOCR, tidy
from finlens.ingest.pdf import NoTextError, Page, read_document
from finlens.protect.masking import mask


@pytest.mark.parametrize("read, tidied", [
    ("Dated:Jan 08，2026", "Dated: Jan 08, 2026"),
    ("Subtotal INR8,100.00", "Subtotal INR 8,100.00"),
    ("CGST9% INR1,00,000.00", "CGST 9% INR 1,00,000.00"),
    ("BankA/c:000111165431", "Bank A/c: 000111165431"),
    ("Phone:+91 9000000502", "Phone: +91 9000000502")])
def test_tidy(read, tidied):
    assert tidy(read) == tidied


def test_a_tidied_account_is_masked():
    assert "000111165431" not in mask(tidy("BankA/c:000111165431 IFSC:ZZZZ0000002")).text


class Fake:
    calls = 0

    def read(self, path):
        self.calls += 1
        return ["TAX INVOICE\nTotal INR 1.00"]


def blank(path):
    with pymupdf.open() as doc:
        doc.new_page()
        doc.save(path)
    return path


def test_a_scan_is_read_by_ocr_only_when_given(tmp_path):
    path = blank(tmp_path / "s.pdf")
    with pytest.raises(NoTextError):
        read_document(path)
    assert read_document(path, Fake()) == [Page(1, "TAX INVOICE\nTotal INR 1.00")]


def test_ocr_is_saved_and_replayed(tmp_path):
    path, engine = blank(tmp_path / "s.pdf"), Fake()
    first = CachedOCR(engine, tmp_path / "cache").read(path)
    assert CachedOCR(engine, tmp_path / "cache", replay_only=True).read(path) == first and engine.calls == 1
    with pytest.raises(CacheMiss):
        CachedOCR(engine, tmp_path / "other", replay_only=True).read(path)
