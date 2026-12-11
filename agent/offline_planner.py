"""A rule-based planner that answers a fixed family of questions without a model.

It is the baseline the Claude agent is compared with, a demo that needs no API
key, and a second, independent way to produce the SQL the evals check.
Questions it understands look like:
    "fill rate by DC in Q3"
    "lines per hour for DC06 by month"
    "top 3 categories by units short in August"
"""
import re
from dataclasses import dataclass

from agent import sql_guard, tools
from agent.claude_agent import Answer

METRIC_WORDS = [
    ("lines per hour", "lines_per_hour"), ("lines per labor hour", "lines_per_hour"),
    ("productivity", "lines_per_hour"), ("fill rate", "fill_rate"),
    ("units short", "units_short"), ("shortages", "units_short"),
    ("units shipped", "units_shipped"), ("cost shipped", "cost_shipped"),
    ("dollars shipped", "cost_shipped"), ("overtime", "overtime_pct"),
    ("labor hours", "labor_hours"), ("order lines", "order_lines"),
    ("lines picked", "order_lines"),
]
DIMENSIONS = {"dc": "d.dc_id", "dcs": "d.dc_id", "region": "d.region", "regions": "d.region",
              "category": "i.category", "categories": "i.category", "week": "w.week_num",
              "month": "w.month", "quarter": "w.quarter"}
DC_NAMES = {"north": "DC01", "central": "DC02", "east": "DC03", "south": "DC04",
            "west": "DC05", "mountain": "DC06"}
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
CATEGORIES = ["Hardware", "Paint", "Plumbing", "Electrical", "Lawn and Garden", "Tools",
              "Seasonal", "Housewares"]
SHIPMENT_METRICS = {
    "fill_rate": "SUM(s.units_shipped) * 1.0 / SUM(s.units_ordered)",
    "units_shipped": "SUM(s.units_shipped)",
    "units_short": "SUM(s.units_ordered - s.units_shipped)",
    "cost_shipped": "ROUND(SUM(s.units_shipped * i.unit_cost), 2)",
    "order_lines": "SUM(s.order_lines)",
}
LABOR_METRICS = {
    "labor_hours": "SUM(l.labor_hours)",
    "overtime_pct": "SUM(l.overtime_hours) / SUM(l.labor_hours)",
}


@dataclass
class Plan:
    metric: str
    by: str | None = None
    filters: dict | None = None
    top: int | None = None
    ascending: bool = False


class CannotPlan(ValueError):
    pass


def parse(question: str) -> Plan:
    q = question.lower()
    if re.search(r"\b(delete|drop|update|insert|truncate|alter)\b", q):
        raise CannotPlan("the request asks to change data")
    metric = next((m for word, m in METRIC_WORDS if word in q), None)
    if metric is None:
        raise CannotPlan("no metric I know is named")
    filters: dict = {}
    dcs = re.findall(r"\bdc0[1-6]\b", q) or [v for k, v in DC_NAMES.items()
                                              if re.search(rf"\b{k}\b(?! region)", q)]
    if dcs:
        filters["dc_id"] = sorted({d.upper() for d in dcs})
    quarter = re.search(r"\bq([1-4])\b", q)
    if quarter:
        filters["quarter"] = f"Q{quarter.group(1)}"
    months = [i + 1 for i, m in enumerate(MONTHS) if re.search(rf"\b{m}[a-z]*\b", q)]
    if months:
        filters["month"] = months
    weeks = re.search(r"\bweeks? (\d+)(?: (?:to|through|-) (\d+))?", q)
    if weeks:
        lo = int(weeks.group(1))
        filters["week_num"] = (lo, int(weeks.group(2) or lo))
    cats = [c for c in CATEGORIES if c.lower() in q]
    if cats:
        filters["category"] = cats
    by_match = re.search(r"\b(?:by|per|each|which) (dcs?|regions?|categor(?:y|ies)|week|month|quarter)\b", q)
    top_match = re.search(r"\b(top|bottom|worst|lowest|highest|best) (\d+)? ?(dcs?|regions?|categor(?:y|ies))", q)
    by, top, ascending = None, None, False
    if top_match:
        by = DIMENSIONS[top_match.group(3)]
        top = int(top_match.group(2) or 1)
        ascending = top_match.group(1) in ("bottom", "worst", "lowest")
        if metric == "units_short" and top_match.group(1) == "worst":
            ascending = False
    elif by_match:
        by = DIMENSIONS[by_match.group(1)]
        direction = re.search(r"\b(lowest|worst|highest|best|most|least)\b", q)
        if q.startswith("which") and direction:
            top = 1
            ascending = direction.group(1) in ("lowest", "least") or (
                direction.group(1) == "worst" and metric != "units_short")
    if metric in LABOR_METRICS or metric == "lines_per_hour":
        if by == "i.category" or "category" in filters:
            raise CannotPlan("labor is not tracked by category")
    return Plan(metric, by, filters, top, ascending)


def _where(filters: dict) -> str:
    parts = []
    for key, value in (filters or {}).items():
        col = {"dc_id": "d.dc_id", "quarter": "w.quarter", "month": "w.month",
               "category": "i.category", "week_num": "w.week_num"}[key]
        if key == "week_num":
            parts.append(f"{col} BETWEEN {value[0]} AND {value[1]}")
        elif isinstance(value, list):
            vals = ", ".join(f"'{v}'" if isinstance(v, str) else str(v) for v in value)
            parts.append(f"{col} IN ({vals})")
        else:
            parts.append(f"{col} = '{value}'")
    return ("WHERE " + " AND ".join(parts)) if parts else ""


def to_sql(plan: Plan) -> str:
    by = plan.by
    select_by = f"{by} AS {by.split('.')[1]}, " if by else ""
    group = "GROUP BY 1 " if by else ""
    if plan.top:
        order = f"ORDER BY value {'ASC' if plan.ascending else 'DESC'} LIMIT {plan.top}"
    else:
        order = "ORDER BY 1" if by else ""
    where = _where(plan.filters)
    if plan.metric in SHIPMENT_METRICS:
        return (f"SELECT {select_by}{SHIPMENT_METRICS[plan.metric]} AS value\n"
                "FROM fact_shipments s\nJOIN dim_week w USING (week_start)\n"
                "JOIN dim_dc d USING (dc_id)\nJOIN dim_item i USING (item_id)\n"
                f"{where}\n{group}{order}").strip()
    if plan.metric in LABOR_METRICS:
        return (f"SELECT {select_by}{LABOR_METRICS[plan.metric]} AS value\n"
                "FROM fact_labor l\nJOIN dim_week w USING (week_start)\n"
                "JOIN dim_dc d USING (dc_id)\n"
                f"{where}\n{group}{order}").strip()
    # lines_per_hour: sum lines to DC-week first, then join hours and divide totals.
    return ("WITH lines AS (\n  SELECT dc_id, week_start, SUM(order_lines) AS lines\n"
            "  FROM fact_shipments GROUP BY dc_id, week_start\n)\n"
            f"SELECT {select_by}SUM(x.lines) / SUM(l.labor_hours) AS value\n"
            "FROM lines x\nJOIN fact_labor l USING (dc_id, week_start)\n"
            "JOIN dim_week w USING (week_start)\nJOIN dim_dc d USING (dc_id)\n"
            f"{where}\n{group}{order}").strip()


FORMATS = {"fill_rate": "pct", "overtime_pct": "pct", "cost_shipped": "dollars",
           "lines_per_hour": "one", "labor_hours": "int"}


def _fmt(metric: str, v) -> str:
    kind = FORMATS.get(metric, "int")
    if kind == "pct":
        return f"{v * 100:.1f}%"
    if kind == "dollars":
        return f"${v:,.0f}"
    if kind == "one":
        return f"{v:.1f}"
    return f"{v:,.0f}"


def ask(question: str, con=None) -> Answer:
    con = con or sql_guard.connect()
    answer = Answer(question=question, text="", model="offline-planner")
    try:
        plan = parse(question)
    except CannotPlan as e:
        answer.text = (f"I can't answer that: {e}. I cover fill rate, units shipped and short, "
                       "cost shipped, order lines, labor hours, overtime and lines per hour, "
                       "by DC, region, category, week, month or quarter.")
        return answer
    outcome = tools.execute("run_sql", {"sql": to_sql(plan), "purpose": question}, con)
    answer.log.calls.append(outcome)
    if outcome.is_error:
        answer.text = f"The query failed: {outcome.text}"
        return answer
    rows = outcome.result.rows
    name = plan.metric.replace("_", " ")
    if not plan.by:
        answer.text = f"{name.capitalize()}: {_fmt(plan.metric, rows[0][0])}."
    else:
        label = (lambda v: MONTHS[v - 1].capitalize()) if plan.by == "w.month" else (
            (lambda v: f"week {v}") if plan.by == "w.week_num" else str)
        parts = [f"{label(r[0])} {_fmt(plan.metric, r[1])}" for r in rows]
        answer.text = f"{name.capitalize()}: " + "; ".join(parts) + "."
    answer.stop_reason = "end_turn"
    return answer
