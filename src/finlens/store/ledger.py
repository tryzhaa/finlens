"""What has been received before, what is waiting for a person, and the record of who did what."""
from decimal import Decimal

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from finlens.extract.schema import InvoiceFields


def history(conn: Connection) -> list[InvoiceFields]:
    """One entry per arrival, so a file received twice counts twice. Read it before saving the next one."""
    columns = ", ".join(f"i.{name}" for name in InvoiceFields.model_fields)
    with conn.cursor(row_factory=dict_row) as cursor:
        rows = cursor.execute(f"SELECT {columns} FROM receipts r JOIN invoices i USING (document_id) "
                              "ORDER BY r.received_at, r.id").fetchall()
    # Built without validation: these values were validated when they were saved.
    return [InvoiceFields.model_construct(**row) for row in rows]


def save_purchase_order(conn: Connection, number: str, vendor: str, total: Decimal) -> None:
    with conn.transaction():
        conn.execute("INSERT INTO purchase_orders VALUES (%s, %s, %s) ON CONFLICT (number) DO NOTHING",
                     (number, vendor, total))


def purchase_orders(conn: Connection) -> dict:
    found = conn.execute("SELECT number, vendor, total FROM purchase_orders")
    return {number: {"vendor": vendor, "total": total} for number, vendor, total in found}


def audit(conn: Connection, event: str, file_hash: str | None, detail: dict, actor: str = "system") -> None:
    with conn.transaction():
        conn.execute("INSERT INTO audit_log (actor, event, file_hash, detail) VALUES (%s, %s, %s, %s)",
                     (actor, event, file_hash, Jsonb(detail)))


def open_review(conn: Connection, file_hash: str, filename: str, reasons: list[str]) -> int:
    with conn.transaction():
        return conn.execute("INSERT INTO reviews (file_hash, filename, reasons) VALUES (%s, %s, %s) "
                            "RETURNING id", (file_hash, filename, reasons)).fetchone()[0]


def pending_reviews(conn: Connection) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cursor:
        return cursor.execute("SELECT id, file_hash, filename, reasons FROM reviews "
                              "WHERE status = 'pending' ORDER BY id").fetchall()


def decide_review(conn: Connection, review_id: int, approve: bool, reviewer: str) -> None:
    if not reviewer.strip():
        raise ValueError("a decision needs a reviewer's name")
    status = "approved" if approve else "rejected"
    with conn.transaction():
        row = conn.execute("UPDATE reviews SET status = %s, reviewer = %s, decided_at = now() "
                           "WHERE id = %s AND status = 'pending' RETURNING file_hash",
                           (status, reviewer, review_id)).fetchone()
        if not row:
            raise ValueError(f"review {review_id} is not waiting for a decision")
        audit(conn, f"review_{status}", row[0], {"review": review_id}, actor=reviewer)
