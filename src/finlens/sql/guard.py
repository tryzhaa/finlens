"""Check a model-written query before it runs. The database role is the second, independent lock."""
import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

_TABLES = {"documents", "receipts", "invoices"}
_HIDDEN_COLUMNS = {"bank_account"}
_WRITES = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter, exp.Command,
           exp.Into, exp.Lock)
# Connectors (AND, OR), CASE and CAST count as functions to the parser.
_FUNCTIONS = (exp.Connector, exp.Case, exp.If, exp.Cast, exp.Exists, exp.Sum, exp.Count, exp.Min, exp.Max,
              exp.Avg, exp.Coalesce, exp.ArrayAgg, exp.Array, exp.Round, exp.Abs, exp.Extract,
              exp.TimestampTrunc, exp.DateTrunc, exp.TimeToStr, exp.ToChar, exp.Lower, exp.Upper,
              exp.RowNumber, exp.Rank)


class Refused(Exception):
    pass


def check_select(query: str) -> str:
    """The query unchanged if it is one harmless SELECT, else Refused."""
    try:
        statements = sqlglot.parse(query, read="postgres")
    except SqlglotError as problem:
        raise Refused(f"cannot parse: {str(problem)[:200]}") from None
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise Refused("only a single SELECT is allowed")
    tree = statements[0]
    local = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    aliases = local | {t.alias_or_name.lower() for t in tree.find_all(exp.Table)}
    for node in tree.walk():
        if isinstance(node, _WRITES):
            raise Refused("the query may only read")
        if isinstance(node, exp.Star) and not isinstance(node.parent, exp.Count):
            raise Refused("name the columns; * is not allowed")
        if isinstance(node, exp.Table) and (node.db or node.catalog or node.name.lower() not in _TABLES | local):
            raise Refused(f"table not allowed: {node.sql()}")
        if isinstance(node, exp.Column):
            name = node.name.lower()
            # A bare table name used as a column means the whole row, hidden columns included.
            if name in _HIDDEN_COLUMNS or (not node.table and name in aliases | _TABLES):
                raise Refused(f"column not allowed: {name}")
        if isinstance(node, exp.Func) and not isinstance(node, _FUNCTIONS):
            raise Refused(f"function not allowed: {node.sql()[:80]}")
    return query
