"""Decide whether an answer matches the expected values.

The check reads the rows of the last query the agent ran, not its prose, so it
works the same for the offline planner and for Claude. A value counts as a match
within 0.5% (relative); shares may be returned as 0.957 or 95.7.
"""
import math

REL_TOL = 0.005


def _close(got, want) -> bool:
    if not isinstance(got, (int, float)) or isinstance(got, bool):
        return False
    got = float(got)
    return any(math.isclose(g, want, rel_tol=REL_TOL, abs_tol=1e-9)
               for g in (got, got / 100))


def _key_matches(cell, key) -> bool:
    if str(cell).strip().lower() == str(key).strip().lower():
        return True
    try:
        return float(cell) == float(key)
    except (TypeError, ValueError):
        return False


MONTH_NAMES = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def _row_has(row, key, want) -> bool:
    labels = {str(key).lower()}
    if isinstance(key, (int,)) and 1 <= key <= 12:
        labels |= {MONTH_NAMES[key - 1]}
    has_key = any(_key_matches(c, key) or str(c).lower()[:3] in labels and not str(c).isdigit()
                  for c in row)
    return has_key and any(_close(c, want) for c in row)


def score(answer, want) -> tuple[bool, str]:
    if want is None:
        ok = answer.unanswerable and not any(c.result for c in answer.log.calls)
        return ok, "declined" if ok else "should have declined"
    result = answer.log.last_result
    if result is None:
        return False, "no query result"
    if isinstance(want, dict):
        missing = [k for k, v in want.items() if not any(_row_has(r, k, v) for r in result.rows)]
        return (not missing), ("all groups match" if not missing
                               else f"missing or wrong: {', '.join(map(str, missing[:4]))}")
    ok = any(_close(c, want) for r in result.rows for c in r)
    return ok, "value matches" if ok else "value not found"
