"""Masked page text and its embedding, in the `pages` table."""
from psycopg import Connection

from finlens.index.search import PageRow
from finlens.protect.masking import mask


def embed_pages(texts: list[str], embedder) -> list[tuple[str, list[float]]]:
    """One chunk per page. Personal details are masked before anything sees the text."""
    if not texts:
        return []
    masked = [mask(text).text for text in texts]
    return list(zip(masked, embedder.embed([f"search_document: {text}" for text in masked])))


def add_pages(conn: Connection, document_id: int, texts: list[str], embedder) -> None:
    store_pages(conn, document_id, embed_pages(texts, embedder))


def store_pages(conn: Connection, document_id: int, chunks: list) -> None:
    with conn.transaction():
        for page, (text, vector) in enumerate(chunks, 1):
            conn.execute(
                "INSERT INTO pages (document_id, page, text, embedding) VALUES (%s, %s, %s, %s::vector) "
                "ON CONFLICT (document_id, page) DO UPDATE SET text = excluded.text, "
                "embedding = excluded.embedding",
                (document_id, page, text, str(list(vector))))


def load_pages(conn: Connection) -> list[PageRow]:
    found = conn.execute("SELECT id, document_id, page, text, embedding::real[] FROM pages ORDER BY id")
    return [PageRow(*row) for row in found]


def known_vendor(text: str, vendors: list[str]) -> str | None:
    """The one known vendor named in the text, if there is exactly one."""
    text = " ".join(text.split()).casefold()
    printed = [v for v in vendors if v.casefold() in text]
    return printed[0] if len(printed) == 1 else None


def correct_vendor(conn: Connection, document_id: int, vendors: list[str]) -> None:
    """SQL filters on the stored vendor. When extraction stored something that is no known vendor (a title,
    say) and exactly one known name is on the pages, use that name."""
    found = conn.execute("SELECT text FROM pages WHERE document_id = %s ORDER BY page", (document_id,))
    text = " ".join(t for (t,) in found)
    if vendor := known_vendor(text, vendors):
        conn.execute("UPDATE invoices SET vendor = %s WHERE document_id = %s AND NOT vendor = ANY(%s)",
                     (vendor, document_id, vendors))
