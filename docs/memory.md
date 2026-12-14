# Cross-session memory

This document describes how Kensho remembers a caller between calls: what the voice worker loads from Supabase when a call starts, how that context is injected into the entry agent's prompt, what is written back when the call ends (session row, transcript, embeddings, screeners, safety plan, per-session note, aggregate case formulation), how the formulation is rebuilt after a session is deleted, how semantic recall works mid-call, and what happens when any of the backing services are unavailable. Table-level detail lives in [Data model](data-model.md).

## Overview

Memory has four layers, from rawest to most condensed:

| Layer | Table | Written by | Read back into a call by |
| --- | --- | --- | --- |
| Transcript turns | `messages` (with `embedding` vector) | worker, at session end | `recall_episodic_memory` tool (semantic search) |
| Session metadata | `sessions` | worker, at start (insert) and end (finalize) | hydration (`recent_session_summaries`, last 3) |
| Per-session note | `session_notes` (one row per session) | worker, at session end | hydration fallback only (when no formulation exists) |
| Aggregate case formulation | `case_formulations` | worker after each session; `rebuild-formulation` edge function after a delete | hydration, every call |

Screener results (`screeners`) and the caller's profile (`profiles`) are also hydrated. Safety plans and appointments are written but not read back into the prompt.

The key design rule (see the module docstring in `voice support/src/agents/formulation.py`): a session note is generated from one session's transcript only, and the aggregate formulation is regenerated from scratch from all surviving notes. It never reads the previous formulation. Deleting a session therefore removes its content from memory with one note delete plus one rebuild. The earlier chained design (`F_n = LLM(F_n-1, transcript_n)`) was replaced for this reason; `voice support/scripts/backfill_session_notes.py` migrates data from it.

Anonymous calls (no verified user id, or no `profiles` row, or storage disabled) have no memory: nothing is loaded and nothing is written.

## Key modules

| Path | Role |
| --- | --- |
| `voice support/src/agents/hydration.py` | `identify_caller`, `hydrate_userdata`, `_recover_formulation`, `build_initial_chat_ctx`, `_format_sessions_summary`, `note_agent_entry` |
| `voice support/src/agents/persistence.py` | `flatten_chat_history`, `persist_session_end`, `rebuild_aggregate` |
| `voice support/src/agents/formulation.py` | LLM calls: `generate_session_note`, `generate_aggregate_formulation`, `extract_personal_facts`, `generate_top_concern`, `merge_people`; prompt constants |
| `voice support/src/embedding.py` | `embed_texts` for message vectors and recall queries |
| `voice support/src/storage/supabase.py` | Typed Supabase CRUD wrappers (service-role client) |
| `voice support/src/storage/types.py` | Row dataclasses (`Profile`, `Session`, `Message`, `SessionNote`, `CaseFormulation`, ...) |
| `voice support/src/config/userdata.py` | `SessionUserData`, the per-call state object that hydration fills and persistence drains |
| `voice support/src/agents/tools.py` | `recall_episodic_memory` / `_recall_memory`, `update_profile`, `switch_language` (writes `preferred_language`), appointment insert |
| `voice support/src/sanitize.py` | `sanitize_untrusted_text`, `wrap_untrusted_block` used before stored text re-enters a prompt |
| `supabase/functions/rebuild-formulation/index.ts` | Edge function that rebuilds the formulation after a session delete |
| `supabase/functions/rebuild-formulation/prompts.ts` | Generated copy of the aggregate prompts (from `voice support/scripts/gen_edge_prompts.py`) |
| `frontend/src/lib/profile.ts` | Web app reads, `deleteSession` (calls `delete_session_cascade` then the edge function) |

## Lifecycle

```
 browser                     token API (src/api.py)          voice worker (src/agent.py)                 Supabase
 -------                     ----------------------          ---------------------------                 --------
 sign in (anon key) ───────────────────────────────────────────────────────────────────────────────────▶ auth
 POST /api/livekit-token ──▶ verify Supabase JWT,
                             identity = auth.users.id ──────▶ identify_caller(participant)
                                                              hydrate_userdata  ── 5 parallel reads ───▶ profiles, case_formulations,
                                                                  │                                      sessions (3), screeners x2
                                                                  ├─ no formulation? _recover_formulation ▶ session_notes
                                                                  │     (seed from last 5 notes, background rebuild_aggregate)
                                                                  └─ audit "profile.hydrated" ───────────▶ audit_log
                                                              create_session ───────────────────────────▶ sessions (insert)
                                                              build_initial_chat_ctx → TherapistAgent(chat_ctx)
                              ── call in progress ──
                                                              recall_episodic_memory → embed query
                                                                  → match_messages RPC ─────────────────▶ messages (vector search)
                                                              update_profile / switch_language ─────────▶ profiles (update)
                              ── call ends (_on_session_end) ──
                                                              persist_session_end:
                                                                1 insert_messages ──────────────────────▶ messages
                                                                2 embed_texts + update_message_embeddings ▶ messages.embedding
                                                                3 insert_screener (phq9, gad7) ──────────▶ screeners
                                                                4 insert_safety_plan ───────────────────▶ safety_plans
                                                                5 session note + people ────────────────▶ session_notes (upsert)
                                                                  rebuild_aggregate ─ set_formulation_if_current RPC ▶ case_formulations
                                                                6 top_concern (LLM or heuristic)
                                                                7 finalize_session ─────────────────────▶ sessions (update)
                                                                audit rows for each PHI write ──────────▶ audit_log
 profile page: delete session
   rpc delete_session_cascade ─────────────────────────────────────────────────────────────────────────▶ deletes session data,
                                                                                                          wipes case_formulations
   functions.invoke('rebuild-formulation') ──▶ edge function: rebuild from surviving notes ─────────────▶ case_formulations
```

## Session start: hydration

Entry point: `voice_support` in `voice support/src/agent.py` calls `identify_caller(participant)`, then `hydrate_userdata(user_id=...)`, then (if a user id survived) `storage.create_session(...)`, and finally `build_initial_chat_ctx(userdata)` to seed the `TherapistAgent`.

### Identifying the caller

`identify_caller` trusts only `participant.identity`, and only if it matches a UUID regex. The token-mint service (`voice support/src/api.py`) sets that identity to the Supabase `auth.users.id` after verifying the caller's JWT. `participant.metadata` is deliberately ignored because the client can set it. Anything else (for example the LiveKit Agent Console's identity) returns `None` and the call runs anonymously.

### What is loaded

`hydrate_userdata` returns immediately with defaults if `user_id is None` or `storage.is_enabled()` is false. Otherwise it runs five reads concurrently with `asyncio.gather`:

| Read | Storage function | Lands in `SessionUserData` |
| --- | --- | --- |
| Profile | `get_profile` (`profiles`, `id = user_id`) | `caller_name`, `caller_email`, `age`, `gender`, `detected_language` (from `preferred_language`, default `"en"`), `caller_timezone` (from `timezone`, unless it is `"UTC"` or invalid), `voice_overrides` (non-empty string values of `voice_preferences`) |
| Active formulation | `get_active_formulation` (`case_formulations`, `is_active = true`) | `case_formulation` (`text`), `known_people` (`family_members` column) |
| Recent sessions | `recent_session_summaries(limit=3)` (`sessions` with non-null `ended_at`, newest first) | `recent_sessions`, `recent_sessions_summary` |
| Last PHQ-9 | `latest_screener(..., "phq9")` (completed only) | `last_phq9` (`ScreenerSnapshot`) |
| Last GAD-7 | `latest_screener(..., "gad7")` (completed only) | `last_gad7` |

If the profile read returns nothing, `user_id` is reset to `None` and the call is treated as anonymous (no session row, no persistence). Profiles are expected to be created by the `handle_new_user` trigger at sign-up (referenced in comments; not in the repo).

Screener severities are stored with underscores (`moderately_severe`) to satisfy a DB CHECK constraint; `_latest_snapshot` converts them back to the spoken form. `insert_screener` does the reverse.

After the reads, an `audit_log` row with `action="profile.hydrated"` records which categories were read.

### Formulation recovery

If there is no active formulation, `_recover_formulation` runs. This normally means a session was just deleted (the delete wipes the formulation and the edge function is still rebuilding) or an earlier rebuild failed. It:

1. Lists all `session_notes` for the user. If there are none, returns (first-time caller).
2. Starts `persistence.rebuild_aggregate(user_id)` as a background task (strong reference held in `_background_rebuilds`).
3. Sets `userdata.case_formulation` to the last `_FALLBACK_NOTES` (5) note summaries, oldest first, and `known_people` to `merge_people` over all notes.

The call is never delayed by the rebuild.

### Session timing

`_format_sessions_summary` turns the recent session rows into sentences computed in code: the current local time, how long ago the last call ended (`_ago`), and one line per session with a caller-local date (`_when`), the agents traversed, and the sanitized `top_concern`. The docstring explains why: given raw UTC timestamps, the model guessed wrong about elapsed time. If no valid caller timezone is known it uses UTC and says so (`"UTC — caller timezone unknown"`).

The browser usually sends its `user_tz` participant attribute after hydration, so `build_initial_chat_ctx` re-renders the summary from `userdata.recent_sessions` with whatever `caller_timezone` is known at that point.

### What is injected into the prompt

`build_initial_chat_ctx` builds a `ChatContext` with at most one system message, `"Returning caller context:"`, whose body is wrapped by `wrap_untrusted_block` (a notice plus `[BEGIN CALLER DATA]` / `[END CALLER DATA]` fences). Sections, in order, each only if present:

| Section | Source | Sanitization (`sanitize_untrusted_text`) |
| --- | --- | --- |
| `Caller's name: ...` | `caller_name` | 80 chars, single line |
| People the caller has mentioned (use naturally, do not recite) | `known_people` | name 60, relation 60, notes 200, single line |
| Case formulation (do not recite back) | `case_formulation` | 4000 chars |
| Session timing and recent sessions | `_format_sessions_summary` | `top_concern` 160 chars, single line |
| Most recent completed screeners | `last_phq9`, `last_gad7` | numeric / internal values |

New callers get an empty `ChatContext`. Only the entry `TherapistAgent` is constructed with this context; `TherapistAgent.on_enter` treats the caller as returning when `case_formulation`, `last_phq9` or `last_gad7` is set and adjusts its greeting. The Psychologist reads `last_phq9` / `last_gad7` directly from userdata in its own `on_enter`.

Open question: whether specialist agents (crisis, mindfulness, psychologist) see this system message after a handoff depends on how handoffs pass `chat_ctx`; see [Agents](agents.md).

## During the call

- `note_agent_entry` (called from each agent's `on_enter`) appends to `userdata.agents_traversed`, skipping consecutive duplicates.
- `update_profile` (Therapist, Psychologist) writes `full_name`, `age`, `gender`, `email`, `preferred_language` to `profiles` through `storage.upsert_profile_fields`, which has its own allowlist (`full_name`, `phone`, `email`, `age`, `gender`, `preferred_language`, `timezone`). Free-text values are sanitized on write because they re-enter later prompts.
- `switch_language` persists `preferred_language` so the next call starts in that language.
- The appointment tool inserts an `appointments` row and an `appointment.requested` audit row after the scheduling webhook succeeds.
- Mood score, top concern, preferred provider, screener results and the safety plan accumulate in `SessionUserData` and are written only at session end.

Nothing from the current call is in `messages` until the call ends, so recall only ever searches prior sessions.

### Semantic recall

`recall_episodic_memory(query)` in `voice support/src/agents/tools.py` is registered on the `TherapistAgent` only. Its logic is in `_recall_memory`:

1. Returns a fixed explanatory string if the caller is anonymous, if embedding or storage is disabled, or if the query is empty.
2. Truncates the query to `_RECALL_QUERY_MAX` (500) chars and embeds it with `embedding.embed_texts`.
3. Calls `storage.match_messages(user_id, vector, match_count=5, min_similarity=0.7)`, which invokes the `match_messages` RPC with `p_user_id`, `p_query_embedding`, `p_match_count`, `p_min_similarity`.
4. Formats each match as `[YYYY-MM-DD] Caller|Counselor: text`, truncated to `_RECALL_MAX_CHARS_PER_MATCH` (280) chars, followed by an instruction to paraphrase rather than recite.

The RPC definition is not in the repo (the storage docstring refers to "migration 03"). Open question: the exact similarity metric and whether the RPC filters by role or session.

Note that recall output is returned as a tool result and is not passed through `sanitize_untrusted_text`.

## Session end: persistence

`_on_session_end` in `voice support/src/agent.py` computes `duration_seconds` (from the session report, falling back to `time.time() - userdata.session_started_at`) and calls `persist_session_end(..., end_reason="completed")`. It is a no-op without both `session_id` and `user_id`.

Steps, in order (`persist_session_end`):

1. **Messages.** `flatten_chat_history` keeps only `user` and `assistant` message items with non-empty text, strips the leading voice-emotion tag from assistant text (`strip_emotion_tag`), and assigns `seq` (turn index; bulk inserts share one `created_at` default, so `seq` is the stable ordering key) plus `created_at` from the item's epoch timestamp. System messages (including the injected returning-caller context), tool calls and handoff events are dropped. `agent_name` is left null. Rows go to `storage.insert_messages`.
2. **Embeddings.** If messages were inserted and `embedding.is_enabled()`, all inserted contents are embedded in batches of `_BATCH_SIZE` (256) and written one row at a time, concurrently, with `update_message_embeddings`. On failure rows stay unembedded.
3. **Screeners.** For PHQ-9 and GAD-7 results that have any responses, `insert_screener` stores responses, and total/severity only if completed. PHQ-9 also stores `suicidal_ideation`.
4. **Safety plan.** If any of the four lists has content, `insert_safety_plan` inserts a new version with `is_active=true`. A `safety_plans_single_active` trigger (not in repo) deactivates the previous one.
5. **Session note and aggregate.** If there were transcript rows and `formulation.is_enabled()`, `generate_session_note` and `extract_personal_facts` run concurrently on this session's rows only. If a note was produced it is upserted into `session_notes` (`on_conflict="session_id"`), then `rebuild_aggregate(user_id)` runs.
6. **Top concern.** If no agent set `userdata.top_concern`, `generate_top_concern` produces a 4 to 8 word title (capped at 60 chars) from the first 20 turns, or falls back to `_heuristic_top_concern` (`"Crisis support"`, `"Screening — PHQ-9: ..."`, `"Mindfulness and grounding"`, or `None`).
7. **Finalize.** `finalize_session` sets `ended_at` to `"now()"` plus `duration_seconds`, `agents_traversed`, `detected_language`, `end_reason`, `mood_score`, `top_concern`, `preferred_provider`.

Each PHI write is followed by an `audit_log` row (`messages.persisted`, `screener.persisted`, `safety_plan.persisted`, `session_note.persisted`, `case_formulation.rebuilt`) with `purpose="end-of-session persistence"` and the session id in `metadata`.

### Rebuilding the aggregate (`rebuild_aggregate`)

Up to `_REBUILD_ATTEMPTS` (3) times:

1. Read all `session_notes` for the user, oldest first, and remember their ids.
2. No notes: target is `text=None`, `people=[]` (clears the formulation).
3. Otherwise, if formulation is disabled return `False`; call `generate_aggregate_formulation` on the summaries; if it returns nothing, return `False` without touching storage; merge people with `merge_people`.
4. Call `storage.set_formulation_if_current(user_id, text, known_people, note_ids)`, which invokes the `set_formulation_if_current` RPC. The storage docstring says it runs as one locked transaction that also serializes with `delete_session_cascade` and writes only if the user's current note ids equal `note_ids`. `True` means written; `False` means the note set changed, so retry; `None` means storage failure, so stop.

Because a delete wipes the formulation before any rebuild, a failed rebuild can leave the caller with no formulation, never with deleted content. The next call's `_recover_formulation` then fills the gap.

## The case formulation

A 4 to 8 sentence third-person prose summary of the caller (who they are, the pattern across sessions, strengths and supports, active risks, treatment direction), written so a returning therapist can read it in about thirty seconds. Prompts: `AGGREGATE_SYSTEM`, `AGGREGATE_CHUNK_SYSTEM`, `SESSION_NOTE_SYSTEM` in `voice support/src/agents/formulation.py`. The prompts forbid markdown, diagnoses and invented details; session notes also forbid direct quotes and per-item screener answers.

`generate_aggregate_formulation` sends up to `_AGG_CHUNK` (60) notes in one call. Beyond that it condenses chunks of 60 concurrently with `AGGREGATE_CHUNK_SYSTEM` (map) until the list fits, then runs `AGGREGATE_SYSTEM` (reduce). Any failed chunk aborts the whole rebuild.

`known_people` is not produced by the aggregate LLM call. Each session note carries a `people` list from `extract_personal_facts` (JSON array of `{name, relation, notes}`, parsed tolerantly by `_parse_json_array`), and `merge_people` unions them by case-insensitive name: the first relation seen wins, new notes are appended with `"; "`.

### Who rebuilds, and with which model

| | Python worker | `rebuild-formulation` edge function |
| --- | --- | --- |
| When | After every session that produced a note; in the background at call start when no formulation exists; `backfill_session_notes.py` | After the web app deletes a session |
| Code | `persistence.rebuild_aggregate`, `formulation.generate_aggregate_formulation` | `rebuild`, `generateAggregate` in `index.ts` |
| Model | `FORMULATION_MODEL`, default `DEFAULT_MODEL = "google/gemma-4-31b-it"` (`voice support/.env.example` sets `anthropic/claude-haiku-4.5`) | `FORMULATION_MODEL`, default `DEFAULT_MODEL = "gpt-4o"` |
| Endpoint | `FORMULATION_BASE_URL` (OpenAI default), or LiveKit Inference when `FORMULATION_PROVIDER=inference` | `FORMULATION_BASE_URL`, default `https://api.openai.com/v1`, `POST {base}/chat/completions` |
| Key | `FORMULATION_API_KEY`, falls back to `OPENAI_API_KEY` | `FORMULATION_API_KEY` only (503 if missing) |
| Parameters | reduce: temperature 0.3, 600 max tokens; chunk: 0.2, 700 | same |
| Concurrency guard | `set_formulation_if_current` RPC, 3 attempts | same |

The two implementations share prompts through generated code: `voice support/scripts/gen_edge_prompts.py` writes `prompts.ts` (`AGG_CHUNK`, `AGGREGATE_SYSTEM`, `AGGREGATE_CHUNK_SYSTEM`), and `tests/test_formulation.py::test_edge_function_prompts_in_sync` fails on drift. The model defaults are not shared, so unless `FORMULATION_MODEL` is set as an edge function secret, deletes are rebuilt by a different model than session-end rebuilds.

### Backfill script

`voice support/scripts/backfill_session_notes.py` (`--dry-run` supported) generates notes for sessions that have messages but no note, with `CONCURRENCY = 4`, then calls `rebuild_aggregate` for every caller whose notes all succeeded. Callers with a failed note are skipped so their existing formulation is kept. Idempotent. It reads whole tables with the service-role client (paged 1000 rows at a time).

## Configuration

| Variable | Used by | Default in code | Effect |
| --- | --- | --- | --- |
| `SUPABASE_URL` | `storage/supabase.py` | none | Storage disabled if unset |
| `SUPABASE_SERVICE_ROLE_KEY` | `storage/supabase.py` | none | Storage disabled if unset |
| `FORMULATION_API_KEY` | `formulation.py`, edge function | falls back to `OPENAI_API_KEY` (worker only) | Enables notes, aggregate, people extraction, LLM top concern |
| `FORMULATION_MODEL` | `formulation.py`, edge function | `google/gemma-4-31b-it` (worker), `gpt-4o` (edge) | Model for all formulation-family calls |
| `FORMULATION_BASE_URL` | `formulation.py`, edge function | OpenAI SDK default (worker), `https://api.openai.com/v1` (edge) | OpenAI-compatible endpoint |
| `FORMULATION_PROVIDER` | `formulation.py` | unset | `inference` routes `_chat` through LiveKit Inference (needs `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`) |
| `EMBEDDING_API_KEY` | `embedding.py` | falls back to `OPENAI_API_KEY` | Embedding disabled if neither is set |
| `EMBEDDING_MODEL` | `embedding.py` | `text-embedding-3-small` | Must produce 1536 dims to match `messages.embedding` |
| `EMBEDDING_BASE_URL` | `embedding.py` | OpenAI SDK default | `.env.example` points it at OpenRouter |

| Constant | Location | Value |
| --- | --- | --- |
| recent sessions hydrated | `hydrate_userdata` | 3 |
| `_FALLBACK_NOTES` | `hydration.py` | 5 |
| `_MAX_MESSAGES` / `_MAX_CHARS_PER_MESSAGE` | `formulation.py` | 80 most recent turns / 1200 chars |
| `_AGG_CHUNK` | `formulation.py` | 60 |
| `_REBUILD_ATTEMPTS` | `persistence.py` | 3 |
| `_BATCH_SIZE` | `embedding.py` | 256 |
| recall `match_count` / `min_similarity` | `_recall_memory` | 5 / 0.7 |
| `_RECALL_QUERY_MAX` / `_RECALL_MAX_CHARS_PER_MATCH` | `tools.py` | 500 / 280 |
| session note | `generate_session_note` | temperature 0.3, 400 max tokens |
| people extraction | `extract_personal_facts` | temperature 0.1, 400 max tokens |
| top concern | `generate_top_concern` | first 20 turns, 200 chars each, temperature 0.2, 20 max tokens |

## Privacy considerations

Personal and clinical data stored per user (all keyed by `user_id`):

- Profile: name, email, phone, age, gender, language, timezone, consent flags, voice preferences.
- Full user/assistant transcript of every identified call (`messages.content`) and a 1536-dim embedding of each turn.
- LLM-written per-session notes, named people with relation and free-text notes, and the aggregate formulation (which may describe risk, including suicidality).
- PHQ-9 and GAD-7 per-item responses, totals, severity, PHQ-9 suicidal ideation flag.
- Safety plans (warning signs, coping strategies, people to contact, means to remove), versioned.
- Appointment requests including concern summary and the webhook payload.
- `audit_log` rows for each read at hydration and each write at session end.

Transcripts and notes are sent to third-party LLM and embedding providers configured by the `FORMULATION_*` and `EMBEDDING_*` variables.

Controls that exist in code:

- Identity is server-asserted (`identify_caller`), never taken from client metadata.
- The worker uses the service-role key and scopes every query by `user_id` in code; RLS does not protect worker queries.
- The browser has read-only access to its own rows plus a column-limited profile update (see [Data model](data-model.md)). It cannot write transcripts, screeners or the formulation.
- Stored caller-derived text is sanitized and fenced before re-entering a prompt (`build_initial_chat_ctx`), and `update_profile` sanitizes free text on write.
- Logs avoid content: `top_concern` is logged by length only, notes by character count.

Retention and deletion:

- A user can delete one session from the profile page. `delete_session_cascade(p_session_id)` checks ownership with `auth.uid()` and, per the comment in `frontend/src/lib/profile.ts`, deletes the transcript, session note and that call's screener results and wipes all stored formulation versions. The function is not in the repo. Open question: whether it also deletes that session's `safety_plans`, `appointments` and `audit_log` rows.
- No account deletion, automatic retention window or embedding purge is implemented in this repo.
- Consent flags (`consent_recording`, `consent_screener_history`, `consent_family_extraction`) are stored and editable (except `consent_recording`) but no worker code checks them: people extraction and screener persistence run regardless. Open question: whether enforcement is intended to live in the database.

## Failure behaviour

All storage, embedding and formulation functions catch their own exceptions, log, and return `None`, `[]`, `0` or `False`. The call itself is never interrupted by a memory failure.

| Situation | Behaviour |
| --- | --- |
| `SUPABASE_URL` or `SUPABASE_SERVICE_ROLE_KEY` unset, or `supabase` package missing | Storage disabled; every call anonymous; one info log |
| Supabase unreachable at call start | `get_profile` fails and returns `None`, so the caller is treated as anonymous: no context, no session row, and nothing from this call is persisted |
| Profile loads but another hydration read fails | That piece is simply missing (no formulation, no recent sessions, or no screener snapshot) |
| `create_session` fails | `session_id` stays `None`; `persist_session_end` skips everything for this call |
| Supabase unreachable at session end | Each write fails independently and is logged. There is no retry queue, so the call's data is lost. A note may still be generated from the in-memory rows but its insert will fail |
| Message insert fails | No embeddings; the note is still attempted from the in-memory rows |
| Embedding disabled or fails | Messages stored without vectors; recall cannot find them. No embedding backfill job exists in the repo |
| Formulation LLM disabled or fails | No note; `rebuild_aggregate` returns `False` and leaves storage untouched; `top_concern` uses the heuristic |
| Note set changes during a rebuild | RPC refuses the write, rebuild retries up to 3 times |
| Edge function fails after a delete | Next call finds no formulation, seeds from the last 5 notes and rebuilds in the background |
| Unexpected exception in `persist_session_end` | Caught by the outer `try`; later steps (including `finalize_session`) are skipped |

## Extension points

**How to add a field to returning-caller context.** Add the field to `SessionUserData` (`voice support/src/config/userdata.py`), load it in `hydrate_userdata` (add to the `asyncio.gather` if it needs a new read), render it in `build_initial_chat_ctx` through `sanitize_untrusted_text`, and keep it inside the `wrap_untrusted_block` fence. Add a case to `tests/test_hydration.py`.

**How to persist something new at session end.** Add a typed wrapper in `voice support/src/storage/supabase.py` that returns `None` on failure, export it from `storage/__init__.py`, call it from `persist_session_end` followed by `_audit(...)`, and add a disabled-path test in `tests/test_storage.py`. The table needs its DDL applied outside this repo (see [Data model](data-model.md)); if the browser must read it, add an explicit grant in a new migration.

**How to change the aggregate prompt.** Edit `AGGREGATE_SYSTEM` / `AGGREGATE_CHUNK_SYSTEM` / `_AGG_CHUNK` in `formulation.py`, run `voice support/scripts/gen_edge_prompts.py`, redeploy the edge function. `test_edge_function_prompts_in_sync` enforces this.

**How to change the embedding model.** It must still return 1536 dimensions, or the `messages.embedding` column and the `match_messages` RPC need a schema change, and existing vectors must be re-embedded.

## Gotchas and invariants

- Session notes must be generated from one session's transcript only; the aggregate must never read the previous formulation. This is what makes deletion correct.
- Every aggregate write goes through `set_formulation_if_current`; do not use `insert_formulation` (exported but unused) for rebuilds, it bypasses the note-set guard.
- `case_formulations.family_members` is the DB column for what the code calls `known_people`.
- `ended_at` is set when `finalize_session` runs, after the note, aggregate and top-concern LLM calls, so it can be later than the real end of the call. Sessions never finalized (worker crash) have null `ended_at` and are excluded from hydration.
- With `FORMULATION_PROVIDER=inference`, only `generate_session_note` and `generate_aggregate_formulation` go through LiveKit Inference. `extract_personal_facts` and `generate_top_concern` always use the OpenAI-compatible client and need `FORMULATION_API_KEY` or `OPENAI_API_KEY`; without one, people lists are empty and the title falls back to the heuristic.
- `extract_personal_facts` is always called with `prior_known_people=[]` so each note's people list is per-session; merging happens only in `merge_people`.
- `embed_texts` drops the whole batch if the vector count does not match the input count.
- The edge function only rebuilds when the user has zero `case_formulations` rows (any `is_active` value), so repeated calls cannot run up LLM spend.

## Related docs

- [Data model](data-model.md)
- [Architecture](architecture.md)
- [Agents](agents.md)
- [Tools](tools.md)
- [Safety](safety.md)
- [Configuration](configuration.md)
- [API](api.md)
- [Frontend](frontend.md)
- [Testing](testing.md)
