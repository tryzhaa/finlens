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


def correct_vendor(conn: Connection, document_id: int, vendors: list[str]) -> None:
    """SQL filters on the stored vendor. When extraction stored something that is no known vendor (a title,
    say) and exactly one known name is on the pages, use that name."""
    found = conn.execute("SELECT text FROM pages WHERE document_id = %s ORDER BY page", (document_id,))
    text = " ".join(" ".join(t.split()) for (t,) in found).casefold()
    printed = [v for v in vendors if v.casefold() in text]
    if len(printed) == 1:
        conn.execute("UPDATE invoices SET vendor = %s WHERE document_id = %s AND NOT vendor = ANY(%s)",
                     (printed[0], document_id, vendors))
