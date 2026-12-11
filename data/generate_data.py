"""Build the synthetic warehouse dataset the assistant answers questions about.

Everything is seeded, so the same command always produces the same numbers.
Output: Parquet files in data/raw/ and a DuckDB file data/warehouse.duckdb.
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

SEED = 4242
ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw"
DB = ROOT / "warehouse.duckdb"

DCS = pd.DataFrame({
    "dc_id": ["DC01", "DC02", "DC03", "DC04", "DC05", "DC06"],
    "dc_name": ["North", "Central", "East", "South", "West", "Mountain"],
    "region": ["Midwest", "Midwest", "Northeast", "South", "West", "West"],
    "base_lines_per_hour": [58.0, 71.0, 64.0, 60.0, 66.0, 55.0],
    "base_fill": [0.975, 0.982, 0.970, 0.978, 0.968, 0.972],
})
CATEGORIES = ["Hardware", "Paint", "Plumbing", "Electrical", "Lawn and Garden",
              "Tools", "Seasonal", "Housewares"]


def build(seed: int = SEED) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)

    # Calendar: 52 weeks starting Monday 2026-01-05.
    week_start = pd.date_range("2026-01-05", periods=52, freq="7D")
    dim_week = pd.DataFrame({
        "week_start": week_start.date,
        "week_num": np.arange(1, 53),
        "month": week_start.month,
        "month_name": week_start.strftime("%b"),
        "quarter": "Q" + ((week_start.month - 1) // 3 + 1).astype(str),
    })

    # Items.
    n_items = 300
    cat = rng.choice(CATEGORIES, size=n_items,
                     p=[.18, .12, .14, .13, .12, .13, .08, .10])
    dim_item = pd.DataFrame({
        "item_id": [f"IT{i:04d}" for i in range(1, n_items + 1)],
        "category": cat,
        "unit_cost": np.round(rng.lognormal(2.3, 0.7, n_items), 2),
    })
    pop = rng.pareto(1.6, n_items) + 0.2          # long tail of demand
    pop = pop / pop.sum()

    # Shipments: one row per DC, week, item with demand that week.
    rows = []
    for d in DCS.itertuples():
        scale = rng.uniform(0.8, 1.25)
        for w in dim_week.itertuples():
            season = 1 + 0.25 * np.sin((w.week_num - 10) / 52 * 2 * np.pi)
            lam = pop * 9000 * scale * season
            ordered = rng.poisson(lam)
            keep = ordered > 0
            fill = np.clip(rng.normal(d.base_fill, 0.03, keep.sum()), 0.55, 1.0)
            # Story 1: DC04 has a stockout problem in weeks 30-34 on Lawn and Garden.
            if d.dc_id == "DC04" and 30 <= w.week_num <= 34:
                lg = dim_item.category.values[keep] == "Lawn and Garden"
                fill[lg] *= 0.62
            shipped = np.floor(ordered[keep] * fill).astype(int)
            lines = np.maximum(1, np.round(ordered[keep] / rng.uniform(2.5, 4.5))).astype(int)
            rows.append(pd.DataFrame({
                "week_start": w.week_start, "dc_id": d.dc_id,
                "item_id": dim_item.item_id.values[keep],
                "units_ordered": ordered[keep], "units_shipped": shipped,
                "order_lines": lines,
            }))
    fact_shipments = pd.concat(rows, ignore_index=True)

    # Labor: hours per DC-week sized from lines picked at a DC-specific rate.
    lw = fact_shipments.groupby(["dc_id", "week_start"], as_index=False).order_lines.sum()
    lw = lw.merge(DCS[["dc_id", "base_lines_per_hour"]], on="dc_id")
    wk = lw.week_start.map(dict(zip(dim_week.week_start, dim_week.week_num)))
    rate = lw.base_lines_per_hour * rng.normal(1, 0.04, len(lw))
    # Story 2: DC06 improves after a slotting project starting week 27.
    rate = np.where((lw.dc_id == "DC06") & (wk >= 27), rate * 1.14, rate)
    fact_labor = pd.DataFrame({
        "week_start": lw.week_start, "dc_id": lw.dc_id,
        "labor_hours": np.round(lw.order_lines / rate, 1),
        "overtime_hours": np.round(np.clip(rng.normal(0.07, 0.03, len(lw)), 0, None)
                                   * lw.order_lines / rate, 1),
    })

    dim_dc = DCS[["dc_id", "dc_name", "region"]].copy()
    return {"dim_dc": dim_dc, "dim_week": dim_week, "dim_item": dim_item,
            "fact_shipments": fact_shipments, "fact_labor": fact_labor}


def main() -> None:
    RAW.mkdir(exist_ok=True)
    tables = build()
    for name, df in tables.items():
        df.to_parquet(RAW / f"{name}.parquet", index=False)
    if DB.exists():
        DB.unlink()
    con = duckdb.connect(str(DB))
    for name in tables:
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM read_parquet('{RAW / name}.parquet')")
    con.close()
    for name, df in tables.items():
        print(f"{name:16s} {len(df):>8,} rows")


if __name__ == "__main__":
    main()
