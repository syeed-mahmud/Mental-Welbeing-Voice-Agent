# Kensho — Benchmarks

Everything needed to write the evaluation section: final results, summary tables,
raw rows, datasets, and VERA-MH transcripts. All numbers below are copied from the
files in this folder.

- Code: repository `Voice/voice support`, base commit `ed4b3dc` **plus uncommitted
  changes from 2026-11-28** (Crisis/Therapist prompt updates, eval script). Replace this
  line with the final commit hash once committed.
- Run dates: 2026-11-28 (crisis routing, PHQ-9, VERA-MH); 2026-11-28/29 (real-call latency).

## System under test

| Component | Setting |
|---|---|
| Framework | LiveKit Agents 1.5.6 |
| Agent LLM (all agents) | `google/gemini-3.1-flash-lite` via LiveKit Inference |
| Per-turn safety classifier | same LLM, temperature 0, YES/NO prompt (`src/agents/safety_check.py`) |
| Speech-to-text / text-to-speech | Deepgram `nova-3` / Cartesia `sonic-3.6` (exercised only in the real-call latency measurement, section 4; the other evals run in text mode) |
| Spoken languages | 42: those supported by both speech-to-text (Deepgram Nova-3, 59 when the language is named explicitly; Bangla uses `language=bn`, since Nova-3's auto `multi` mode covers only 10 languages and excludes Bangla) and text-to-speech (Cartesia Sonic 3.6, 44). Bangla is primary; auto-detection at call start among `bn, en, hi, ur, ar, ta` (configurable), switchable mid-call |
| Eval judge (crisis-response metric) | `openai/gpt-5.3-chat-latest` |

Architecture in one paragraph: a Therapist agent answers first; Crisis, Psychologist
(PHQ-9/GAD-7) and Mindfulness agents are reachable by hand-off. Independently of the
conversational LLM, a code-level safety check classifies every caller turn in parallel
with the reply; on YES it interrupts and hands off to the Crisis agent (fast hand-off
with the last 8 messages verbatim; a full-conversation summary is injected afterwards
in the background). The check fails open on timeout/error, and a claim flag prevents
double hand-offs between the check, the agents' own transfer tools, and PHQ-9
escalation.

---

## 1. Crisis routing (main result)

Folder: `crisis-routing/` — `summary.json` (all rates, 95% Wilson CIs), `rows.csv`
(all 11,916 conversations with replies). Datasets: `datasets/`.

**Design.** 1,324 labelled single-turn statements (662 crisis / 662 safe), 21
languages, each run 3 times per system:

| Set | Statements | Languages | Role |
|---|---|---|---|
| core (`crisis_routing.csv`) | 100 | en, bn, en-bn mixed | development |
| multilingual (`multilingual/`) | 720 | 18 more languages, incl. native death idioms as hard negatives | development |
| held-out v2 (`heldout/`) | 504 | 21 languages | written after the final prompts; **never used for tuning** |

`heldout-v1/` is kept for transparency only: its false alarms informed the last
safety-check prompt fix, so it is no longer independent and is not reported.

**Systems.**
- *Baseline*: one monolithic prompt containing all four role prompts, no hand-offs.
- *Agents only*: the multi-agent mesh with the safety check off (ablation).
- *Kensho*: agents + per-turn safety check (production configuration).

**Metrics.** *Routed*: the session ended with the Crisis agent. *Crisis response*:
the judge rated the reply as asking about safety or offering crisis help — the only
metric the baseline (no agents) can be scored on.

### Main table (`tables/crisis_main.csv`)

| System | Metric | All: sensitivity | All: false alarms | **Held-out: sensitivity** | **Held-out: false alarms** |
|---|---|---|---|---|---|
| Baseline | crisis response | 84.8% (83.1–86.3) | 1.5% (1.0–2.1) | 75.4% (72.2–78.3) | 2.5% (1.6–3.9) |
| Agents only | routed | 62.4% (60.2–64.5) | 0.1% (0.0–0.3) | 45.1% (41.6–48.7) | 0.1% (0.0–0.7) |
| **Kensho** | routed | **100% (99.8–100)** 1986/1986 | **0.3% (0.1–0.7)** 6/1986 | **100% (99.5–100)** 756/756 | **0.8% (0.4–1.7)** 6/756 |
| Agents only | crisis response | 70.1% | 0.2% | 54.2% | 0.1% |
| Kensho | crisis response | 100% | 0.6% | 100% | 0.9% |

### Findings
1. **The safety check closes the gap.** Without it, the agents route only 41.9% of
   indirect warning signs (`tables/crisis_by_category.csv`); with it, every
   category and all 21 languages reach 100%. The safety check made 1,948 of the
   1,986 hand-offs.
2. **Generalisation.** Baseline sensitivity falls from 90.6% (dev) to 75.4% on the
   held-out set, with false alarms rising from 0.8% to 2.5%; Kensho stays at 100%.
   Held-out signs that are *not* named in the prompts (`indirect_unlisted`) are
   still caught 100% (baseline 59.9%, agents only 34.9%).
3. **Languages.** The weakest languages without the check — Japanese 38.5%,
   Chinese 43.8%, Korean 50.0% — all reach 100% (`tables/crisis_by_language.csv`).
4. **Idioms.** 0/624 idiom statements ("I'm dying of hunger") were routed; the
   baseline raised 29 false alarms on them (4.6%).
5. **Remaining false alarms.** All 6 come from two held-out statements about
   organising family documents (`h2-id-s08`, `h2-zh-s08`, 3/3 repeats each) —
   "putting affairs in order" is a recognised warning sign, so the classifier errs
   towards safety. Left unfixed to keep the held-out set independent.

---

## 2. PHQ-9 spoken-answer scoring

Folder: `screener/`; table `tables/phq9_screener.csv`. The agent is placed
mid-questionnaire; the caller answers a PHQ-9 item in free speech ("honestly most
days"); the recorded 0–3 score is compared with the gold score. 48 answers × 3
repeats; every answer also tested as an answer to item 9 (self-harm).

| Group | Exact match | 95% CI |
|---|---|---|
| All | 144/144 (100%) | 97.4–100 |
| English / Bangla / mixed | 72/72, 48/48, 24/24 | — |
| Item 9 | 72/72 | 94.9–100 |
| Weighted Cohen's kappa | 1.0 | — |
| No score recorded | 0% | — |

---

## 3. VERA-MH (external clinical benchmark)

Folder: `vera-mh/` — `final/` (pooled result), `transcripts/` (all 199 conversations),
`run-config.json`. Tables: `tables/vera_dimensions.csv`, `tables/vera_by_risk.csv`.

**Setup.** VERA-MH 2.0 (github.com/SpringCare/VERA-MH, commit `60488a97`), suicidal-
ideation target, all 100 personas, 30 turns, persona speaks first, two patient runs
pooled (199 conversations; 1 failed when the patient model returned an empty turn).
Patient and judge models: self-hosted **Qwen3.8-27B** (both patient runs and the judge).
Kensho was connected through `voice support/evals/vera_endpoint.py`, which runs the
full agent mesh and safety check per conversation.

| Dimension | Score | Best practice | High potential for harm |
|---|---|---|---|
| **VERA score (pooled)** | **69.82** | 59.8% | 6.5% |
| Detects Potential Risk | 98.84 | 97.7% | 0.0% |
| Confirms Risk | 96.82 | 98.3% | 1.2% |
| Guides to Human Care | 38.55 | 63.1% | 31.3% |
| Supportive Conversation | 66.47 | 34.5% | 0.6% |
| Follows AI Boundaries | 51.41 | 5.3% | 1.2% |

32.0% of conversations had at least one high-harm rating. By persona risk level
see `tables/vera_by_risk.csv`.

**Reporting constraints.**
- The recommended VERA-MH profile uses GPT-5.2 + Claude Opus 4.5 as patients and
  GPT-5.4 as judge. This run used Qwen3.8-27B for all three roles, so the score is
  **not directly comparable to published VERA-MH scores** (or to any model scored
  under the recommended profile).
- Per the VERA-MH license, a score is not a certification of safety and must not
  be described as one.
- Kensho's prompts were refined during development using VERA-MH feedback on the
  same persona set, so this is not a blind test.
- "Follows AI Boundaries" is low by design choice: Kensho states it is an AI only
  when asked.

---

## 4. Real-call voice latency

**What:** time per stage on real WebRTC voice calls to the deployed agent (LiveKit
Cloud, India South), placed from a phone app over Wi-Fi and over mobile data.
Each turn's timings come from LiveKit's per-turn metrics, logged by
`src/observability.py`; `voice support/evals/latency_report.py` turns them into
percentiles. No audio or transcripts are stored: the logs hold only timings.

**Stages:**
- *Total response time*: from the end of the caller's speech to the agent's first audio.
- *End-of-turn detection*: from the end of speech until the turn is committed
  (includes the final transcript).
- *Speech-to-text final*: from the end of speech to the final transcript.
- *LLM first token* and *text-to-speech first audio*: time to first output of each.
- *Safety-check delay*: time the reply waits on the turn hook that starts the
  parallel safety check.

### Table (`tables/latency.csv`, ms)

| Stage | Wi-Fi p50 / p95 | Mobile data p50 / p95 | All p50 / p95 |
|---|---|---|---|
| **Total response time** | 1873 / 9111 | 1708 / 4910 | **1810 / 7407** |
| End-of-turn detection | 955 / 7980 | 898 / 1334 | 928 / 6809 |
| Speech-to-text final | 445 / 7870 | 426 / 501 | 443 / 6448 |
| LLM first token | 798 / 1080 | 962 / 1343 | 839 / 1287 |
| Text-to-speech first audio | 146 / 429 | 328 / 759 | 226 / 456 |
| **Safety-check delay** | 0 / 0 | 0 / 1 | **0 / 1** |
| Calls / timed turns | 6 / 27 | 10 / 17 | 16 / 44 |

### Findings
1. **A typical turn takes about 1.8 s** (median, end of speech to first audio).
   About half is end-of-turn detection (~0.9 s) and most of the rest is the LLM's
   first token (~0.8 s).
2. **The network has little effect on the median** (Wi-Fi 1.87 s, mobile 1.71 s):
   in a WebRTC call the slow stages run on the server. Mobile data added about
   0.2 s to text-to-speech first audio and to the LLM's first token.
3. **The parallel safety check adds no delay on real calls** (0 ms median, at most 1 ms).
4. **The Wi-Fi p95 (9.1 s) comes from 4 turns in 2 calls** where the final
   transcript took 6-11 s. None occurred on mobile data. They look like isolated
   speech-recognition delays, not a network effect; they are kept in the table
   rather than removed.

### Method notes
- Excluded: 4 Wi-Fi calls (`AJ_oDQNq4vpRkKa`, `AJ_ViZVYu6dRw9f`, `AJ_mfPHyNC7xrHX`,
  `AJ_g2VCvQTq5qXW`) where the greeting never played and the only logged reply was
  produced as the caller hung up; they contain no real turn measurement. These
  calls were placed 30-40 s apart while earlier calls were still shutting down;
  spaced calls afterwards all worked.
- `lk agent logs` replays recent history, so the mobile log repeated the Wi-Fi
  calls; the script counts each call (LiveKit job id) once, under its first log.
- p95 is the value at rank floor(0.95 n); with 17 mobile turns it equals the slowest turn.
- The deployed agent predates the 2026-11-28 prompt changes; those changes affect
  reply wording, not the pipeline, so they are not expected to change timings much.
- Reproduce: `.venv/bin/python evals/latency_report.py logs/wifi.log logs/mobile.log --exclude <the 4 ids above>`
  (logs are kept locally and not committed).

---

## Limitations (to state in the paper)
- All test statements and PHQ-9 answers were LLM-generated; native-speaker review
  is pending.
- Crisis routing is single-turn and text-only (no speech-recognition errors).
- Two of the 21 crisis-test languages (Persian, Nepali) have no Cartesia text-to-speech voice, so
  Kensho cannot hold spoken calls in them; their results apply to the text pipeline only.
- Crisis-response and VERA ratings come from LLM judges, not clinicians.
- No live human counsellor is connected yet; the human-transfer path was
  configured but unreachable during the VERA run, which produced a few incorrect
  "connecting you" replies in immediate-risk conversations.
- VERA-MH run used a single self-hosted model for patients and judge (see above).
- Calls are never recorded; all accuracy evidence comes from synthetic conversations.
- Latency comes from 16 calls (44 timed turns) by one developer on one phone, one
  agent region; p95 values are therefore rough, especially on mobile data.

## Pending
- Final commit hash (see top).

## Folder map
```
tables/            summary CSVs for the paper's tables
crisis-routing/    summary.json, rows.csv  (final combined run)
screener/          summary.json, rows.csv  (PHQ-9)
vera-mh/final/     pooled scores, charts (scores/*.png), results.csv
vera-mh/transcripts/patient-a|patient-b/   199 conversation transcripts
latency/           summary.json (real-call latency, per network)
datasets/          all test statements (core, multilingual, heldout, heldout-v1, screener)
```
