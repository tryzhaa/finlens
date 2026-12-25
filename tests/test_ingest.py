import pytest

from finlens.ingest.pdf import NoTextError, read_pages
from gen.documents import build_clean
from gen.render import render, scan


@pytest.fixture(scope="module")
def docs():
    return build_clean(7)


def test_table_rows_stay_on_one_line(docs, tmp_path):
    doc = docs[0]
    render(doc, tmp_path / "a.pdf")
    [page] = read_pages(tmp_path / "a.pdf")
    item = doc["items"][0]
    assert any(item["item"] in line and str(item["qty"]) in line for line in page.text.splitlines())


def test_pages_are_numbered(docs, tmp_path):
    long = next(d for d in docs if len(d["items"]) == 40)
    render(long, tmp_path / "a.pdf")
    assert [p.number for p in read_pages(tmp_path / "a.pdf")] == [1, 2]


def test_scan_is_refused(docs, tmp_path):
    render(docs[0], tmp_path / "a.pdf")
    scan(tmp_path / "a.pdf", seed=1)
    with pytest.raises(NoTextError):
        read_pages(tmp_path / "a.pdf")
