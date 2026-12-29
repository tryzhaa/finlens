"""What has been received before, what is waiting for a person, and the record of who did what."""
from decimal import Decimal

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from finlens.extract.schema import InvoiceFields


def history(conn: Connection, approved_only: bool = False) -> list[InvoiceFields]:
    """One entry per arrival, so a file received twice counts twice. Read it before saving the next one.
    With `approved_only`, one per approved file: sending it again approves nothing more."""
    columns = ", ".join(f"i.{name}" for name in InvoiceFields.model_fields)
    query = (f"SELECT {columns} FROM invoices i WHERE i.status = 'approved' ORDER BY i.document_id"
             if approved_only else
             f"SELECT {columns} FROM receipts r JOIN invoices i USING (document_id) ORDER BY r.received_at, r.id")
    with conn.cursor(row_factory=dict_row) as cursor:
        rows = cursor.execute(query).fetchall()
    # Built without validation: these values were validated when they were saved.
    return [InvoiceFields.model_construct(**row) for row in rows]


def used_orders(conn: Connection) -> set[str]:
    found = conn.execute("SELECT po_number FROM invoices WHERE po_number IS NOT NULL AND status <> 'rejected'")
    return {number for (number,) in found}


def save_purchase_order(conn: Connection, number: str, vendor: str, total: Decimal) -> bool:
    """False when there is already an order with this number; it is left as it is."""
    with conn.transaction():
        return conn.execute("INSERT INTO purchase_orders VALUES (%s, %s, %s) ON CONFLICT (number) DO NOTHING",
                            (number, vendor, total)).rowcount == 1


def purchase_orders(conn: Connection) -> dict:
    found = conn.execute("SELECT number, vendor, total FROM purchase_orders")
    return {number: {"vendor": vendor, "total": total} for number, vendor, total in found}


def audit(conn: Connection, event: str, file_hash: str | None, detail: dict, actor: str = "system") -> None:
    with conn.transaction():
        conn.execute("INSERT INTO audit_log (actor, event, file_hash, detail) VALUES (%s, %s, %s, %s)",
                     (actor, event, file_hash, Jsonb(detail)))


def open_review(conn: Connection, file_hash: str, filename: str, reasons: list[str],
                uploader: str = "system", payload: dict | None = None) -> int:
    with conn.transaction():
        return conn.execute(
            "INSERT INTO reviews (file_hash, filename, reasons, uploader, payload) VALUES (%s, %s, %s, %s, %s) "
            "RETURNING id", (file_hash, filename, reasons, uploader, payload and Jsonb(payload))).fetchone()[0]


def pending_reviews(conn: Connection) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cursor:
        return cursor.execute("SELECT id, file_hash, filename, reasons, uploader, payload FROM reviews "
                              "WHERE status = 'pending' ORDER BY id").fetchall()


def decide_review(conn: Connection, review_id: int, approve: bool, reviewer: str) -> None:
    """Nobody decides on their own upload. Approving a purchase order is what makes it usable."""
    if not reviewer.strip():
        raise ValueError("a decision needs a reviewer's name")
    status = "approved" if approve else "rejected"
    with conn.transaction():
        row = conn.execute("SELECT file_hash, uploader, payload FROM reviews "
                           "WHERE id = %s AND status = 'pending' FOR UPDATE", (review_id,)).fetchone()
        if not row:
            raise ValueError(f"review {review_id} is not waiting for a decision")
        file_hash, uploader, order = row
        if reviewer == uploader != "system":
            raise ValueError("someone else has to decide on your own upload")
        if approve and order and not save_purchase_order(conn, order["number"], order["vendor"],
                                                        Decimal(order["total"])):
            raise ValueError(f"there is already a purchase order {order['number']}")
        conn.execute("UPDATE reviews SET status = %s, reviewer = %s, decided_at = now() WHERE id = %s",
                     (status, reviewer, review_id))
        # Rejecting a second copy of a file leaves an approved original as it is.
        conn.execute("UPDATE invoices i SET status = %s FROM documents d WHERE d.id = i.document_id "
                     "AND d.file_hash = %s AND i.status <> 'approved'", (status, file_hash))
        audit(conn, f"review_{status}", file_hash, {"review": review_id}, actor=reviewer)
