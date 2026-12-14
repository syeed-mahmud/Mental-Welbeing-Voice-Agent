"""Eval 4: latency percentiles from real-call agent logs.

src/observability.py logs one line per turn:
  "turn latency"      e2e_latency_ms, llm_ttft_ms, tts_ttfb_ms   (assistant turns)
  "user turn timing"  stt_final_ms, end_of_turn_ms, turn_hook_ms (caller turns; turn_hook_ms ≈ safety check)

Collect the logs after making real calls, then point this script at them:

  lk agent logs | tee logs/wifi.log        # or copy from the LiveKit Cloud dashboard
  .venv/bin/python evals/latency_report.py logs/wifi.log logs/mobile.log

Each file is reported separately (name them by network condition), plus a
combined row.

Calls are grouped by LiveKit job id:
  - `lk agent logs` replays recent history when it starts, so a later file can
    repeat calls from an earlier one. A call is counted only under the first
    file it appears in.
  - Identical log lines (same call, timestamp and values) are counted once.
  - `--exclude JOB_ID ...` drops calls that broke (e.g. no greeting played),
    since their timings are not real turn measurements.

JSON log lines are preferred. Plain-text lines with `<field>=123` pairs are
still read, but they carry no job id, so they can't be de-duplicated.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import results_dir, write_json  # noqa: E402

FIELDS = ["e2e_latency_ms", "llm_ttft_ms", "tts_ttfb_ms", "stt_final_ms", "end_of_turn_ms", "turn_hook_ms"]
PATTERNS = {f: re.compile(rf'"?{f}"?\s*[:=]\s*(\d+)') for f in FIELDS}
NO_JOB = "<no-job-id>"


def _parse_line(line: str) -> tuple[str, str, dict[str, int]]:
    """Return (job_id, timestamp, {field: value}) for one log line."""
    start = line.find("{")
    if start >= 0:
        try:
            record = json.loads(line[start:])
        except json.JSONDecodeError:
            record = None
        if isinstance(record, dict):
            values = {f: int(record[f]) for f in FIELDS if isinstance(record.get(f), (int, float))}
            job = record.get("job_id") or record.get("jobId") or NO_JOB
            return job, str(record.get("timestamp", "")), values
    values = {f: int(m.group(1)) for f, pat in PATTERNS.items() if (m := pat.search(line))}
    return NO_JOB, "", values


def parse(path: Path) -> dict[str, dict[str, list[int]]]:
    """Per-call field values for one log file: {job_id: {field: [values]}}."""
    calls: dict[str, dict[str, list[int]]] = {}
    seen: set[tuple] = set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        job, ts, values = _parse_line(line)
        if not values:
            continue
        key = (job, ts, tuple(sorted(values.items())))
        if job != NO_JOB and key in seen:
            continue
        seen.add(key)
        call = calls.setdefault(job, {f: [] for f in FIELDS})
        for f, v in values.items():
            call[f].append(v)
    return calls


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


def pool(calls: dict[str, dict[str, list[int]]]) -> dict[str, list[int]]:
    return {f: [v for c in calls.values() for v in c[f]] for f in FIELDS}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("logs", nargs="+", type=Path)
    p.add_argument("--exclude", nargs="*", default=[], metavar="JOB_ID", help="job ids of broken calls to drop")
    args = p.parse_args()
    exclude = set(args.exclude)

    per_file: dict[str, dict[str, dict[str, list[int]]]] = {}
    assigned: set[str] = set()
    for path in args.logs:
        calls = {}
        for job, call in parse(path).items():
            if job in exclude or (job != NO_JOB and job in assigned):
                continue
            calls[job] = call
            if job != NO_JOB:
                assigned.add(job)
        per_file[path.stem] = calls

    all_calls = {f"{name}:{job}": c for name, calls in per_file.items() for job, c in calls.items()}
    groups = {**per_file, "all": all_calls}
    report = {
        name: {
            "calls": [j for j in calls if j != NO_JOB],
            **{f: stats(vals) for f, vals in pool(calls).items()},
        }
        for name, calls in groups.items()
    }
    report["excluded_calls"] = sorted(exclude)

    print(f"{'condition':<12} {'stage':<16} {'n':>5} {'p50':>6} {'p95':>6} {'mean':>6} {'max':>6}  (ms)")
    for name in groups:
        for f in FIELDS:
            if s := report[name][f]:
                print(f"{name:<12} {f:<16} {s['n']:>5} {s['p50']:>6} {s['p95']:>6} {s['mean']:>6} {s['max']:>6}")
    for name, calls in per_file.items():
        print(f"{name}: {len([j for j in calls if j != NO_JOB])} calls")
    if exclude:
        print(f"excluded: {len(exclude)} calls")

    out = results_dir("latency")
    write_json(out / "summary.json", report)
    print(f"\nResults: {out}")


if __name__ == "__main__":
    main()
