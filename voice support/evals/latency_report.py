"""Eval 4: latency percentiles from real-call agent logs.

src/observability.py logs one line per turn:
  "turn latency"      e2e_latency_ms, llm_ttft_ms, tts_ttfb_ms   (assistant turns)
  "user turn timing"  stt_final_ms, end_of_turn_ms, turn_hook_ms (caller turns; turn_hook_ms ≈ safety check)

Collect the logs after making real calls, then point this script at them:

  lk agent logs > logs/mobile.log          # or copy from the LiveKit Cloud dashboard
  .venv/bin/python evals/latency_report.py logs/mobile.log logs/wifi.log

Each file is reported separately (name them by network condition), plus a
combined row. Works with JSON or plain-text log lines — it only looks for
`<field>": 123` / `<field>=123` pairs.
"""

from __future__ import annotations

import argparse
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import results_dir, write_json  # noqa: E402

FIELDS = ["e2e_latency_ms", "llm_ttft_ms", "tts_ttfb_ms", "stt_final_ms", "end_of_turn_ms", "turn_hook_ms"]
PATTERNS = {f: re.compile(rf'"?{f}"?\s*[:=]\s*(\d+)') for f in FIELDS}


def parse(path: Path) -> dict[str, list[int]]:
    values: dict[str, list[int]] = {f: [] for f in FIELDS}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        for f, pat in PATTERNS.items():
            if m := pat.search(line):
                values[f].append(int(m.group(1)))
    return values


def pct(sorted_vals: list[int], q: float) -> int:
    return sorted_vals[min(len(sorted_vals) - 1, int(q * len(sorted_vals)))]


def stats(vals: list[int]) -> dict | None:
    if not vals:
        return None
    s = sorted(vals)
    return {
        "n": len(s),
        "p50": pct(s, 0.50),
        "p95": pct(s, 0.95),
        "mean": round(statistics.mean(s)),
        "max": s[-1],
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("logs", nargs="+", type=Path)
    args = p.parse_args()

    per_file = {path.stem: parse(path) for path in args.logs}
    combined = {f: [v for vals in per_file.values() for v in vals[f]] for f in FIELDS}
    report = {
        name: {f: stats(vals[f]) for f in FIELDS}
        for name, vals in {**per_file, "all": combined}.items()
    }

    print(f"{'condition':<12} {'stage':<16} {'n':>5} {'p50':>6} {'p95':>6} {'mean':>6} {'max':>6}  (ms)")
    for name, fields in report.items():
        for f, s in fields.items():
            if s:
                print(f"{name:<12} {f:<16} {s['n']:>5} {s['p50']:>6} {s['p95']:>6} {s['mean']:>6} {s['max']:>6}")

    out = results_dir("latency")
    write_json(out / "summary.json", report)
    print(f"\nResults: {out}")


if __name__ == "__main__":
    main()
