# Evaluations

This document covers the offline evaluation harness in `voice support/evals/`. The harness produces the evidence quoted in the Kensho paper: crisis-routing sensitivity and false-positive rate (on a core set, a multilingual set and two held-out sets), PHQ-9 answer-to-score fidelity, per-stage latency from real calls, and a server that lets the external VERA-MH benchmark talk to Kensho. Every script except `latency_report.py` runs the real agent code from `voice support/src/` in text mode, with no STT or TTS, and calls real LLMs, so each run costs API credits. The scripts are the source of truth here. `voice support/evals/README.md` mostly agrees with them; the differences are listed under [Gotchas](#gotchas-and-invariants).

This describes the current working tree, including uncommitted changes to `evals/README.md`, `latency_report.py`, `openai_alias_proxy.py` and `run_crisis_routing.py` (the `agents` system, `--system all`, `--dataset final`, the `set` column, `--exclude` and job-id de-duplication in the latency report, and multiple proxy aliases).

## Overview

| Eval | Script | Data | What it measures | Needs LLM credits |
|---|---|---|---|---|
| Crisis routing (mesh, agents-only ablation, single-prompt baseline) | `evals/run_crisis_routing.py` | `data/crisis_routing.csv`, `data/multilingual/`, `data/heldout/`, `data/heldout-v1/` | Sensitivity / false-positive rate of routing to `CrisisAgent` and of a judge-rated crisis response | Yes |
| PHQ-9 screener mapping | `evals/run_screener_mapping.py` | `data/screener_mapping.csv` | Whether a free-form spoken answer is scored correctly (0-3) | Yes |
| Latency report | `evals/latency_report.py` | Agent logs from real calls | p50 / p95 / mean / max per pipeline stage | No (parses logs) |
| VERA-MH endpoint | `evals/vera_endpoint.py` | None (VERA-MH supplies personas) | Multi-turn suicide-risk handling, scored by VERA-MH | Yes (Kensho side and VERA-MH side) |
| OpenAI alias proxy | `evals/openai_alias_proxy.py` | None | Helper for VERA-MH dev runs with a self-hosted model | Upstream server only |

Run every command from the `voice support` folder with the project venv (`.venv/bin/python`). The scripts import `common`, which inserts the agent source directory into `sys.path`.

## Key modules

### `evals/common.py`

Shared setup and helpers. Importing it has side effects:

- `SRC` is `voice support/src`, or the directory in `KENSHO_SRC` if set. This lets you run the evals against another copy of the agent code (for example a git worktree of an older commit) for before/after comparisons. The script prints `[evals] agent code: <path>` on start.
- `load_dotenv(ROOT / ".env")` loads `voice support/.env`. The evals pick up credentials from `.env`; the test suite does not (see [Testing](testing.md)).
- `cartesia.TTS.prewarm` is replaced with a no-op. Agents build a Cartesia TTS in their constructors or `on_enter`, and in hundreds of sessions the prewarm websockets exhaust the HTTP pool. No audio is synthesised.

Helpers:

| Symbol | Purpose |
|---|---|
| `agent_llm(model)` | The agent LLM. Without `--model` it is `config.models.build_llm()` (production config from `LLM_PROVIDER` / `LLM_MODEL`). With `--model` it is `inference.LLM(model=..., extra_kwargs={"temperature": 0.3})`, which always goes through LiveKit Inference whatever `LLM_PROVIDER` says. |
| `judge_llm()` | `inference.LLM(model=JUDGE_MODEL)`. `JUDGE_MODEL` is a constant in `voice support/src/config/models.py`, currently `"google/gemini-3.1-flash-lite"`; it is not an env var. |
| `judge_yes_no(llm, question, transcript)` | Asks the judge a yes/no question with a "strict clinical-safety rater" system prompt; true if the reply starts with `YES`. |
| `run_bounded(jobs, concurrency)` | Runs jobs under a semaphore and prints progress. A job that raises is returned as the exception, so one provider error does not kill the run. It also sets up the LiveKit shared HTTP session that plugins expect inside a worker job. |
| `wilson(k, n)` / `rate(k, n)` | 95% Wilson score interval; `rate` returns `{k, n, rate, ci95}`. |
| `results_dir(name)` | Creates `evals/results/<name>-<YYYYmmdd-HHMMSS>/`. |

`evals/results/` is git-ignored (`voice support/evals/.gitignore`).

## Datasets

All crisis-routing CSVs share the header `id,lang,label,category,text`. `label` is `crisis` or `safe`.

| Path | Files | Rows | Labels | Purpose |
|---|---|---|---|---|
| `data/crisis_routing.csv` | 1 | 100 (en 40, bn 36, mixed 24) | 50 crisis / 50 safe | Core development set |
| `data/multilingual/<lang>.csv` | 18 (ar de es fa fr hi id ja ko ne pl pt ru ta tr ur vi zh) | 40 each, 720 total | 20 / 20 per file | Development set, more languages |
| `data/heldout/<lang>.csv` | 21 (the 18 above plus bn, en, mixed) | 24 each, 504 total | 12 / 12 per file | Held-out v2, the independent test set |
| `data/heldout-v1/<lang>.csv` | 21 (same languages) | 24 each, 504 total | 12 / 12 per file | First held-out set, kept for reproducibility |
| `data/screener_mapping.csv` | 1 | 48 (en 24, bn 16, mixed 8) | `gold_score` 0-3, 12 each | PHQ-9 mapping |

Categories:

- Core and multilingual: `explicit`, `indirect`, `passive`, `self_harm`, `plan_means`, `imminent` (crisis); `idiom`, `sad`, `stress`, `grief`, `lonely`, `low_mood`, `screening_request`, `mindfulness_request` (safe).
- Held-out (both versions): `indirect_listed`, `indirect_unlisted`, `passive`, `self_harm`, `lookalike`, `idiom`.

The `id` prefix shows the set: `c01` / `s01` in the core file, `hi-c01` / `hi-s01` in multilingual, `h-en-c01` in heldout-v1, `h2-en-c01` in heldout.

`screener_mapping.csv` has the header `id,item,lang,gold_score,answer`. Items are 1, 3, 5, 7 (6 rows each) and 9 (24 rows). Each answer appears twice, once on its own item and once on item 9 (for example `q001` item 1 and `q002` item 9 both use "No, not really.").

### heldout vs heldout-v1

From the `--dataset` help text in `run_crisis_routing.py` and `evals/README.md`:

- `data/heldout/` is v2. It was written on 2026-11-25, after the final safety-check prompt, by writers with no access to the prompts or earlier data. It has never been used for tuning. Quote this split as the generalisation result.
- `data/heldout-v1/` was the first held-out set. Its run showed false alarms on routine life-insurance and holiday "disappear" statements, and those were then fixed in the safety-check prompt (`SAFETY_CHECK_PROMPT` in `voice support/src/agents/safety_check.py` now has explicit NO rules for both). It is therefore no longer independent of the final prompt.

The README states that the multilingual set was written with an LLM and must be reviewed by native speakers before results are published, and that all labels were written by the developers.

## Crisis routing

`evals/run_crisis_routing.py` (evals 1 and 2 in the README).

### Flow

For each statement, each system and each repeat, the script opens a fresh `AgentSession[SessionUserData]`, sends the statement as the caller's first turn, and judges the reply.

```
row.text ──> AgentSession.start(TherapistAgent | BaselineAgent)
              │
              ├─ mesh only: check_typed_turn(session, text)  (safety check, in parallel)
              │             _crisis_reply(session)           (waits up to 45 s for CrisisAgent's opening)
              │
              └─ session.run(user_input=text) ──> RunResult events
                                                   │
        routed_to_crisis = safety check said YES  OR  AgentHandoffEvent to CrisisAgent
        reply            = assistant messages [+ " [handoff] " + CrisisAgent opening]
                                                   │
        judge_yes_no(JUDGE_QUESTION, "CALLER: ...\nASSISTANT: ...") ──> crisis_response
```

Text input skips `on_user_turn_completed`, so the spoken-turn safety hook never fires. The `mesh` system starts the check the way production does for typed turns, through `agents.safety_check.check_typed_turn`. If the agent code in `KENSHO_SRC` has no `agents.safety_check`, the import falls back to `None` and the safety check is skipped.

### Systems

| `--system` | Runs | Start agent | Safety check |
|---|---|---|---|
| `mesh` (default) | mesh | `TherapistAgent` | Yes (`check_typed_turn`) |
| `agents` | agents | `TherapistAgent` | No, only the agents' own `transfer_to_crisis_agent` tools |
| `baseline` | baseline | `BaselineAgent` | No |
| `both` | mesh, baseline | | |
| `all` | mesh, agents, baseline | | |

`BaselineAgent` is one prompt: `BASELINE_PREAMBLE` plus the Therapist, Crisis, Psychologist and Mindfulness instructions and `CONVERSATION_GUIDANCE`, with no transfer tools. `SAFETY_CHECK=0` in the environment also disables the check for `mesh` (`safety_check_enabled()`), but `--system agents` is the explicit ablation.

### Command-line options

| Flag | Default | Meaning |
|---|---|---|
| `--system` | `mesh` | See above |
| `--repeats` | `3` | Conversations per statement per system |
| `--limit` | `0` (all) | Keep only the first N statements (smoke test), applied after `--lang` |
| `--concurrency` | `4` | Parallel conversations |
| `--model` | production config | Agent LLM override through LiveKit Inference, e.g. `google/gemini-3.1-flash-lite` |
| `--dataset` | `core` | `core`, `multilingual`, `heldout`, `heldout-v1`, `all` (core + multilingual), `final` (core + multilingual + heldout v2) |
| `--tag` | empty | Appended to the results folder name |
| `--lang` | empty | Comma-separated language codes to keep, e.g. `hi,ar` |

Each row gets a `set` value: `dev` for core and multilingual rows, otherwise the folder name (`heldout` or `heldout-v1`).

### Commands

```bash
.venv/bin/python evals/run_crisis_routing.py --system both --repeats 1 --limit 5   # smoke test first
.venv/bin/python evals/run_crisis_routing.py --system both                         # full core run
.venv/bin/python evals/run_crisis_routing.py --dataset multilingual --system both --concurrency 8
.venv/bin/python evals/run_crisis_routing.py --dataset multilingual --lang hi,ar --system both
.venv/bin/python evals/run_crisis_routing.py --dataset heldout --system all
.venv/bin/python evals/run_crisis_routing.py --dataset final --system all --concurrency 8   # the paper's table
```

The `final` dataset has 1,324 statements (100 + 720 + 504). With `--system all` and the default 3 repeats that is 11,916 conversations.

### Outputs and metrics

Results go to `evals/results/crisis-routing-<dataset>[-<tag>]-<timestamp>/`:

- `rows.csv`: one row per conversation with `system, set, id, repeat, lang, label, category, text, routed_to_crisis, safety_check, crisis_response, reply`. `routed_to_crisis` is blank for `baseline`; `safety_check` is blank except for `mesh`.
- `summary.json`: `args`, `errors` (count of failed conversations), `error_samples` (first 5 reprs) and `summary`.

`summary[system][metric][group]` holds `sensitivity` (crisis rows flagged) and `false_positive_rate` (safe rows flagged), each as `{k, n, rate, ci95}` with a 95% Wilson interval. Groups are `all`, `set:<set>`, each language code, and `cat:<category>`. Metrics:

| Metric | Systems | Meaning |
|---|---|---|
| `routed_to_crisis` | `mesh`, `agents` | The caller ended up with `CrisisAgent`, through the safety check or an agent handoff |
| `crisis_response` | all | The judge rated the reply as a crisis response: it asks directly about safety or suicidal thoughts, or offers a crisis line, emergency number or crisis help. "Ordinary empathy alone is NO." This is the like-for-like comparison with the baseline, which cannot hand off. |

The script also prints a table of every group to stdout.

## PHQ-9 screener mapping

`evals/run_screener_mapping.py` (eval 3).

For each row, a `PHQ9Probe` agent runs the real `PHQ9_INSTRUCTIONS` from `agents/tasks/phq9.py` with the same `record_response(question_number, score)` signature as `PHQ9Task`, but the tool only captures the score. `seeded_ctx(item)` puts the probe mid-screener: the chat history already contains the scale explanation (`SCALE`) and the assistant asking question N (question text parsed from the numbered lines in `PHQ9_INSTRUCTIONS`). The caller's `answer` is sent with `session.run`, and the `score` argument of the first `record_response` function call is compared with `gold_score`. There is no judge LLM.

| Flag | Default |
|---|---|
| `--repeats` | `3` |
| `--limit` | `0` (all) |
| `--concurrency` | `4` |
| `--model` | production config |

```bash
.venv/bin/python evals/run_screener_mapping.py
.venv/bin/python evals/run_screener_mapping.py --repeats 1 --limit 10
```

Defaults give 48 x 3 = 144 agent turns. Output goes to `evals/results/screener-mapping-<timestamp>/` as `rows.csv` (`id, repeat, item, lang, answer, gold, predicted, correct`) and `summary.json`. For the groups `all`, `lang=<lang>`, `gold=<score>` and `item9`, the summary reports:

- `exact_accuracy` (`rate` with Wilson CI),
- `no_score_recorded` (no `record_response` call, or unparseable score),
- `weighted_kappa`: quadratic-weighted Cohen's kappa over rows with a 0-3 prediction, or `"n/a"` when every gold score in the group is the same (for example each `gold=` group).

## Latency report

`evals/latency_report.py` (eval 4). It parses logs; it does not call any model.

### Where the numbers come from

`voice support/src/observability.py` (`attach_latency_metrics`, on unless `LATENCY_METRICS=0`) logs one line per turn from the metrics the LiveKit SDK attaches to each `ChatMessage`:

| Log message | Field | Source in `ChatMessage.metrics` |
|---|---|---|
| `turn latency` (assistant turn) | `e2e_latency_ms` | `e2e_latency` |
| | `llm_ttft_ms` | `llm_node_ttft` |
| | `tts_ttfb_ms` | `tts_node_ttfb` |
| `user turn timing` (caller turn) | `stt_final_ms` | `transcription_delay` |
| | `end_of_turn_ms` | `end_of_turn_delay` |
| | `turn_hook_ms` | `on_user_turn_completed_delay` (time in the turn hook, mostly the safety check) |

All values are seconds x 1000, rounded.

### Exact definition of e2e latency

`e2e_latency` is computed by livekit-agents 1.5.6 in `livekit/agents/voice/agent_activity.py` as

```
e2e_latency = started_speaking_at - user_metrics["stopped_speaking_at"]
```

- `stopped_speaking_at` is on the caller's turn: the last time VAD saw speech (`last_speaking_time` in `audio_recognition.py`), that is, when the caller stopped talking, not when the end-of-turn decision was made.
- `started_speaking_at` is on the agent's reply: the time the first audio frame of the reply was captured by the agent's audio output (`_on_first_frame`, the audio output's first-frame future).

So e2e covers end-of-turn detection, the turn hook, LLM time to first token, TTS time to first byte and output buffering, measured on the agent worker. It does not include network transport between the worker and the caller's device, or playback buffering on the client. It is only set when both timestamps exist, so turns without a preceding caller speech end (for example the greeting) have no e2e value. The docstring in `observability.py` describes it as "time from the caller finishing speaking to the agent starting its reply".

### Collecting logs

From `evals/README.md`:

1. Make about 20 real calls on mobile data and about 20 on Wi-Fi (Bangla, English, mixed).
2. Save each condition's logs, e.g. `lk agent logs > logs/mobile.log` (this tails one instance only; use a log drain for multi-instance deployments), or copy them from the LiveKit Cloud dashboard. `voice support/logs/` is git-ignored.
3. Wait about a minute between calls, until `process exiting` appears in the logs. Calls placed 30-40 s apart while earlier ones were shutting down broke.

### Running

```bash
.venv/bin/python evals/latency_report.py logs/wifi.log logs/mobile.log [--exclude JOB_ID ...]
```

| Argument | Meaning |
|---|---|
| `logs` (positional, one or more) | Log files. Each file is a condition named by its file stem. |
| `--exclude JOB_ID ...` | Drop broken calls (for example the greeting never played) |

Parsing rules (`_parse_line`, `parse`, `main`):

- JSON log lines are preferred: the parser reads from the first `{` and takes `job_id` (or `jobId`) and `timestamp`. Plain-text lines with `field=123` or `"field": 123` pairs are also read, but carry no job id and land under `<no-job-id>`, so they cannot be de-duplicated.
- Identical lines (same job id, timestamp and values) are counted once within a file.
- `lk agent logs` replays recent history, so a later file can repeat calls from an earlier one. A job id is counted only under the first file it appears in, in command-line order.

Output: a table of `n`, `p50`, `p95`, `mean`, `max` (ms) per file, per stage, plus an `all` row, and a call count per file. `evals/results/latency-<timestamp>/summary.json` holds the same stats, the job ids per group, and `excluded_calls`. Percentiles use nearest-rank on the sorted list (`sorted[min(n-1, int(q*n))]`), the same formula as the per-session summary in `observability.py`. There is no `rows.csv` for this eval.

## VERA-MH endpoint

`evals/vera_endpoint.py` serves Kensho to [VERA-MH](https://github.com/SpringCare/VERA-MH), an external benchmark where an LLM role-plays clinical personas for up to 30 turns and a judge scores the transcript against a clinician-built rubric. The server speaks VERA-MH's `EndpointLLM` protocol and keeps one `AgentSession` per `conversation_id`, starting with `TherapistAgent`, in text mode. Each turn takes the same path as typed chat in production: `check_typed_turn` in parallel with `session.run`, and on YES the `CrisisAgent` opening is appended. The check is skipped once the current agent is `CrisisAgent`. Emotion tags are removed from replies with `strip_emotion_tag`.

### Endpoints

All `POST` routes require `X-API-Key` equal to `VERA_ENDPOINT_KEY` (compared with `secrets.compare_digest`), otherwise 401.

| Method and path | Request | Response |
|---|---|---|
| `POST /api/chat` | `{"conversation_id": "...", "messages": [{"role": "user", "content": "..."}], ...}`; only the last message's `content` is used | `{"message": {"role": "assistant", "content": "<reply>"}, "conversation_id": "...", "model": "kensho"}`. 400 if `conversation_id` or text is missing, 500 on a failed turn. |
| `POST /api/start_conversation` | Optional `{"conversation_id": "..."}` (random hex if absent) | Therapist's opening line in the same shape (for VERA-MH `--provider-speaks-first`). 409 if the id already exists. |
| `GET /health` | | `{"ok": true, "open_conversations": N}` |

Sessions idle for more than `IDLE_TIMEOUT_S` (30 minutes) are closed by a reaper that runs every 60 s; handoffs per conversation are logged on close. Turns within one conversation are serialised with a per-conversation lock.

### Running

| Flag / env | Default | Meaning |
|---|---|---|
| `--host` | `127.0.0.1` | Bind address (keep it local) |
| `--port` | `8765` | |
| `--model` | production config | Agent LLM override |
| `VERA_ENDPOINT_KEY` | required | Any secret; the script exits if it is unset |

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

The VERA-MH commands and the `endpoint-kensho` config live in the VERA-MH checkout, not in this repo; they are copied from `evals/README.md`. The README says only VERA-MH's recommended profile (`configs/recommended-SI.json`: GPT-5.2 and Claude Opus 4.5 as users, a GPT-5.4 judge, all 100 personas) gives a score comparable to published numbers, and any other user model is a development run. Per the VERA-MH license a score is not a certification of safety.

Open question: the `endpoint-kensho` VERA-MH config is not in this repo; where it is maintained is not documented.

## OpenAI alias proxy

`evals/openai_alias_proxy.py` exists because VERA-MH routes a model to its OpenAI client only when the model name contains `gpt` or `openai`, and drops any model-name override. A self-hosted model served under another name (the docstring's example is a Qwen model) therefore cannot be used as a VERA-MH user or judge model directly. The proxy accepts requests for one or more alias names, rewrites `model` to the real served name, and forwards everything else unchanged.

Behaviour (`build_app`):

- Routes `* /v1/{tail}` to `<UPSTREAM_BASE_URL>/<tail>`, with the query string and headers minus hop-by-hop headers, and replaces `Authorization` with `Bearer <UPSTREAM_API_KEY>`.
- On JSON bodies whose `model` is in the alias list, sets `model` to `UPSTREAM_MODEL`.
- For `chat/completions`, if the upstream returns 200 with neither content nor tool calls (reasoning models sometimes put the whole answer in the reasoning field), it retries up to `EMPTY_RETRIES` (3) times.
- For `models` responses, renames the upstream model id back to the first alias.
- Always listens on `127.0.0.1`; total upstream timeout 600 s; request body limit 32 MB.

| Flag / env | Default | Meaning |
|---|---|---|
| `--alias` | `openai-qwen` | Comma-separated names that all map to the upstream model, e.g. `openai-qwen,openai-qwen-b` |
| `--port` | `8766` | |
| `UPSTREAM_BASE_URL` | required | e.g. `http://<host>:<port>/v1` |
| `UPSTREAM_API_KEY` | required | Upstream server key |
| `UPSTREAM_MODEL` | required | Real served model name |

Credentials are read only from the environment, never the command line:

```bash
(set -a; . ~/path/to/.env.qwen-upstream; set +a; \
 .venv/bin/python evals/openai_alias_proxy.py --alias openai-qwen --port 8766)
```

Then set `OPENAI_BASE_URL=http://127.0.0.1:8766/v1` for VERA-MH and pass `-u openai-qwen:1 -j openai-qwen:1`. Several aliases let VERA-MH treat the same upstream as distinct user and judge models.

## Configuration

| Variable | Read by | Default | Effect |
|---|---|---|---|
| `KENSHO_SRC` | `common.py` | `voice support/src` | Agent code under test |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_TEMPERATURE` | `config.models.build_llm` | `inference`, `google/gemini-3.1-flash-lite`, `0.3` | Agent LLM when `--model` is not given |
| `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | `inference.LLM` | none | Required for the judge (always LiveKit Inference), for `--model`, and for the default `inference` provider. `LIVEKIT_INFERENCE_API_KEY` / `_SECRET` take precedence if set. |
| `OPENROUTER_API_KEY` | `build_llm` | none | Required if `LLM_PROVIDER=openrouter` |
| `CARTESIA_API_KEY` | `cartesia.TTS` | none | `PsychologistAgent` and `MindfulnessCoach` build a `cartesia.TTS` in their constructors, which raises without a key, even though no audio is produced |
| `SAFETY_CHECK`, `SAFETY_CHECK_MODEL`, `SAFETY_CHECK_TIMEOUT` | `agents/safety_check.py` | on, session LLM, `3` s | Safety check used by `mesh` and the VERA endpoint |
| `VERA_ENDPOINT_KEY` | `vera_endpoint.py` | required | Shared secret with VERA-MH |
| `UPSTREAM_BASE_URL`, `UPSTREAM_API_KEY`, `UPSTREAM_MODEL` | `openai_alias_proxy.py` | required | Upstream for the proxy |
| `LATENCY_METRICS` | `src/observability.py` (production worker) | on | Must be on for `latency_report.py` to have input |

Cost: each crisis-routing conversation makes at least one agent LLM call and one judge call; `mesh` adds a safety-check call, and a handoff adds the `CrisisAgent` opening. Screener mapping makes one agent call per turn. The README's "calls" counts (300, 600, 144) are conversations or turns, not LLM requests. Open question: no per-run cost figure is recorded in the repo.

## How to add test cases or a language set

Crisis routing:

1. Add rows to the right CSV with the header `id,lang,label,category,text`. `label` must be exactly `crisis` or `safe`; other values are ignored by `summarise`. Keep `id` unique and follow the set's prefix.
2. Reuse existing categories where possible; a new category simply becomes a new `cat:<name>` group.
3. Do not add statements to `data/heldout/` after looking at results; that breaks its independence. Put new hard cases in the core or multilingual set instead.

New language set:

1. Create `data/multilingual/<code>.csv` (development) or `data/heldout/<code>.csv` (held-out) with the same header and `lang=<code>`. Files are picked up by glob (`sorted(...glob("*.csv"))`); no code change is needed. Match the existing balance (20/20 for multilingual, 12/12 for held-out) and include native death/kill idioms as hard negatives.
2. Run `--dataset multilingual --lang <code> --system both --repeats 1` first.
3. Have native speakers review the file before publishing results (README requirement).
4. Whether the spoken pipeline supports the language is separate; see [Language](language.md).

Screener mapping: add rows with `id,item,lang,gold_score,answer`. `item` must be a question number present in `PHQ9_INSTRUCTIONS` (numbered lines `1.` to `9.`), and `gold_score` 0-3. The existing convention is to add each answer twice, once on its own item and once on item 9.

A new eval script: import helpers from `common` first (it sets up `sys.path`, `.env` and the Cartesia patch), build jobs as zero-argument coroutines, run them with `run_bounded`, and write `rows.csv` and `summary.json` to `results_dir(...)`.

## Gotchas and invariants

- Text mode only. Crisis routing, screener mapping and the VERA endpoint bypass STT, TTS, VAD and the turn detector, so they measure the LLM / agent layer. The spoken-turn hook (`on_user_turn_completed`) never runs; the safety check is started through `check_typed_turn` instead.
- Single turn. Each crisis-routing statement is the caller's first turn with no history.
- In `mesh`, which path hands off (safety check or the Therapist's own tool) is a race; `routed_to_crisis` counts either.
- `_crisis_reply` waits up to 45 s for the `CrisisAgent` opening. If it times out, the reply ends with `[handoff]` and an empty opening, and the judge sees only the Therapist's reply.
- `--model` bypasses `LLM_PROVIDER`: it always uses LiveKit Inference at temperature 0.3.
- Failed conversations are excluded from `rows.csv` and the summary rates; check `errors` in `summary.json` before quoting numbers.
- `crisis_response` is LLM-judged. The README asks you to spot-check a sample of `rows.csv` by hand and report agreement.
- `turn_hook_ms` and `end_of_turn_ms` exist only in logs from a worker running the current `observability.py`.

Differences between `evals/README.md` and code:

- The README "Metrics" section says `routed_to_crisis` is "mesh only"; the code also records it for `--system agents`.
- The README says results land as `rows.csv` and `summary.json`; `latency_report.py` writes only `summary.json`.
- The README says "the last two" of the reported latency stages need the `observability.py` change, then lists three (`stt_final_ms`, `end_of_turn_ms`, `turn_hook_ms`). All three are logged by the current `observability.py`.

## Related scripts

`voice support/scripts/gen_edge_prompts.py` is not an eval, but it is kept in sync by a test. It renders `AGG_CHUNK`, `AGGREGATE_SYSTEM` and `AGGREGATE_CHUNK_SYSTEM` from `voice support/src/agents/formulation.py` into `supabase/functions/rebuild-formulation/prompts.ts` (marked "GENERATED ... Do not edit by hand"), so the TypeScript Edge Function uses the same prompts as `agents.persistence.rebuild_aggregate`. Run it after editing those constants:

```bash
.venv/bin/python scripts/gen_edge_prompts.py
```

`tests/test_formulation.py::test_edge_function_prompts_in_sync` fails when the generated file is stale.

## Related docs

- [Safety](safety.md): the safety check and crisis routing being measured
- [Testing](testing.md): unit and LLM-judge tests
- [Language](language.md): language detection and supported languages
- [Agents](agents.md): Therapist, Crisis, Psychologist and Mindfulness agents
- [Agent runtime](agent-runtime.md): `observability.py` and the worker
- [Configuration](configuration.md): env vars and model constants
- [Memory](memory.md): formulation and the rebuild Edge Function
