"""Run a checked query as the restricted role, and log it."""
import json
import os
from pathlib import Path

import psycopg
from psycopg import Connection, sql
from psycopg.rows import dict_row

from finlens.sql.guard import check_select

_ROLE = Path(__file__).with_name("role.sql")


def _password() -> str:
    """The restricted role's password. Set FINLENS_ASK_PASSWORD anywhere but your own machine."""
    return os.environ.get("FINLENS_ASK_PASSWORD", "finlens_ask")


def grant(conn: Connection, schema: str) -> None:
    """Create the role if needed and let it read the invoice tables of one schema."""
    conn.execute(_ROLE.read_text())
    conn.execute(sql.SQL("ALTER ROLE finlens_ask PASSWORD {}").format(sql.Literal(_password())))
    columns = [name for (name,) in conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = %s "
        "AND table_name = 'invoices' AND column_name <> 'bank_account' ORDER BY ordinal_position", (schema,))]
    role, space = sql.Identifier("finlens_ask"), sql.Identifier(schema)
    conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(space, role))
    conn.execute(sql.SQL("GRANT SELECT ON {s}.documents, {s}.receipts TO {r}").format(s=space, r=role))
    conn.execute(sql.SQL("GRANT SELECT ({}) ON {}.invoices TO {}").format(
        sql.SQL(", ").join(map(sql.Identifier, columns)), space, role))
    # The role sees no rejected invoice, whatever query it is given.
    table = sql.SQL("{}.invoices").format(space)
    conn.execute(sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(table))
    conn.execute(sql.SQL("DROP POLICY IF EXISTS not_rejected ON {}").format(table))
    conn.execute(sql.SQL("CREATE POLICY not_rejected ON {} FOR SELECT TO {} USING (status <> 'rejected')")
                 .format(table, role))
    # Nor the files and arrivals behind one.
    for name, column in (("documents", "id"), ("receipts", "document_id")):
        other = sql.SQL("{}.{}").format(space, sql.Identifier(name))
        conn.execute(sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(other))
        conn.execute(sql.SQL("DROP POLICY IF EXISTS not_rejected ON {}").format(other))
        conn.execute(sql.SQL("CREATE POLICY not_rejected ON {} FOR SELECT TO {} USING ({} IN "
                             "(SELECT document_id FROM {}))").format(other, role, sql.Identifier(column), table))
    conn.commit()


def connect_readonly(url: str, schema: str) -> Connection:
    """Log in as the role itself. SET ROLE could be undone by a query."""
    conn = psycopg.connect(url, user="finlens_ask", password=_password(), autocommit=True)
    conn.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
    return conn


def run_select(conn: Connection, query: str, log: Path | None = None) -> list[dict]:
    entry = {"query": query}
    try:
        with conn.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute(check_select(query)).fetchall()
        entry["rows"] = len(rows)
        return rows
    except Exception as problem:
        entry["error"] = str(problem)[:300]
        raise
    finally:
        if log:
            with Path(log).open("a") as out:
                out.write(json.dumps(entry) + "\n")
