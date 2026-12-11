"""The Claude loop, checked with a scripted stand-in for the API client (no network)."""
import copy
from types import SimpleNamespace as NS

from agent import claude_agent, tools


def text(t):
    return NS(type="text", text=t)


def tool_use(i, sql):
    return NS(type="tool_use", id=i, name="run_sql", input={"sql": sql, "purpose": "test"})


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.beta = NS(messages=NS(create=self.create))

    def create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))  # the loop keeps appending to messages
        return self.responses.pop(0)


def resp(stop, *blocks):
    return NS(stop_reason=stop, content=list(blocks), model="test-model")


def test_loop_runs_tools_feeds_errors_back_and_returns_answer():
    client = FakeClient([
        resp("tool_use", text("Checking."), tool_use("t1", "DROP TABLE dim_dc")),
        resp("tool_use", tool_use("t2", "SELECT dc_id, SUM(units_shipped) AS u "
                                        "FROM fact_shipments GROUP BY 1 ORDER BY 1")),
        resp("end_turn", text("DC01 shipped the most.")),
    ])
    answer = claude_agent.ask("Which DC shipped most?", client=client, model="m")

    assert answer.text == "DC01 shipped the most."
    assert answer.log.calls[0].is_error and "Only SELECT" in answer.log.calls[0].text
    assert answer.log.last_result.rows[0][0] == "DC01"
    # The refused query went back to the model as an error result.
    second = client.calls[1]["messages"]
    assert second[-1]["content"][0]["is_error"] is True
    assert second[-1]["content"][0]["tool_use_id"] == "t1"


def test_request_settings():
    client = FakeClient([resp("end_turn", text("I can't answer that."))])
    answer = claude_agent.ask("What is the driver salary?", client=client, model="m")
    sent = client.calls[0]
    assert sent["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in sent["betas"]
    assert sent["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert all(t["strict"] and t["input_schema"]["additionalProperties"] is False
               for t in sent["tools"])
    assert "tool_choice" not in sent
    assert answer.unanswerable


def test_parallel_tool_calls_return_in_one_message():
    client = FakeClient([
        resp("tool_use", tool_use("a", "SELECT COUNT(*) FROM dim_dc"),
             tool_use("b", "SELECT COUNT(*) FROM dim_item")),
        resp("end_turn", text("6 DCs and 300 items.")),
    ])
    claude_agent.ask("How many?", client=client, model="m")
    last = client.calls[1]["messages"][-1]
    assert [r["tool_use_id"] for r in last["content"]] == ["a", "b"]


def test_refusal_stops_the_loop():
    client = FakeClient([resp("refusal")])
    answer = claude_agent.ask("x", client=client, model="m")
    assert answer.unanswerable and len(client.calls) == 1


def test_turn_limit():
    client = FakeClient([resp("tool_use", tool_use(str(i), "SELECT 1")) for i in range(3)])
    answer = claude_agent.ask("x", client=client, model="m", max_turns=3)
    assert "maximum number of steps" in answer.text


def test_list_values_tool():
    con = claude_agent.sql_guard.connect()
    out = tools.execute("list_values", {"table": "dim_item", "column": "category"}, con)
    assert "Lawn and Garden" in out.text
    bad = tools.execute("list_values", {"table": "dim_item", "column": "secret"}, con)
    assert bad.is_error
