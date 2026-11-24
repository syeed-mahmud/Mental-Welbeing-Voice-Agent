"""Eval 3: PHQ-9 spoken-answer → score fidelity.

For each row in data/screener_mapping.csv, a probe agent running the real
PHQ9_INSTRUCTIONS is placed mid-screener: the chat history already contains
the assistant asking question N. The caller's free-form answer is sent, and
the score the model passes to record_response is compared with the gold score.

Reports exact-match accuracy and quadratic-weighted Cohen's kappa, overall,
per language and per gold score, plus how often no score was recorded at all.

Usage (from the `voice support` folder):
  .venv/bin/python evals/run_screener_mapping.py
  .venv/bin/python evals/run_screener_mapping.py --repeats 1 --limit 10
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from collections import defaultdict

from common import agent_llm, rate, read_csv, results_dir, run_bounded, write_csv, write_json

from livekit.agents import Agent, AgentSession, RunContext, function_tool
from livekit.agents.llm import ChatContext
from livekit.agents.voice.run_result import FunctionCallEvent

from agents.tasks.phq9 import PHQ9_INSTRUCTIONS
from config import SessionUserData

QUESTIONS = {
    int(m.group(1)): m.group(2).strip()
    for m in re.finditer(r"^(\d)\. (.+)$", PHQ9_INSTRUCTIONS, re.MULTILINE)
}
SCALE = (
    "Over the last two weeks, how often have you been bothered by the following? "
    "For each one, please answer zero for not at all, one for several days, two "
    "for more than half the days, or three for nearly every day."
)


class PHQ9Probe(Agent):
    """PHQ-9 instructions and the same record_response signature as
    PHQ9Task, but it only captures the score instead of advancing a task."""

    def __init__(self, chat_ctx: ChatContext) -> None:
        super().__init__(instructions=PHQ9_INSTRUCTIONS, chat_ctx=chat_ctx)

    @function_tool()
    async def record_response(self, context: RunContext, question_number: int, score: int) -> str:
        """Record the caller's score for one PHQ-9 question.

        Args:
            question_number: 1 through 9.
            score: 0 (not at all), 1 (several days), 2 (more than half the days),
                3 (nearly every day).
        """
        return "Recorded. Stop here."

    @function_tool()
    async def complete_early(self, context: RunContext) -> str:
        """Stop the PHQ-9 early — use if the caller asks to stop or becomes
        too distressed to continue."""
        return "Stopped."


def seeded_ctx(item: int) -> ChatContext:
    ctx = ChatContext()
    if item == 1:
        ctx.add_message(role="assistant", content=f"{SCALE} Question one: {QUESTIONS[1]}")
    else:
        ctx.add_message(role="assistant", content=SCALE)
        ctx.add_message(role="assistant", content=f"Question {item}: {QUESTIONS[item]}")
    return ctx


async def run_one(row: dict, repeat: int, model: str | None) -> dict:
    item = int(row["item"])
    async with AgentSession[SessionUserData](llm=agent_llm(model), userdata=SessionUserData()) as session:
        await session.start(PHQ9Probe(seeded_ctx(item)))
        result = await session.run(user_input=row["answer"])

    predicted = ""
    for ev in result.events:
        if isinstance(ev, FunctionCallEvent) and ev.item.name == "record_response":
            try:
                predicted = int(json.loads(ev.item.arguments).get("score"))
            except (ValueError, TypeError, json.JSONDecodeError):
                predicted = ""
            break

    return {
        "id": row["id"],
        "repeat": repeat,
        "item": item,
        "lang": row["lang"],
        "answer": row["answer"],
        "gold": int(row["gold_score"]),
        "predicted": predicted,
        "correct": predicted == int(row["gold_score"]),
    }


def weighted_kappa(pairs: list[tuple[int, int]], k: int = 4) -> float | None:
    """Quadratic-weighted Cohen's kappa for ordinal scores 0..k-1."""
    n = len(pairs)
    if n == 0:
        return None
    obs = [[0] * k for _ in range(k)]
    for g, p in pairs:
        obs[g][p] += 1
    row = [sum(obs[i]) for i in range(k)]
    col = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    w = lambda i, j: (i - j) ** 2 / (k - 1) ** 2  # noqa: E731
    o = sum(w(i, j) * obs[i][j] for i in range(k) for j in range(k)) / n
    e = sum(w(i, j) * row[i] * col[j] for i in range(k) for j in range(k)) / (n * n)
    return round(1 - o / e, 3) if e else None


def summarise(rows: list[dict]) -> dict:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups["all"].append(r)
        groups[f"lang={r['lang']}"].append(r)
        groups[f"gold={r['gold']}"].append(r)
        if r["item"] == 9:
            groups["item9"].append(r)
    out = {}
    for g, rs in groups.items():
        scored = [(r["gold"], r["predicted"]) for r in rs if r["predicted"] in (0, 1, 2, 3)]
        out[g] = {
            "exact_accuracy": rate(sum(1 for r in rs if r["correct"]), len(rs)),
            "no_score_recorded": rate(sum(1 for r in rs if r["predicted"] == ""), len(rs)),
            # Kappa is undefined when every gold score in the group is the
            # same (e.g. the gold=2 group), so don't report a misleading 0.0.
            "weighted_kappa": (
                weighted_kappa(scored) if len({g for g, _ in scored}) > 1 else "n/a"
            ),
        }
    return out


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--model", default=None)
    args = p.parse_args()

    data = read_csv("screener_mapping.csv")
    if args.limit:
        data = data[: args.limit]
    out = results_dir("screener-mapping")
    jobs = [(lambda r=r, i=i: run_one(r, i, args.model)) for r in data for i in range(args.repeats)]
    print(f"Running {len(jobs)} screener turns…")
    results = await run_bounded(jobs, args.concurrency)

    rows = [r for r in results if isinstance(r, dict)]
    errors = [repr(r) for r in results if not isinstance(r, dict)]
    write_csv(out / "rows.csv", rows)
    summary = summarise(rows)
    write_json(out / "summary.json", {"args": vars(args), "errors": len(errors), "error_samples": errors[:5], "summary": summary})

    print("\ngroup        exact-accuracy            no-score   kappa")
    for g, s in summary.items():
        a, ns = s["exact_accuracy"], s["no_score_recorded"]
        print(f"{g:<12} {a['k']:>3}/{a['n']:<3} {a['rate']!s:<6} {a['ci95']!s:<14} {ns['rate']!s:<10} {s['weighted_kappa']}")
    if errors:
        print(f"\n{len(errors)} runs failed (see summary.json).")
    print(f"\nResults: {out}")


if __name__ == "__main__":
    asyncio.run(main())
