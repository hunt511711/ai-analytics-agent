"""Build the DuckDB file from the seeded generator if it isn't there yet."""
import subprocess
import sys
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "data" / "warehouse.duckdb"
if not DB.exists():
    subprocess.run([sys.executable, str(DB.parent / "generate_data.py")], check=True)
