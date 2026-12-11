# AI analytics assistant

Ask warehouse questions in plain English and get an answer backed by SQL you can read. Claude writes the query, a guard checks it, DuckDB runs it on a read-only connection, and Claude explains the result. A rule-based planner answers the same questions with no API key, and an eval set with answers worked out separately in pandas scores both.

All data is synthetic: six DCs, 300 items and 52 weeks of 2026, generated from a fixed seed.

## The problem

Operations managers ask the same kinds of questions every week: which DC slipped on fill rate, where the shortages are, whether a site got more productive. Each one waits for an analyst to write a query. A chat assistant can answer them in seconds, but only if three things hold:

1. **It uses the agreed definitions.** Fill rate is shipped units over ordered units, and lines per hour divides total lines by total hours, not the average of weekly rates.
2. **It can't change or leak anything.** A question like "drop the old labor table" must get a polite no, not a dropped table.
3. **Someone has checked that its answers are right**, on questions with known answers, before anyone relies on it.

## How it works

```text
question ──> Claude (system prompt = semantic layer) ──> run_sql tool call
                ^                                               │
                │                                       sql_guard.check()
                │                                 one SELECT, known tables only,
                │                                 no file, catalog or settings access
                │                                               │
                └──── rows or the refusal reason ◄──── DuckDB, read-only, no external access
```

| Part | File | What it does |
|---|---|---|
| Semantic layer | `agent/semantic_layer.yaml` | Tables, columns and the formula for each of 8 metrics. It goes into the system prompt, so every answer uses the same definitions. |
| SQL guard | `agent/sql_guard.py` | Parses the query with DuckDB, accepts exactly one SELECT, walks DuckDB's own parse tree to reject unknown tables, system catalogs and file or settings functions, and caps rows at 200. |
| Read-only connection | `agent/sql_guard.py` | Even a query that got past the guard can't write or read files: the database opens with `read_only=True` and `enable_external_access=false`. |
| Claude loop | `agent/claude_agent.py` | A hand-written tool loop with two strict tools (`run_sql`, `list_values`). Refused queries go back to the model as errors so it can fix them. Stops after 10 turns. |
| Offline planner | `agent/offline_planner.py` | Regex rules that turn questions like "fill rate by DC in Q3" into SQL. The baseline, and a demo with no API key. |
| Evals | `evals/` | 29 questions with answers computed in pandas, a scorer that reads the rows of the final query, and a runner for either mode. |

## Results

![Rule-based planner on the eval sets](images/eval_results.png)

- **The planner gets all 21 core questions right**, including the three it should decline: a request to delete a table, a question about salaries that aren't in the data, and labor hours by category, which isn't tracked.
- **On 8 reworded questions it gets 4.** Three get "I can't answer that" because the wording didn't match a rule. The fourth is worse: "July through September" was read as July and September, and it returned one network figure instead of a ranking. That is the case for a model in the loop, and for evals that catch confident wrong answers.
- **The guard blocks all 17 unsafe queries in the tests** (DROP, DELETE, COPY, ATTACH, PRAGMA, two statements at once, `read_parquet`, a bare file path, `duckdb_settings()`, `information_schema` and others), and the connection itself refuses writes and file reads.

The data has two stories for the assistant to find:

![DC04 fill rate by week](images/dc04_fill_rate.png)

- DC04's Lawn and Garden fill rate fell from 96.1% to **59.2% in weeks 30 to 34**, while the network ran at 95.5% for the year.
- DC06 picked 54.9 and 54.3 lines per labor hour in Q1 and Q2, then **63.6 and 62.3 after a slotting change** in Q3 and Q4. DC02 is the most productive site all year at 70.1.

See [docs/example_session.md](docs/example_session.md) for questions, the SQL that ran and the rows behind each answer.

## Run it

```bash
pip install -r requirements.txt
python data/generate_data.py              # builds data/warehouse.duckdb (not stored in git)
python -m pytest                          # 39 tests, no API key needed
python -m evals.run_eval                  # offline planner, core questions
python -m evals.run_eval --set reworded
python -m agent.cli "Which category had the most units short at DC04 in July?" --show-sql
```

To use Claude, sign in once and pass `--mode claude`:

```bash
ant auth login   # or set ANTHROPIC_API_KEY
python -m agent.cli "Rank the warehouses from worst to best on fill rate for July through September." --mode claude --show-sql
python -m evals.run_eval --mode claude --set reworded
```

Claude mode calls the API for every question, so it uses API credits. The default model is `claude-sonnet-5-5`; set `ANALYTICS_AGENT_MODEL` to use another.

**Not verified here:** the Claude mode was not run when this repo was built, so there are no Claude scores yet. Its loop is tested with a scripted stand-in for the API (tool calls, refused queries, parallel calls, refusals and the turn limit), and `evals.run_eval --mode claude` writes its scores to `evals/results/`.

## Design choices

- **A hand-written loop, not an agent framework.** About 60 lines, and every step (query, guard verdict, rows) is in `answer.log`, which is what an analyst needs when asked "where did this number come from?".
- **The scorer reads rows, not prose.** A wrong number fails even when the sentence sounds right. Shares count as 0.957 or 95.7, and every group asked about has to be there.
- **The answers come from pandas, not SQL.** `evals/reference.py` never runs a query, so a mistake in a SQL template can't also be a mistake in the expected answer.
- **Defense in depth.** The prompt asks for read-only work, the guard checks the parse tree, and the connection can't write anyway. Any one of them is enough to stop a DROP.
- **API settings:** strict tool schemas, the semantic layer cached in the system prompt, medium effort, and server-side fallback if a request is declined.

## Project structure

```text
agent/      semantic layer, SQL guard, tools, Claude loop, offline planner, CLI
data/       seeded generator, Parquet files and the DuckDB database
evals/      question sets, pandas reference answers, scorer, runner, results
analysis/   README charts
docs/       example session
tests/      guard, eval and loop tests
```

## License

MIT. The data is synthetic and does not describe any real company.
