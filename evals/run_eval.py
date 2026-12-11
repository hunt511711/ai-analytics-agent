"""Run the question set through an agent and score every answer.

    python -m evals.run_eval                  # offline planner, no API key needed
    python -m evals.run_eval --set reworded   # questions phrased the way managers type them
    python -m evals.run_eval --mode claude    # Claude agent, uses your API credentials
"""
import argparse
import json
import time
from pathlib import Path

import yaml

from agent import claude_agent, offline_planner, sql_guard
from evals.reference import expected
from evals.scoring import score

ROOT = Path(__file__).resolve().parent
SETS = {"core": "questions.yaml", "reworded": "questions_reworded.yaml"}


def load(name: str) -> list[dict]:
    return yaml.safe_load((ROOT / SETS[name]).read_text())


def run(mode: str = "offline", model: str | None = None, question_set: str = "core") -> list[dict]:
    con = sql_guard.connect()
    rows = []
    for q in load(question_set):
        start = time.perf_counter()
        if mode == "offline":
            answer = offline_planner.ask(q["question"], con=con)
        else:
            answer = claude_agent.ask(q["question"], con=con,
                                      model=model or claude_agent.DEFAULT_MODEL)
        ok, note = score(answer, expected(q["spec"]))
        rows.append({"id": q["id"], "question": q["question"], "passed": ok, "note": note,
                     "queries": len(answer.queries), "seconds": round(time.perf_counter() - start, 2),
                     "answer": answer.text, "sql": answer.queries[-1] if answer.queries else None})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["offline", "claude"], default="offline")
    ap.add_argument("--model", default=None)
    ap.add_argument("--set", choices=list(SETS), default="core")
    args = ap.parse_args()
    rows = run(args.mode, args.model, args.set)
    out = ROOT / "results" / f"{args.mode}_{args.set}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(rows, indent=2, default=str))
    passed = sum(r["passed"] for r in rows)
    for r in rows:
        print(f"{'PASS' if r['passed'] else 'FAIL'}  {r['id']}  {r['question']}  ({r['note']})")
    print(f"\n{passed}/{len(rows)} passed. Details: {out.relative_to(ROOT.parent)}")


if __name__ == "__main__":
    main()
