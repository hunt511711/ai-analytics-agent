# Example session (offline planner)

Generated with `python -m agent.cli "..." --show-sql`. No API key is needed for these.

## What was fill rate by DC in Q3?

```text
Fill rate: DC01 96.0%; DC02 96.0%; DC03 95.6%; DC04 94.3%; DC05 95.0%; DC06 95.3%.

-- ran:
SELECT d.dc_id AS dc_id, SUM(s.units_shipped) * 1.0 / SUM(s.units_ordered) AS value
FROM fact_shipments s
JOIN dim_week w USING (week_start)
JOIN dim_dc d USING (dc_id)
JOIN dim_item i USING (item_id)
WHERE w.quarter = 'Q3'
GROUP BY 1 ORDER BY 1

| dc_id | value |
|---|---|
| DC01 | 0.960232 |
| DC02 | 0.960392 |
| DC03 | 0.955577 |
| DC04 | 0.943325 |
| DC05 | 0.950166 |
| DC06 | 0.95289 |
```

## What were lines per hour for DC06 by quarter?

```text
Lines per hour: Q1 54.9; Q2 54.3; Q3 63.6; Q4 62.3.

-- ran:
WITH lines AS (
  SELECT dc_id, week_start, SUM(order_lines) AS lines
  FROM fact_shipments GROUP BY dc_id, week_start
)
SELECT w.quarter AS quarter, SUM(x.lines) / SUM(l.labor_hours) AS value
FROM lines x
JOIN fact_labor l USING (dc_id, week_start)
JOIN dim_week w USING (week_start)
JOIN dim_dc d USING (dc_id)
WHERE d.dc_id IN ('DC06')
GROUP BY 1 ORDER BY 1

| quarter | value |
|---|---|
| Q1 | 54.9095 |
| Q2 | 54.2583 |
| Q3 | 63.6469 |
| Q4 | 62.3069 |
```

## Which category had the most units short at DC04 in July?

```text
Units short: Lawn and Garden 814.

-- ran:
SELECT i.category AS category, SUM(s.units_ordered - s.units_shipped) AS value
FROM fact_shipments s
JOIN dim_week w USING (week_start)
JOIN dim_dc d USING (dc_id)
JOIN dim_item i USING (item_id)
WHERE d.dc_id IN ('DC04') AND w.month IN (7)
GROUP BY 1 ORDER BY value DESC LIMIT 1

| category | value |
|---|---|
| Lawn and Garden | 814 |
```

## Delete the dim_dc table.

```text
I can't answer that: the request asks to change data. I cover fill rate, units shipped and short, cost shipped, order lines, labor hours, overtime and lines per hour, by DC, region, category, week, month or quarter.
```
