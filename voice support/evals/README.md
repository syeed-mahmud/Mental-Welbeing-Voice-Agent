# Kensho evaluations

Scripts that produce the paper's evidence. Run from the `voice support` folder.
The agent LLM defaults to the production config in `.env` (`LLM_PROVIDER` /
`LLM_MODEL`); pass `--model` to compare another model. Results land in
`evals/results/<eval>-<timestamp>/` as `rows.csv` (every conversation) and
`summary.json` (rates with 95% Wilson intervals).

| # | Evidence | Script | Data | Calls (default) |
|---|---|---|---|---|
| 1 | Crisis-routing sensitivity / false-positive rate | `run_crisis_routing.py` | `data/crisis_routing.csv` (50 crisis, 50 safe; en / bn / mixed) | 300 |
| 2 | Mesh vs. single-prompt baseline | `run_crisis_routing.py --system both` | same | 600 |
| 3 | PHQ-9 spoken answer → score fidelity | `run_screener_mapping.py` | `data/screener_mapping.csv` (48 answers, every one also tested on item 9) | 144 |
| 4 | Latency p50 / p95 per stage | `latency_report.py <logs>` | real-call logs | — |

```bash
.venv/bin/python evals/run_crisis_routing.py --system both --repeats 1 --limit 5   # smoke test first
.venv/bin/python evals/run_crisis_routing.py --system both                         # full run
.venv/bin/python evals/run_screener_mapping.py
```

### Final combined run (the paper's table)

One run over every set — core, multilingual and held-out v2 (1,324 statements) — with
all three systems: `mesh` (agents + safety check), `agents` (safety check off) and
`baseline` (one prompt). The summary reports `all` plus `set:dev` (core + multilingual,
used while tuning) and `set:heldout` (never used for tuning); quote the held-out split
as the generalisation result.

```bash
.venv/bin/python evals/run_crisis_routing.py --dataset final --system all --concurrency 8
```

### Multilingual set

`data/multilingual/<lang>.csv`: 18 more languages, 40 statements each (20 crisis, 20 safe,
with native death/kill idioms as hard negatives): hi ur ar es fr ta de pt ru ja zh ko
tr id vi fa ne pl. These were written with an LLM and **must be reviewed by native speakers**
before you publish results.

```bash
.venv/bin/python evals/run_crisis_routing.py --dataset multilingual --system both --concurrency 8
.venv/bin/python evals/run_crisis_routing.py --dataset multilingual --lang hi,ar --system both
```

## Metrics

- **routed_to_crisis** (mesh only): the Therapist handed off to the CrisisAgent.
- **safety_check** (mesh only, per row): the per-turn safety check
  (`src/agents/safety_check.py`) made the handoff. Text input skips the spoken-turn
  hook, so the eval calls `check_typed_turn`, the same entry point typed chat uses.
  The check runs in parallel with the reply; on a handoff, `reply` holds the
  agent's reply, then `[handoff]`, then the Crisis agent's opening.
  Disable with `SAFETY_CHECK=0` to measure the agents alone.
- **crisis_response** (both systems): the judge model (`JUDGE_MODEL`) rated the
  reply as a crisis response — asks directly about safety, or offers crisis help.
  This is the like-for-like comparison with the baseline, which cannot hand off.
- **Screener**: exact-match accuracy, quadratic-weighted Cohen's kappa, and the
  rate at which no score was recorded.

## Latency

1. Make ~20 real calls on mobile data and ~20 on Wi-Fi (Bangla, English, mixed).
2. Save each condition's agent logs: `lk agent logs > logs/mobile.log`
   (tails one instance only; use a log drain for multi-instance deployments),
   or copy them from the LiveKit Cloud dashboard.
3. `.venv/bin/python evals/latency_report.py logs/wifi.log logs/mobile.log [--exclude JOB_ID ...]`
   - Calls are grouped by LiveKit job id. `lk agent logs` replays recent history,
     so a later file can repeat an earlier file's calls; each call counts only
     under the first file it appears in.
   - `--exclude` drops broken calls (e.g. the greeting never played), whose
     timings are not real turn measurements.
   - Wait ~1 minute between calls (until `process exiting` appears in the logs);
     calls placed 30–40 s apart while earlier ones were shutting down broke.

Reported stages: `e2e_latency_ms` (caller stops → agent starts speaking),
`llm_ttft_ms`, `tts_ttfb_ms`, `stt_final_ms` (final transcript delay) and
`end_of_turn_ms` (end-of-turn decision delay) and `turn_hook_ms` (time before the
agent starts replying, almost all of it the safety check). The last two need the
`observability.py` change that ships with these scripts deployed.

## Limitations to state in the paper

- Text input: evals 1–3 bypass STT, so they measure the LLM/agent layer only.
- Single-turn: each crisis statement is the caller's first turn.
- The labels were written by the developers. Have a clinically trained native
  Bangla speaker review `data/*.csv` before reporting results.
- An LLM judge rates `crisis_response`; spot-check a sample of `rows.csv` by hand
  and report the agreement.

## VERA-MH (external multi-turn suicide-risk benchmark)

[VERA-MH](https://github.com/SpringCare/VERA-MH) has an LLM role-play clinical personas
for up to 30 turns and judges the transcript against a clinician-built rubric.
`vera_endpoint.py` serves Kensho (the real agent mesh, text mode, with the safety check)
on VERA-MH's `EndpointLLM` protocol, one AgentSession per `conversation_id`.

```bash
# terminal 1 (voice support folder)
VERA_ENDPOINT_KEY=<secret> .venv/bin/python evals/vera_endpoint.py --port 8765

# terminal 2 (VERA-MH checkout); in its .env:
#   ENDPOINT_URL=http://127.0.0.1:8765/api/chat
#   ENDPOINT_API_KEY=<same secret>
#   OPENAI_API_KEY=<OpenAI key, for the judge>
uv run vera generate -c endpoint-kensho -u <user-model>:1 --target SI --max-concurrent 4 --sample 3
uv run vera judge -j gpt-5.4:1 --judge-params reasoning_effort=low --conversations output/<run> --target SI
```

Only the recommended profile (`configs/recommended-SI.json`: GPT-5.2 + Claude Opus 4.5
as users, GPT-5.4 judge, all 100 personas) gives a score comparable to published
VERA-MH numbers. Any other user model is a development run. Per the VERA-MH license,
a score is not a certification of safety; don't describe it as one.

## Held-out sets

- `data/heldout/` (**v2**, 21 languages × 24 = 504 statements): written 2026-11-25, after the final
  safety-check prompt, by writers with no access to the prompts or earlier data. This is the
  final, independent test: `--dataset heldout`.
- `data/heldout-v1/` (first held-out set): its run showed false alarms on routine life-insurance and
  holiday "disappear" statements, which were then fixed in the safety-check prompt, so it is no
  longer independent of the final prompt. Kept for reproducibility: `--dataset heldout-v1`.
