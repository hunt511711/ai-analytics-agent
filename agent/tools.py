"""The two tools the model can call, and the code that runs them."""
from dataclasses import dataclass, field

import duckdb

from agent import semantic, sql_guard

TOOLS = [
    {
        "name": "run_sql",
        "description": (
            "Run one read-only DuckDB SELECT against the warehouse tables described in the "
            "system prompt and get back up to 50 rows as a table. Use the metric formulas "
            "from the semantic layer exactly. If the query is refused or fails, the error "
            "says why; fix the query and try again."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "sql": {"type": "string", "description": "One SELECT statement."},
                "purpose": {"type": "string",
                            "description": "One line on what this query answers."},
            },
            "required": ["sql", "purpose"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_values",
        "description": (
            "List the distinct values of one text column, for example dim_item.category, "
            "so filters use the exact spelling stored in the data."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "table": {"type": "string"},
                "column": {"type": "string"},
            },
            "required": ["table", "column"],
            "additionalProperties": False,
        },
    },
]

SHOW_ROWS = 50


@dataclass
class ToolOutcome:
    text: str
    is_error: bool = False
    sql: str | None = None
    result: sql_guard.QueryResult | None = None


@dataclass
class ToolLog:
    calls: list[ToolOutcome] = field(default_factory=list)

    @property
    def last_result(self) -> sql_guard.QueryResult | None:
        for call in reversed(self.calls):
            if call.result is not None:
                return call.result
        return None


def format_table(result: sql_guard.QueryResult, limit: int = SHOW_ROWS) -> str:
    def cell(v):
        if isinstance(v, float):
            return f"{v:.6g}"
        return str(v)
    head = "| " + " | ".join(result.columns) + " |"
    sep = "|" + "---|" * len(result.columns)
    body = ["| " + " | ".join(cell(v) for v in row) + " |" for row in result.rows[:limit]]
    note = []
    if len(result.rows) > limit or result.truncated:
        note.append(f"(showing {min(limit, len(result.rows))} rows; the query returned more)")
    return "\n".join([head, sep, *body, *note]) if result.rows else "(no rows)"


def execute(name: str, args: dict, con: duckdb.DuckDBPyConnection) -> ToolOutcome:
    if name == "run_sql":
        sql = args.get("sql", "")
        try:
            result = sql_guard.run(sql, con)
        except sql_guard.UnsafeQuery as e:
            return ToolOutcome(f"Refused: {e}", is_error=True, sql=sql)
        except duckdb.Error as e:
            return ToolOutcome(f"DuckDB error: {e}", is_error=True, sql=sql)
        return ToolOutcome(format_table(result), sql=sql, result=result)
    if name == "list_values":
        table, column = args.get("table", ""), args.get("column", "")
        tables = semantic.load()["tables"]
        if table not in tables or column not in tables[table]["columns"]:
            return ToolOutcome(f"Unknown column {table}.{column}.", is_error=True)
        rows = con.execute(f'SELECT DISTINCT "{column}" FROM {table} ORDER BY 1 LIMIT 100').fetchall()
        return ToolOutcome(", ".join(str(r[0]) for r in rows))
    return ToolOutcome(f"Unknown tool {name}.", is_error=True)
