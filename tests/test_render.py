import pymupdf
import pytest

from gen.documents import build_clean
from gen.render import INVOICE_TEMPLATES, amount_text, render, scan


@pytest.fixture(scope="module")
def docs():
    return build_clean(7)


def text_of(path):
    with pymupdf.open(path) as pdf:
        return "\n".join(page.get_text() for page in pdf)


@pytest.mark.parametrize("template", INVOICE_TEMPLATES + ("PO1", "PO2", "CN1", "CN2", "RC1", "RC2"))
def test_every_template_prints_number_total_and_pii(docs, tmp_path, template):
    doc = next(d for d in docs if d["template"] == template)
    render(doc, tmp_path / "a.pdf")
    text = text_of(tmp_path / "a.pdf")
    assert doc["number"] in text
    assert amount_text(doc["currency"], doc["total"]) in text
    assert doc["vendor_gstin"] in text
    for entry in doc["pii"]:
        assert entry["value"] in text, entry["type"]


def test_long_invoice_has_two_pages_and_all_items_once(docs, tmp_path):
    for template in ("T5", "T6"):
        doc = next(d for d in docs if d["template"] == template and len(d["items"]) == 40)
        assert render(doc, tmp_path / "a.pdf") == 2
        lines = text_of(tmp_path / "a.pdf").splitlines()
        for item in doc["items"]:
            assert lines.count(item["item"]) == 1, item["item"]


def test_scan_has_no_text_layer(docs, tmp_path):
    path = tmp_path / "a.pdf"
    pages = render(docs[0], path)
    scan(path, seed=1)
    with pymupdf.open(path) as pdf:
        assert pdf.page_count == pages
        assert not pdf[0].get_text().strip()
        assert pdf[0].get_images()


def test_nothing_runs_off_the_page(docs, tmp_path):
    """Every template with every vendor it is used for."""
    pairs = {(d["template"], d["vendor"]): d for d in docs}
    for key, doc in pairs.items():
        render(doc, tmp_path / "a.pdf")
        text = text_of(tmp_path / "a.pdf")
        assert doc["vendor_email"] in text, key
        assert doc["vendor"] in text, key


def test_scanning_the_same_file_twice_gives_identical_bytes(docs, tmp_path):
    for name in ("a.pdf", "b.pdf"):
        render(docs[0], tmp_path / name)
        scan(tmp_path / name, seed=1)
    assert (tmp_path / "a.pdf").read_bytes() == (tmp_path / "b.pdf").read_bytes()


def test_each_item_is_recorded_on_the_page_that_prints_it(docs, tmp_path):
    doc = dict(next(d for d in docs if d["template"] == "T6" and len(d["items"]) == 40))
    render(doc, tmp_path / "a.pdf")
    assert len(doc["item_pages"]) == 40
    with pymupdf.open(tmp_path / "a.pdf") as pdf:
        pages = [page.get_text().splitlines() for page in pdf]
    for item, page in zip(doc["items"], doc["item_pages"]):
        assert item["item"] in pages[page - 1], item["item"]
