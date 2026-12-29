"""Masked page text and its embedding, in the `pages` table."""
from psycopg import Connection

from finlens.index.search import PageRow
from finlens.protect.masking import mask


def add_pages(conn: Connection, document_id: int, texts: list[str], embedder) -> None:
    """One chunk per page. Personal details are masked before anything sees the text."""
    masked = [mask(text).text for text in texts]
    vectors = embedder.embed([f"search_document: {text}" for text in masked])
    with conn.transaction():
        for page, (text, vector) in enumerate(zip(masked, vectors), 1):
            conn.execute(
                "INSERT INTO pages (document_id, page, text, embedding) VALUES (%s, %s, %s, %s::vector) "
                "ON CONFLICT (document_id, page) DO UPDATE SET text = excluded.text, "
                "embedding = excluded.embedding",
                (document_id, page, text, str(list(vector))))


def load_pages(conn: Connection) -> list[PageRow]:
    found = conn.execute("SELECT id, document_id, page, text, embedding::real[] FROM pages ORDER BY id")
    return [PageRow(*row) for row in found]
