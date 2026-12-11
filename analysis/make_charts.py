"""Charts for the README."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from agent import offline_planner

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "images"
BLUE, ORANGE, INK, INK2, GRID, GRAY = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6", "#9c9c9c"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "text.parse_math": False})


def style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def answer_chart():
    q = "What was fill rate by week for DC04 in weeks 20 to 44?"
    lg = offline_planner.ask(q.replace("for DC04", "for Lawn and Garden at DC04")).log.last_result.rows
    allc = offline_planner.ask(q).log.last_result.rows
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ax.plot([r[0] for r in allc], [r[1] for r in allc], color=GRAY, lw=2, label="All categories")
    ax.plot([r[0] for r in lg], [r[1] for r in lg], color=ORANGE, lw=2, marker="o", ms=4,
            label="Lawn and Garden")
    ax.axvspan(29.5, 34.5, color=ORANGE, alpha=0.08, lw=0)
    ax.set_ylim(0.5, 1.0)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
    ax.set_xlabel("Week")
    ax.set_title("DC04 fill rate by week: the dip the assistant finds", loc="left", color=INK, fontsize=11)
    ax.text(32, 0.53, "Weeks 30-34", ha="center", color=INK2, fontsize=9)
    ax.legend(frameon=False, loc="lower left")
    style(ax)
    fig.tight_layout()
    fig.savefig(IMG / "dc04_fill_rate.png", dpi=150)


def eval_chart():
    sets = [("Core questions\n(planner's phrasing)", "core"), ("Reworded questions\n(managers' phrasing)", "reworded")]
    fig, ax = plt.subplots(figsize=(8, 2.4))
    for i, (label, name) in enumerate(sets):
        rows = json.loads((ROOT / "evals" / "results" / f"offline_{name}.json").read_text())
        passed, total = sum(r["passed"] for r in rows), len(rows)
        ax.barh(i, total, color=GRID, height=0.5)
        ax.barh(i, passed, color=BLUE, height=0.5)
        ax.text(total + 0.3, i, f"{passed} of {total} correct", va="center", color=INK)
    ax.set_yticks(range(len(sets)), [s[0] for s in sets])
    ax.invert_yaxis()
    ax.set_xlim(0, 26)
    ax.set_xticks([])
    ax.spines[["top", "right", "bottom"]].set_visible(False)
    ax.set_title("Rule-based planner on the eval sets", loc="left", color=INK, fontsize=11)
    fig.tight_layout()
    fig.savefig(IMG / "eval_results.png", dpi=150)


if __name__ == "__main__":
    answer_chart()
    eval_chart()
    print("charts written to images/")
