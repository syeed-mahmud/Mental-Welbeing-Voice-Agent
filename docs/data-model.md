# Data model

This document lists every Supabase object the Kensho code references: tables and the columns each component uses, RPC functions, triggers mentioned in code, client grants and RLS changes from the one migration in the repo, how the service-role and anon keys are split between components, and the API contract of the `rebuild-formulation` edge function. For how these tables are used over a call's lifetime, see [Memory](memory.md).

## Overview

Important: the schema DDL is not in this repository. `supabase/migrations/` contains a single file, `20261023000000_lock_down_client_access.sql`, which only changes grants and drops RLS policies on tables that already exist. The `CREATE TABLE` statements, the `vector(1536)` column, indexes, CHECK constraints, RLS `select` policies, triggers (`handle_new_user`, `safety_plans_single_active`, the case-formulation single-active trigger) and the RPC functions (`match_messages`, `set_formulation_if_current`, `delete_session_cascade`) were applied to the Supabase project by other means. Git history shows no earlier migration files. The docstring in `voice support/src/storage/types.py` says the dataclasses "match the migrations in `supabase/migrations/`", and `match_messages` is described as "defined in migration 03"; neither migration is present.

Everything below about columns is therefore derived from how code reads and writes them, not from DDL. Types are inferred from usage.

No views and no Supabase Storage buckets are referenced anywhere in `voice support/src`, `frontend/src` or `supabase/`. `sessions.recording_uri` exists as a writable column in `finalize_session`, but no code sets it.

Open question: the authoritative schema should be exported (`supabase db dump --schema public`) and committed under `supabase/migrations/`.

## Components and keys

| Component | Key | Where configured | Access model |
| --- | --- | --- | --- |
| Voice worker (`voice support/src/storage/supabase.py`) | `SUPABASE_SERVICE_ROLE_KEY` | `voice support/.env` | Bypasses RLS and grants. Every query is scoped by `user_id` (or by a row id the worker created) in code. |
| Backfill script (`voice support/scripts/backfill_session_notes.py`) | service role, via `storage.supabase._get_client` | same | Reads whole tables across all users. Operator use only. |
| Edge function `rebuild-formulation` | `SUPABASE_SERVICE_ROLE_KEY` (provided by the platform) | Supabase secrets | Verifies the caller's access token with `admin.auth.getUser(token)`, then scopes by that user id. |
| Web app (`frontend/src/lib/supabase.ts`, `profile.ts`) | `VITE_SUPABASE_ANON_KEY` plus the signed-in user's session | `frontend` build env / `/config.js` | Runs as the `authenticated` role; limited by the grants below and by RLS. |
| Token API (`voice support/src/api.py`) | `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET` | env | Verifies the Supabase JWT locally and mints a LiveKit token with `identity = sub`. Does not query tables. |

The worker identifies the user only from the LiveKit participant identity set by the token API (`identify_caller` in `voice support/src/agents/hydration.py`), so the service-role scoping depends on that identity being server-asserted.

## Tables

"W" is the voice worker, "E" the edge function, "F" the web app (frontend), "B" the backfill script.

### `profiles`

One row per auth user, `id = auth.users.id`. Created by the `handle_new_user` trigger at sign-up (referenced in comments in `hydration.py` and the migration; not in repo).

| Column | Type (inferred) | W | F | Notes |
| --- | --- | --- | --- | --- |
| `id` | uuid | read (filter) | read (filter) | not client-editable |
| `full_name` | text | read, update | read, update | |
| `phone` | text | update allowed by `upsert_profile_fields` | read, update | |
| `email` | text | read, update | read | not client-editable |
| `age` | int | read, update | read, update | |
| `gender` | text | read, update | read, update | |
| `preferred_language` | text, BCP-47 | read, update (`switch_language`, `update_profile`) | read, update (`lib/language.ts`) | worker defaults to `"en"` |
| `timezone` | text, IANA | read; update allowed | read, update | `"UTC"` treated as unknown by hydration |
| `consent_recording` | bool | read (parsed, unused) | not selected in `ProfileRow` type | not client-editable |
| `consent_screener_history` | bool | read (parsed, unused) | read, update | |
| `consent_family_extraction` | bool | read (parsed, unused) | read, update | |
| `voice_preferences` | jsonb, `{agent: cartesia_voice_id}` | read | read, update | keys `therapist`, `crisis`, `mindfulness`, `psychologist` |
| `created_at`, `updated_at` | timestamptz | read | read | |

Worker functions: `get_profile`, `upsert_profile_fields` (allowlist `full_name, phone, email, age, gender, preferred_language, timezone`). Web app: `fetchProfile` (`select *`), `updateProfile`.

### `sessions`

One row per identified call.

| Column | Type (inferred) | W | F |
| --- | --- | --- | --- |
| `id` | uuid, generated | insert (returns), filter | read, delete via RPC |
| `user_id` | uuid | insert, filter | filter |
| `livekit_room_name` | text | insert | |
| `livekit_job_id` | text | insert | |
| `started_at` | timestamptz, DB default | read, order | read, order desc |
| `ended_at` | timestamptz | update (`"now()"`), filter not null | read |
| `duration_seconds` | int | update | read |
| `agents_traversed` | text[] | update | read |
| `detected_language` | text | insert, update | read |
| `end_reason` | text | update (`"completed"`) | read |
| `recording_uri` | text | writable, never set | |
| `mood_score` | int | update | read |
| `top_concern` | text | update | read |
| `preferred_provider` | text | update | |
| `metadata` | jsonb | writable, never set | |
| `created_at` | timestamptz | parsed | |

Worker: `create_session` (at call start, `voice support/src/agent.py`), `finalize_session` (end), `recent_session_summaries` (hydration, last 3 with `ended_at` not null). B: reads `id, user_id, agents_traversed, started_at`.

### `messages`

One row per user or assistant turn, written in bulk at session end.

| Column | Type (inferred) | W | F | B |
| --- | --- | --- | --- | --- |
| `id` | uuid, generated | insert (returns), update filter | read | |
| `session_id` | uuid | insert | filter | read |
| `user_id` | uuid | insert | | |
| `role` | text: `user`, `assistant` (F type also allows `system`, `tool`) | insert | read, filter `in (user, assistant)` | read |
| `content` | text | insert | read | read |
| `seq` | int, turn index | insert | order asc, nulls last | read, sort |
| `created_at` | timestamptz | insert (turn time when known) | order | read |
| `agent_name` | text | always null | | |
| `embedding` | `vector(1536)` per `embedding.py` comment | update (`update_message_embeddings`) | | |

`similarity` is not a column; it is returned by the `match_messages` RPC and parsed into `Message.similarity`.

### `session_notes`

One row per session, unique on `session_id` (the worker upserts with `on_conflict="session_id"`).

| Column | Type (inferred) | W | E | F | B |
| --- | --- | --- | --- | --- | --- |
| `id` | uuid | read | read | read | |
| `session_id` | uuid, unique | upsert | | filter (`fetchSessionNote`) | read, upsert |
| `user_id` | uuid | upsert, filter | filter | | upsert |
| `summary` | text | upsert, read | read | read | upsert |
| `people` | jsonb array of `{name, relation, notes}` | upsert, read | read | read | upsert |
| `created_at` | timestamptz | order asc | order asc | read | |

### `case_formulations`

The aggregate formulation. Hydration reads the single row with `is_active = true`.

| Column | Type (inferred) | W | E | Notes |
| --- | --- | --- | --- | --- |
| `id` | uuid | read | count | |
| `user_id` | uuid | filter | filter (count) | |
| `version` | int | read; computed by `insert_formulation` | | |
| `is_active` | bool | filter | | single-active trigger mentioned in `insert_formulation` docstring |
| `text` | text | read | | |
| `family_members` | jsonb array of people | read as `known_people` | | name kept for compatibility |
| `trauma_timeline` | jsonb | read; `insert_formulation` writes `[]` | | |
| `treatment_goals` | jsonb | read; `insert_formulation` writes `[]` | | |
| `session_id` | uuid | read | | |
| `created_at` | timestamptz | read | | |

All production writes go through the `set_formulation_if_current` RPC. `storage.insert_formulation` exists and is exported but has no callers. The web app has no access to this table: the migration drops `"case_formulations: own select"` and does not grant `select`.

### `screeners`

| Column | Type (inferred) | W | F |
| --- | --- | --- | --- |
| `id` | uuid | read | read |
| `user_id` | uuid | insert, filter | filter |
| `session_id` | uuid | insert | |
| `screener_type` | text: `phq9`, `gad7` | insert, filter | read |
| `responses` | jsonb `{item_number: score}` | insert | read (`fetchAllScreeners`) |
| `total_score` | int, null if incomplete | insert | read |
| `severity` | text, underscore form (CHECK constraint, e.g. `moderately_severe`) | insert (normalized), read | read |
| `suicidal_ideation` | bool | insert (PHQ-9) | read |
| `completed` | bool | insert, filter | read, filter |
| `administered_at` | timestamptz, DB default | order desc | order desc |

Worker: `insert_screener`, `latest_screener` (hydration), `screener_history` (exported, no callers).

### `safety_plans`

| Column | Type (inferred) | W | F |
| --- | --- | --- | --- |
| `id` | uuid | read | read |
| `user_id` | uuid | insert, filter | filter |
| `session_id` | uuid | insert | |
| `version` | int | computed as max + 1, insert | read, order desc |
| `is_active` | bool | insert `true` | read, filter |
| `warning_signs`, `coping_strategies`, `people_to_contact`, `means_to_remove` | text[] (or jsonb) | insert | read |
| `created_at` | timestamptz | read | read |

The `safety_plans_single_active` trigger (named in the `insert_safety_plan` docstring) deactivates the previous active plan. `get_active_safety_plan` is exported but has no callers.

### `appointments`

Written by the appointment tool in `voice support/src/agents/tools.py` after the scheduling webhook succeeds. Not readable by the web app.

| Column | Type (inferred) | W |
| --- | --- | --- |
| `id` | uuid | returned |
| `user_id`, `session_id` | uuid | insert |
| `provider_name` | text | insert |
| `requested_start`, `requested_end` | timestamptz (ISO strings) | insert |
| `duration_minutes` | int, default 30 | insert |
| `concern_summary` | text | insert |
| `status` | text, `"requested"` | insert |
| `webhook_payload`, `webhook_response` | jsonb | insert |
| `created_at`, `updated_at` | timestamptz | parsed |

### `audit_log`

Append-only forensic trail written by `storage.audit`. Not readable by the web app.

| Column | W | Values seen in code |
| --- | --- | --- |
| `action` | insert | `profile.hydrated`, `messages.persisted`, `screener.persisted`, `safety_plan.persisted`, `session_note.persisted`, `case_formulation.rebuilt`, `appointment.requested` |
| `user_id`, `actor_id` | insert | both the caller's user id |
| `table_name` | insert | the affected table |
| `record_id` | insert | note id for `session_note.persisted`, otherwise null |
| `purpose` | insert | `session-start hydration`, `end-of-session persistence`, `caller-requested booking sent to scheduling webhook` |
| `metadata` | insert | `{"actor": "voice-agent", "session_id": ..., ...}` |

## RPC functions

None of these definitions are in the repo. Signatures are taken from call sites.

| Function | Called by | Parameters | Returns (as used) | Behaviour described in code |
| --- | --- | --- | --- | --- |
| `match_messages` | W (`storage.match_messages`, from `recall_episodic_memory`) | `p_user_id uuid`, `p_query_embedding vector`, `p_match_count int` (5), `p_min_similarity float` (0.7) | message rows plus `similarity` | Vector similarity search over one user's messages |
| `set_formulation_if_current` | W (`storage.set_formulation_if_current`), E | `p_user_id uuid`, `p_text text` (null clears), `p_people jsonb`, `p_note_ids uuid[]` | boolean | One locked transaction that serializes with `delete_session_cascade`; writes only if the user's current note ids equal `p_note_ids`. Per the backfill docstring it deletes every existing version and stores the fresh one. |
| `delete_session_cascade` | F (`deleteSession`) | `p_session_id uuid` | boolean (`true` on success; F treats anything else as "Session not found") | Checks ownership via `auth.uid()`; deletes the transcript, session note and that call's screeners, and wipes the user's case formulations, in one transaction |

Open questions: whether `set_formulation_if_current` sets `is_active = true` on the row it writes (hydration depends on it); whether `delete_session_cascade` removes the session's `safety_plans`, `appointments` and `audit_log` rows; the distance metric and index used by `match_messages`.

## Grants and RLS (migration `20261023000000_lock_down_client_access.sql`)

The migration's rationale: previously `anon` had `select` and `authenticated` had `insert/update/delete` on every table, and RLS policies let a signed-in user write their own clinical rows directly (forging transcripts or screener scores, or rewriting the formulation that the agent reads into its prompt).

What it does:

1. Revokes all table and sequence privileges in `public` from `anon` and `authenticated`, and `execute` on all functions from `public`, `anon`, `authenticated`.
2. Grants back:

| Grant | To | Objects |
| --- | --- | --- |
| `select` | `authenticated` | `profiles`, `sessions`, `messages`, `session_notes`, `screeners`, `safety_plans` |
| `update (full_name, phone, age, gender, preferred_language, timezone, consent_screener_history, consent_family_extraction, voice_preferences)` | `authenticated` | `profiles` |
| `execute` | `authenticated` | `delete_session_cascade(uuid)` |

3. Drops these policies: `sessions: own insert`, `sessions: own update`, `messages: own insert`, `screeners: own insert`, `safety_plans: own insert`, `safety_plans: own update`, `case_formulations: own insert`, `case_formulations: own update`, `case_formulations: own select`, `appointments: own insert`, `appointments: own update`, `appointments: own delete`, `appointments: own select`, `profiles: own insert`, `profiles: own delete`.
4. Changes default privileges for role `postgres` in `public` so new tables, sequences and functions start with no client access.

Consequences:

- `anon` has no table access at all. The web app must be signed in to read anything.
- The browser cannot read `case_formulations`, `appointments` or `audit_log`, and cannot write any clinical table.
- Row filtering for the remaining `select` grants depends on "own select" RLS policies that this migration does not create or drop, so they are assumed to exist in the live project. Open question: confirm those policies (for example `profiles`, `sessions`, `messages`, `session_notes`, `screeners`, `safety_plans` own-select) in the live schema.
- `match_messages` and `set_formulation_if_current` are no longer executable by client roles; only the service role can call them.
- Any new table the browser needs requires an explicit grant in a new migration.

The grant list matches what `frontend/src/lib/profile.ts` actually uses:

| Web app function | Object | Columns / operation |
| --- | --- | --- |
| `fetchProfile` | `profiles` | `select *`, `id = userId` |
| `updateProfile` | `profiles` | `update` with `ProfileUpdate` fields (all within the column grant) |
| `fetchSessions` (default limit 50) | `sessions` | `id, started_at, ended_at, duration_seconds, agents_traversed, detected_language, end_reason, top_concern, mood_score`, ordered by `started_at` desc |
| `fetchActiveSafetyPlan` | `safety_plans` | `id, version, is_active, warning_signs, coping_strategies, people_to_contact, means_to_remove, created_at`, `is_active = true` |
| `fetchLatestScreeners` | `screeners` | `id, screener_type, total_score, severity, suicidal_ideation, completed, administered_at`, completed only |
| `fetchAllScreeners` | `screeners` | the above plus `responses` |
| `fetchSessionMessages` | `messages` | `id, role, content, seq, created_at` for one session |
| `fetchSessionNote` | `session_notes` | `id, session_id, summary, people, created_at` for one session |
| `deleteSession` | `delete_session_cascade` RPC, then `rebuild-formulation` function | |

## Edge function API: `rebuild-formulation`

Source: `supabase/functions/rebuild-formulation/index.ts`. Invoked by the web app with `supabase.functions.invoke('rebuild-formulation', { method: 'POST' })` right after a successful `delete_session_cascade`, fire-and-forget.

**Request**

- `POST`, header `Authorization: Bearer <user access token>`. No body.
- `OPTIONS` returns `ok` with CORS headers (`Access-Control-Allow-Origin: *`, allowed headers `authorization, x-client-info, apikey, content-type`, methods `POST, OPTIONS`).

**Responses** (JSON, with CORS headers)

| Status | Body | When |
| --- | --- | --- |
| 405 | `{"error": "method not allowed"}` | Method other than `POST` / `OPTIONS` |
| 401 | `{"error": "missing bearer token"}` | No token |
| 401 | `{"error": "invalid token"}` | `admin.auth.getUser(token)` failed |
| 503 | `{"error": "rebuild not configured"}` | `FORMULATION_API_KEY` secret not set |
| 500 | `{"error": "lookup failed"}` | Counting `case_formulations` failed |
| 200 | `{"status": "up_to_date"}` | The user already has at least one `case_formulations` row |
| 202 | `{"status": "rebuilding"}` | No formulation row; rebuild scheduled with `EdgeRuntime.waitUntil` |

The 200 short-circuit means the function only does LLM work when the formulation is missing, which after a delete it always is. Repeated calls cannot be used to run up spend.

**Background rebuild** (`rebuild`): up to `REBUILD_ATTEMPTS` (3) times, read `session_notes` (`id, summary, people`, oldest first), generate the aggregate (`generateAggregate`, map-reduce over `AGG_CHUNK` notes), merge people (`mergePeople`), and call `set_formulation_if_current`. Stops on any query or RPC error, and leaves the formulation empty if the LLM returns nothing (the worker's call-start recovery then rebuilds). Results are only logged.

**Secrets**

| Secret | Default | Notes |
| --- | --- | --- |
| `FORMULATION_API_KEY` | none | Required; no fallback to `OPENAI_API_KEY` (unlike the worker) |
| `FORMULATION_BASE_URL` | `https://api.openai.com/v1` | Trailing slashes stripped; calls `{base}/chat/completions` |
| `FORMULATION_MODEL` | `gpt-4o` | Differs from the worker default `google/gemma-4-31b-it` |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | platform-provided | |

Prompts come from `prompts.ts`, generated by `voice support/scripts/gen_edge_prompts.py`; `tests/test_formulation.py::test_edge_function_prompts_in_sync` checks it is current.

## Extension points

**How to add a table.** Write the DDL (and any RLS policies) as a new file in `supabase/migrations/`. Add a dataclass with `from_row` to `voice support/src/storage/types.py` and wrappers to `storage/supabase.py` that return `None`/`[]` on failure and filter by `user_id`. If the browser must read it, add an explicit `grant select` (default privileges deny it) and an own-row RLS policy.

**How to let the browser edit a new profile column.** Add it to the column-level `grant update` in a new migration and to `ProfileUpdate` in `frontend/src/lib/profile.ts`. If the worker should also write it, add it to the allowlist in `upsert_profile_fields`.

## Gotchas and invariants

- The service-role key bypasses RLS. Any new worker query must filter by `user_id` explicitly.
- `case_formulations.family_members` holds what the code calls `known_people`.
- Screener `severity` is stored with underscores; convert at the storage boundary only (`insert_screener`, `_latest_snapshot`).
- `messages.seq` is the ordering key for transcripts; bulk-inserted rows can share `created_at`.
- `messages.embedding` is sized for 1536 dimensions; changing `EMBEDDING_MODEL` to a model with a different size requires a schema change and re-embedding.
- `sessions.ended_at` is null for calls the worker never finalized; such rows are invisible to hydration but visible in the web app's session list.

## Related docs

- [Memory](memory.md)
- [Architecture](architecture.md)
- [API](api.md)
- [Frontend](frontend.md)
- [Configuration](configuration.md)
- [Deployment](deployment.md)
- [Safety](safety.md)
