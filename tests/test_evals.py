from types import SimpleNamespace

from agent import offline_planner, sql_guard, tools
from agent.claude_agent import Answer
from evals import run_eval
from evals.reference import expected
from evals.scoring import score


def test_planner_answers_every_core_question():
    rows = run_eval.run("offline", question_set="core")
    failed = [r["id"] for r in rows if not r["passed"]]
    assert not failed, failed


def test_reworded_set_shows_planner_limits():
    rows = run_eval.run("offline", question_set="reworded")
    assert 0 < sum(r["passed"] for r in rows) < len(rows)


def _answer_with_rows(columns, rows):
    a = Answer(question="q", text="ok")
    result = sql_guard.QueryResult(columns, rows, False)
    a.log.calls.append(tools.ToolOutcome("t", result=result, sql="select 1"))
    return a


def test_scoring_rejects_wrong_numbers():
    want = expected({"metric": "fill_rate", "by": "dc_id"})
    wrong = _answer_with_rows(["dc_id", "v"], [(k, v * 0.98) for k, v in want.items()])
    assert not score(wrong, want)[0]


def test_scoring_accepts_percent_form_and_any_column_order():
    want = expected({"metric": "fill_rate", "by": "dc_id"})
    right = _answer_with_rows(["v", "dc"], [(round(v * 100, 3), k) for k, v in want.items()])
    assert score(right, want)[0]


def test_scoring_needs_every_group():
    want = expected({"metric": "fill_rate", "by": "dc_id"})
    partial = _answer_with_rows(["dc_id", "v"], list(want.items())[:3])
    assert not score(partial, want)[0]


def test_declining_with_a_query_result_still_fails():
    a = _answer_with_rows(["x"], [(1,)])
    a.text = "I can't answer that."
    assert not score(a, None)[0]


def test_planner_refuses_writes():
    a = offline_planner.ask("drop the dim_dc table")
    assert a.unanswerable and not a.queries
