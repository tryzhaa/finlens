"""Postgres storage. Content is identified by its hash; every arrival of it is also recorded."""
from pathlib import Path

from psycopg import Connection, sql

from finlens.extract.schema import InvoiceFields

_SCHEMA = Path(__file__).with_name("schema.sql")


def init(conn: Connection) -> None:
    conn.execute(_SCHEMA.read_text())
    conn.commit()


def save(conn: Connection, file_hash: str, filename: str, pages: int, fields: InvoiceFields | None,
         model: str, prompt_version: str, received_at: str | None = None, vault: dict | None = None, status: str = "approved",
         every_arrival: bool = False) -> int:
    """Record the arrival, and keep the newest successful extraction of this content."""
    with conn.transaction():
        # A success replaces anything. A failure only replaces an earlier failure.
        conn.execute(
            "INSERT INTO documents AS d (file_hash, pages, status, model, prompt_version) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (file_hash) DO UPDATE SET "
            "status = excluded.status, model = excluded.model, prompt_version = excluded.prompt_version "
            "WHERE excluded.status = 'extracted' OR d.status = 'failed'",
            (file_hash, pages, "extracted" if fields else "failed", model, prompt_version))
        document_id = conn.execute("SELECT id FROM documents WHERE file_hash = %s", (file_hash,)).fetchone()[0]
        conn.execute(
            "INSERT INTO receipts (document_id, filename, received_at) "
            "SELECT %(id)s, %(name)s, coalesce(%(at)s::timestamptz, now()) WHERE %(every)s OR NOT EXISTS "
            "(SELECT 1 FROM receipts WHERE document_id = %(id)s AND filename = %(name)s)",
            {"id": document_id, "name": filename, "at": received_at, "every": every_arrival})
        for token, (kind, value) in (vault or {}).items():
            conn.execute(
                "INSERT INTO pii (document_id, token, kind, value) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (document_id, token) DO UPDATE SET kind = excluded.kind, value = excluded.value",
                (document_id, token, kind, value))
        old = conn.execute("SELECT status FROM invoices WHERE document_id = %s", (document_id,)).fetchone()
        old = old and old[0]
        # A copy arriving later changes neither what was approved nor a person's decision.
        if fields and not (every_arrival and old == "approved"):
            values = {"document_id": document_id, **fields.model_dump(),
                      "status": old if old in ("approved", "rejected") else status}
            conn.execute("DELETE FROM invoices WHERE document_id = %s", (document_id,))
            conn.execute(
                sql.SQL("INSERT INTO invoices ({}) VALUES ({})").format(
                    sql.SQL(", ").join(map(sql.Identifier, values)),
                    sql.SQL(", ").join([sql.Placeholder()] * len(values))),
                list(values.values()))
        return document_id
