"""Checks every query before it runs, so the assistant can only read.

Three layers:
1. Parse with DuckDB and accept exactly one SELECT statement.
2. Walk DuckDB's own parse tree and reject any table that is not in the semantic
   layer, any system catalog, and any function that can reach files or settings.
3. Run it on a read-only connection with external access switched off, and cap
   the rows returned.
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path

import duckdb

from agent.semantic import allowed_tables

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "warehouse.duckdb"
MAX_ROWS = 200
BLOCKED_FUNCTIONS = re.compile(
    r"\b(read_csv\w*|read_parquet|read_json\w*|read_text|read_blob|parquet_scan|"
    r"csv_scan|glob|sniff_csv|query_table|query)\s*\(", re.IGNORECASE)


SAFE_TABLE_FUNCTIONS = {"range", "generate_series", "unnest"}
BLOCKED_SCALAR_PREFIXES = ("duckdb_", "current_setting", "pragma_", "read_", "getvariable")


class UnsafeQuery(ValueError):
    """The query was refused before it ran."""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool


def connect(path: Path = DB_PATH) -> duckdb.DuckDBPyConnection:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run: python data/generate_data.py")
    return duckdb.connect(str(path), read_only=True,
                          config={"enable_external_access": False})


def check(sql: str, con: duckdb.DuckDBPyConnection) -> str:
    """Return the cleaned statement or raise UnsafeQuery."""
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise UnsafeQuery("The query is empty.")
    try:
        statements = duckdb.extract_statements(sql)
    except duckdb.Error as e:
        raise UnsafeQuery(f"The query does not parse: {e}") from None
    if len(statements) != 1:
        raise UnsafeQuery("Send exactly one statement.")
    if statements[0].type != duckdb.StatementType.SELECT:
        raise UnsafeQuery(f"Only SELECT is allowed, got {statements[0].type.name}.")
    if BLOCKED_FUNCTIONS.search(sql):
        raise UnsafeQuery("Functions that read files or other queries are not allowed.")
    tree = json.loads(con.execute("SELECT json_serialize_sql(?)", [sql]).fetchone()[0])
    if tree.get("error"):
        raise UnsafeQuery(f"The query does not parse: {tree.get('error_message')}")
    refs = _references(tree)
    allowed = allowed_tables() | refs["ctes"]
    bad_tables = sorted({f"{s}.{t}" if s else t for s, t in refs["tables"]
                         if s not in ("", "main") or t not in allowed})
    if bad_tables:
        raise UnsafeQuery(f"Unknown or blocked tables: {', '.join(bad_tables)}. "
                          f"Use only: {', '.join(sorted(allowed_tables()))}.")
    bad_functions = sorted({f for f in refs["table_functions"] if f not in SAFE_TABLE_FUNCTIONS}
                           | {f for f in refs["functions"] if f.startswith(BLOCKED_SCALAR_PREFIXES)})
    if bad_functions:
        raise UnsafeQuery(f"Blocked functions: {', '.join(bad_functions)}.")
    return sql


def _references(tree) -> dict[str, set]:
    """Collect every table, CTE and function the parse tree mentions."""
    out = {"tables": set(), "ctes": set(), "table_functions": set(), "functions": set()}

    def walk(node):
        if isinstance(node, dict):
            kind = node.get("type")
            if kind == "BASE_TABLE":
                out["tables"].add((node.get("schema_name") or "", node["table_name"].lower()))
            elif kind == "TABLE_FUNCTION":
                out["table_functions"].add(node["function"]["function_name"].lower())
            if node.get("class") == "FUNCTION" and "function_name" in node:
                out["functions"].add(node["function_name"].lower())
            for entry in (node.get("cte_map") or {}).get("map", []):
                out["ctes"].add(entry["key"].lower())
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(tree)
    return out


def run(sql: str, con: duckdb.DuckDBPyConnection | None = None,
        max_rows: int = MAX_ROWS) -> QueryResult:
    con = con or connect()
    sql = check(sql, con)
    cur = con.execute(f"SELECT * FROM ({sql}) AS q LIMIT {max_rows + 1}")
    rows = cur.fetchall()
    cols = [d[0] for d in cur.description]
    return QueryResult(cols, rows[:max_rows], len(rows) > max_rows)
