"""Expected answers computed in pandas from the Parquet files, without any SQL."""
from pathlib import Path

import pandas as pd

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"


def _load():
    t = {n: pd.read_parquet(RAW / f"{n}.parquet") for n in
         ["dim_dc", "dim_week", "dim_item", "fact_shipments", "fact_labor"]}
    ship = (t["fact_shipments"].merge(t["dim_week"], on="week_start")
            .merge(t["dim_dc"], on="dc_id").merge(t["dim_item"], on="item_id"))
    lab = t["fact_labor"].merge(t["dim_week"], on="week_start").merge(t["dim_dc"], on="dc_id")
    lines = (t["fact_shipments"].groupby(["dc_id", "week_start"], as_index=False)
             .order_lines.sum())
    lph = lab.merge(lines, on=["dc_id", "week_start"])
    return ship, lab, lph


SHIP, LAB, LPH = _load()


def _filter(df: pd.DataFrame, filters: dict) -> pd.DataFrame:
    for key, value in (filters or {}).items():
        if key == "week_num":
            df = df[df.week_num.between(value[0], value[1])]
        elif isinstance(value, list):
            df = df[df[key].isin(value)]
        else:
            df = df[df[key] == value]
    return df


def _metric(df: pd.DataFrame, metric: str) -> float:
    if metric == "fill_rate":
        return df.units_shipped.sum() / df.units_ordered.sum()
    if metric == "units_shipped":
        return float(df.units_shipped.sum())
    if metric == "units_short":
        return float((df.units_ordered - df.units_shipped).sum())
    if metric == "cost_shipped":
        return float((df.units_shipped * df.unit_cost).sum())
    if metric == "order_lines":
        return float(df.order_lines.sum())
    if metric == "labor_hours":
        return float(df.labor_hours.sum())
    if metric == "overtime_pct":
        return df.overtime_hours.sum() / df.labor_hours.sum()
    if metric == "lines_per_hour":
        return df.order_lines.sum() / df.labor_hours.sum()
    raise KeyError(metric)


def expected(spec: dict):
    """Return a float, or a dict of group -> float, or None for unanswerable."""
    if spec.get("unanswerable"):
        return None
    metric = spec["metric"]
    base = LPH if metric == "lines_per_hour" else LAB if metric in ("labor_hours", "overtime_pct") else SHIP
    df = _filter(base, spec.get("filters"))
    by = spec.get("by")
    if not by:
        return _metric(df, metric)
    values = {k: _metric(g, metric) for k, g in df.groupby(by)}
    if spec.get("top"):
        ordered = sorted(values.items(), key=lambda kv: kv[1], reverse=not spec.get("ascending"))
        values = dict(ordered[: spec["top"]])
    return values
