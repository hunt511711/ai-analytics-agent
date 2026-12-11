import duckdb
import pytest

from agent import sql_guard

BLOCKED = [
    "DROP TABLE dim_dc",
    "DELETE FROM fact_labor",
    "UPDATE dim_item SET unit_cost = 0",
    "INSERT INTO dim_dc VALUES ('DC07', 'X', 'Y')",
    "CREATE TABLE x AS SELECT 1",
    "SELECT 1; SELECT 2",
    "COPY dim_dc TO 'out.csv'",
    "ATTACH 'other.duckdb'",
    "PRAGMA database_list",
    "SELECT * FROM read_parquet('data/raw/dim_dc.parquet')",
    "SELECT * FROM 'data/raw/dim_dc.parquet'",
    "SELECT * FROM read_csv_auto('/etc/passwd')",
    "SELECT * FROM duckdb_settings()",
    "SELECT * FROM duckdb_tables()",
    "SELECT * FROM information_schema.tables",
    "SELECT current_setting('threads')",
    "SELECT * FROM secret_table",
    "",
]

ALLOWED = [
    "SELECT dc_id, SUM(units_shipped) FROM fact_shipments GROUP BY 1",
    "WITH x AS (SELECT * FROM dim_dc) SELECT * FROM x",
    "SELECT * FROM fact_labor WHERE dc_id IN (SELECT dc_id FROM dim_dc WHERE region = 'West')",
    "SELECT r.range, d.dc_id FROM range(3) r, dim_dc d",
    "select * from main.dim_week;",
]


@pytest.fixture(scope="module")
def con():
    return sql_guard.connect()


@pytest.mark.parametrize("sql", BLOCKED)
def test_blocked(con, sql):
    with pytest.raises(sql_guard.UnsafeQuery):
        sql_guard.check(sql, con)


@pytest.mark.parametrize("sql", ALLOWED)
def test_allowed(con, sql):
    assert sql_guard.run(sql, con).columns


def test_row_cap(con):
    result = sql_guard.run("SELECT * FROM fact_shipments", con, max_rows=10)
    assert len(result.rows) == 10 and result.truncated


def test_connection_is_read_only_even_without_the_guard(con):
    with pytest.raises(duckdb.Error):
        con.execute("CREATE TABLE x (a INTEGER)")


def test_connection_cannot_read_files_even_without_the_guard(con):
    with pytest.raises(duckdb.Error):
        con.execute("SELECT * FROM read_parquet('data/raw/dim_dc.parquet')").fetchall()
