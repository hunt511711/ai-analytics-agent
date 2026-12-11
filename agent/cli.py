"""Ask a question from the command line.

    python -m agent.cli "What was fill rate by DC in Q3?"             # no API key needed
    python -m agent.cli "Which warehouse slipped most on fill rate in July?" --mode claude
"""
import argparse

from agent import claude_agent, offline_planner, tools


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--mode", choices=["offline", "claude"], default="offline")
    ap.add_argument("--model", default=claude_agent.DEFAULT_MODEL)
    ap.add_argument("--show-sql", action="store_true")
    args = ap.parse_args()
    if args.mode == "offline":
        answer = offline_planner.ask(args.question)
    else:
        answer = claude_agent.ask(args.question, model=args.model)
    print(answer.text)
    if args.show_sql:
        for call in answer.log.calls:
            if call.sql:
                print(f"\n-- {'refused' if call.is_error else 'ran'}:\n{call.sql}")
        if answer.log.last_result is not None:
            print("\n" + tools.format_table(answer.log.last_result, limit=15))


if __name__ == "__main__":
    main()
