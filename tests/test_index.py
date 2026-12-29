import os

import psycopg
import pytest

from finlens.extract.llm import CacheMiss
from finlens.index.embed import CachedEmbedder
from finlens.index.search import PageRow, rank, rrf
from finlens.index.store import add_pages, load_pages
from finlens.store.db import init, save

URL = os.environ.get("TEST_DATABASE_URL")


class FakeEmbedder:
    """Each text's vector is chosen by a word in it."""
    model = "fake"

    def __init__(self):
        self.seen = []

    def embed(self, texts):
        self.seen += texts
        return [[float("cloud" in t.lower()), float("chair" in t.lower()), 0.5] + [0.0] * 765 for t in texts]


def rows(*texts):
    vectors = FakeEmbedder().embed(list(texts))
    return [PageRow(n, n, 1, t, v) for n, (t, v) in enumerate(zip(texts, vectors), 1)]


def test_rrf_adds_reciprocal_ranks():
    tie = dict(rrf([[1, 2], [2, 1]]))
    assert tie[1] == tie[2] == pytest.approx(1 / 61 + 1 / 62)
    assert [i for i, _ in rrf([[1, 2], [2, 1]])] == [1, 2]
    out = rrf([[1, 2], [1, 3]])
    assert out[0] == (1, pytest.approx(2 / 61)) and [i for i, _ in out] == [1, 2, 3]


def test_keyword_rank_puts_the_matching_page_first():
    found = rank("cloud HOSTING", rows("Office chair", "Cloud hosting", "Side table"), FakeEmbedder(), "keyword")
    assert found[0].id == 2 and len(found) == 3


def test_vector_rank_orders_by_cosine():
    found = rank("chair", rows("cloud", "nothing", "chair"), FakeEmbedder(), "vector")
    assert [r.id for r in found] == [3, 2, 1]


@pytest.mark.parametrize("method", ["keyword", "vector", "hybrid"])
def test_rank_of_no_rows_is_empty(method):
    assert rank("chair", [], FakeEmbedder(), method) == []


def test_nomic_prefixes_mark_queries():
    embedder = FakeEmbedder()
    rank("chair", rows("chair"), embedder, "vector")
    assert embedder.seen == ["search_query: chair"]


def test_cache_replays_without_the_model(tmp_path):
    first = CachedEmbedder(FakeEmbedder(), tmp_path).embed(["cloud", "chair"])
    replay = CachedEmbedder(FakeEmbedder(), tmp_path, replay_only=True)
    for saved, again in zip(first, replay.embed(["cloud", "chair"])):
        assert again == pytest.approx(saved, abs=1e-6)
    with pytest.raises(CacheMiss):
        replay.embed(["never seen"])
    assert replay.inner.seen == []


@pytest.mark.skipif(not URL, reason="needs TEST_DATABASE_URL")
def test_pages_are_masked_before_storing():
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("CREATE SCHEMA test_index")
        try:
            conn.execute("SET search_path TO test_index, public")
            init(conn)
            document = save(conn, "h", "a.pdf", 1, None, "m", "v1")
            embedder = FakeEmbedder()
            add_pages(conn, document, ["Phone: +91 90000 00001\nCloud hosting"], embedder)
            add_pages(conn, document, ["Phone: +91 90000 00001\nCloud hosting"], embedder)
            [row] = load_pages(conn)
            assert (row.document_id, row.page) == (document, 1)
            assert "<PHONE_1>" in row.text and "90000" not in row.text
            assert all("90000" not in t for t in embedder.seen)
            assert embedder.seen[0].startswith("search_document: ")
            assert row.embedding[:3] == pytest.approx([1.0, 0.0, 0.5])
        finally:
            conn.execute("DROP SCHEMA test_index CASCADE")
