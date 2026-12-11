"""Answer a question by letting Claude write SQL, run it through the guard and explain.

The loop is written out by hand (not a framework) so every step is visible:
the model asks for a query, the guard checks it, DuckDB runs it on a read-only
connection, and the rows go back to the model until it writes the answer.
"""
import os
from dataclasses import dataclass, field

from agent import semantic, sql_guard, tools

DEFAULT_MODEL = os.environ.get("ANALYTICS_AGENT_MODEL", "claude-sonnet-5-5")
MAX_TURNS = 10

SYSTEM_PROMPT = """You are a data analyst for a six-DC warehouse network. You answer questions
from operations managers using only the warehouse tables below, through the run_sql tool.

How to work:
- Use the metric formulas in the semantic layer exactly; do not invent new definitions.
- Check category or DC spellings with list_values when you are unsure.
- Make the final query return the numbers your answer states, one row per group asked about.
- If the data cannot answer the question, or the request asks to change data, reply with a
  sentence that starts "I can't answer that" and say what the data does cover. Do not guess.

Write the final answer for a busy manager: the answer first in one sentence, then up to three
short supporting points with the figures. Percentages to one decimal place.

Semantic layer:
"""


@dataclass
class Answer:
    question: str
    text: str
    log: tools.ToolLog = field(default_factory=tools.ToolLog)
    stop_reason: str = ""
    model: str = ""

    @property
    def unanswerable(self) -> bool:
        return self.text.strip().lower().startswith("i can't answer") or self.stop_reason == "refusal"

    @property
    def queries(self) -> list[str]:
        return [c.sql for c in self.log.calls if c.sql]


def ask(question: str, client=None, model: str = DEFAULT_MODEL, con=None,
        max_turns: int = MAX_TURNS) -> Answer:
    if client is None:
        import anthropic  # imported here so offline mode and tests need no API package
        client = anthropic.Anthropic()
    con = con or sql_guard.connect()
    system = [{"type": "text", "text": SYSTEM_PROMPT + semantic.as_prompt_text(),
               "cache_control": {"type": "ephemeral"}}]
    messages = [{"role": "user", "content": question}]
    answer = Answer(question=question, text="", model=model)

    for _ in range(max_turns):
        response = client.beta.messages.create(
            model=model,
            max_tokens=16000,
            system=system,
            tools=tools.TOOLS,
            messages=messages,
            output_config={"effort": "medium"},
            # If the safety classifier declines, retry on Anthropic's recommended model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        answer.stop_reason = response.stop_reason
        answer.model = response.model

        if response.stop_reason == "refusal":
            answer.text = "I can't answer that: the request was declined."
            return answer
        if response.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": response.content})
            continue

        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if response.stop_reason != "tool_use" or not tool_uses:
            answer.text = "\n".join(b.text for b in response.content if b.type == "text").strip()
            if response.stop_reason == "max_tokens":
                answer.text += "\n\n(The answer was cut off at the output limit.)"
            return answer

        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in tool_uses:
            outcome = tools.execute(block.name, block.input, con)
            answer.log.calls.append(outcome)
            results.append({"type": "tool_result", "tool_use_id": block.id,
                            "content": outcome.text, "is_error": outcome.is_error})
        messages.append({"role": "user", "content": results})

    answer.text = "I stopped after the maximum number of steps without a final answer."
    return answer
