# Tools reference

This is the reference for the LLM-callable tools (`@function_tool`) in Kensho. It covers every shared tool in `voice support/src/agents/tools.py`: which agents hold it, its arguments, the external API it calls, the env vars it needs, and what it returns when a key is missing or a call fails. Agent-specific tools (handoffs, screeners, safety plan, human transfer) are listed briefly at the end, with pointers to the docs that own them. The last section explains how to add a tool.

## Overview

- Shared tools are module-level functions decorated with `@function_tool()` from `livekit.agents`. Each agent passes the ones it wants in `tools=[...]` to `Agent.__init__`.
- The function docstring is the description the LLM sees, including the `Args:` section. Write it for the model.
- Every tool returns a plain string to the LLM. On expected failures (no key, no location, network error) tools return a short instruction for the model ("... isn't configured on this line", "Ask which area they're in") instead of raising.
- Network calls use `urllib.request` inside `asyncio.to_thread`, with a 10 s timeout. Only `urllib.error.URLError` is caught (this includes `HTTPError`, which `urlopen` raises for 4xx/5xx). Other exceptions such as a socket read timeout are not caught inside the tool and propagate to the LiveKit tool runner.
- The session is created with `max_tool_steps=20` in `voice support/src/agent.py`.
- All agent prompts tell the model never to say tool names, coordinates or parameters aloud. Several tool names are used as leak canaries in `tests/test_prompt_confidentiality.py`.

`tools.py` also holds non-tool helpers used across agents: `publish_agent_identity`, `_effective_tts`, `apply_voice_override`, `voice_baseline`, `_effective_stt`, `apply_stt_language`, `apply_pending_stt_language`, `apply_session_language`, and the prompt blocks `LOCATION_GUIDANCE` and `CRISIS_LOCATION_GUIDANCE`. These are covered in [Voice output](voice-output.md) and [Language](language.md).

## Which agent holds which tool

From the `tools=[...]` lists in each agent's `__init__`:

| Tool | Therapist | Crisis | Mindfulness | Psychologist |
|---|---|---|---|---|
| `current_time` | yes | yes | yes | yes |
| `switch_language` | yes | yes | yes | yes |
| `set_voice_tone` | yes | no | yes | yes |
| `web_search` | yes | yes | yes | yes |
| `find_nearby_places` | yes | yes | yes | yes |
| `get_travel_estimate` | yes | yes | yes | yes |
| `where_am_i` | yes | yes | yes | yes |
| `request_appointment` | yes | yes | yes | yes |
| `recall_episodic_memory` | yes | no | no | no |
| `update_profile` | yes | no | no | yes |

All four agents append `LOCATION_GUIDANCE` to their instructions; Crisis also appends `CRISIS_LOCATION_GUIDANCE` (one clear in-person safety option, not a list).

## Env vars used by tools

| Env var | Used by | If unset |
|---|---|---|
| `GOOGLE_MAPS_API_KEY` | `current_time` (timezone), `where_am_i`, `get_travel_estimate`, `find_nearby_places` | Location tools report "not configured"; `find_nearby_places` falls back to Brave; `current_time` uses the server timezone. |
| `BRAVE_API_KEY` | `web_search`, `find_nearby_places` fallback | `web_search` reports "not configured". |
| `APPOINTMENT_WEBHOOK_URL` | `request_appointment` | Request is not sent; caller is told the booking system is not connected. |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | `storage.is_enabled()`: `switch_language` (persist), `request_appointment` (row + audit), `update_profile`, `recall_episodic_memory` | Persistence is skipped or the tool reports "not configured". |
| `EMBEDDING_API_KEY` (or `OPENAI_API_KEY`), `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL` | `recall_episodic_memory` via `embedding.py` | Recall reports "not configured". Default model `text-embedding-3-small`. |

`.env.example` says the Google key should have exactly four APIs enabled: Places API (New), Routes API, Geocoding and Time Zone.

## Caller location

The location tools read coordinates through `_caller_latlng(userdata)`:

1. Live participant attributes `user_lat` / `user_lng` on `userdata.caller_participant` (updated whenever the browser shares a new position).
2. Fallback: `userdata.caller_lat` / `userdata.caller_lng`, the snapshot taken at session start.

`_accuracy_note` appends a caveat when the participant attribute `user_accuracy` is over 250 m, telling the model the distances may be off.

## Shared tools

### `current_time`

| | |
|---|---|
| Signature | `current_time(timezone: str \| None = None)` |
| Held by | all four agents |
| External API | Google Time Zone API (`maps.googleapis.com/maps/api/timezone/json`), only when no timezone is given and none is cached |
| Env | `GOOGLE_MAPS_API_KEY` (optional) |

Behaviour:

1. If `timezone` is given, use it.
2. Else use `userdata.caller_timezone` if cached.
3. Else, if GPS and the key are available, look up the timezone ID from the coordinates and cache it on `userdata.caller_timezone` (at most one lookup per call session).
4. Returns e.g. `Monday, December 14, 2026 at 3:05 PM +06`, formatted with `%A, %B %-d, %Y at %-I:%M %p %Z`.

Failures: unknown IANA name returns "I don't recognize the timezone ...". A `URLError` on the lookup is ignored and the server's local time is used. With no key or no GPS the server's local time is used (no timezone abbreviation).

### `switch_language`

| | |
|---|---|
| Signature | `switch_language(language_code: str)` |
| Held by | all four agents |
| External API | none directly. Changes Cartesia TTS and Deepgram STT options; persists to Supabase `profiles` |
| Env | Supabase vars (optional, for persistence) |

Behaviour: `language.normalize_language` lowercases the code and keeps only the base subtag (`bn-BD` becomes `bn`). `language.is_supported` checks it against `STT_SUPPORTED_LANGUAGES` in `config/models.py`. On success it sets `userdata.detected_language`, calls `update_options(language=code)` on the effective TTS, calls `apply_stt_language` (which keeps Deepgram on `multi` for the 10 in-set languages and names the language explicitly otherwise), and, for signed-in callers with storage enabled, upserts `profiles.preferred_language`.

Returns "Now speaking {code}. Recognition stays multilingual..." when STT resolved to `multi`, else "Now speaking and listening in {code}...".

Failures: empty input returns "I couldn't read that language code..."; unsupported code returns "I can't switch to ... it isn't supported on this line"; TTS update errors and persistence errors are logged at WARNING and do not change the result.

Discrepancy: the docstring says it accepts language names like `"english"`, but `normalize_language` does no name mapping, so `"english"` is reported as unsupported.

See [Language](language.md).

### `set_voice_tone`

| | |
|---|---|
| Signature | `set_voice_tone(tone: str)` |
| Held by | Therapist, Mindfulness, Psychologist (not Crisis) |
| External API | none directly; changes Cartesia TTS options |
| Env | none |

Maps `tone` (case-insensitive) through `_VOICE_TONES`: `calm` to emotion `calm`, `gentle` to `sad`, `warm` to `content`, `bright` to `happy`, all at speed 1.0. Records `voice_baseline(tts)` first, then calls `update_options(emotion=..., speed=...)` on the effective TTS and sets `analyzer.manual_override = True` when the emotion analyzer is attached, so automatic detection does not reset the tone on a neutral turn.

Returns "Voice tone set to {tone}." Unknown tone returns "Unknown tone ... Use bright, warm, calm, or gentle." A TTS error returns "I couldn't change my tone just now — continuing naturally."

Interplay with per-reply emotion tags and the detection layer is described in [Voice output](voice-output.md) and [Emotion detection](emotion.md).

### `web_search`

| | |
|---|---|
| Signature | `web_search(query: str, count: int = 3)` |
| Held by | all four agents |
| External API | Brave Search, `GET https://api.search.brave.com/res/v1/web/search` (header `X-Subscription-Token`) |
| Env | `BRAVE_API_KEY` (required) |

`count` is clamped to 1 to 5. Results are formatted as title, description (with `<strong>`, `<b>`, `<em>`, `<i>` tags removed) and URL per result.

Failures: no key returns "Web search is not configured on this line..."; `URLError` returns "I couldn't reach the search service just now..."; no results returns "No results found for ...". The Crisis prompt relies on this tool to find non-US crisis lines, so without a Brave key the Crisis agent cannot look up a hotline number.

### `where_am_i`

| | |
|---|---|
| Signature | `where_am_i()` |
| Held by | all four agents |
| External API | Google Geocoding API (reverse), `maps.googleapis.com/maps/api/geocode/json?latlng=...` |
| Env | `GOOGLE_MAPS_API_KEY` (required) |

Reverse-geocodes the caller's coordinates and prefers a `sublocality`, `neighborhood` or `locality` result over a street address. Returns "The caller is near {place}." plus the accuracy caveat when relevant.

Failures, checked in this order: no coordinates returns "The caller's live location isn't available. Ask which area they're in."; no key returns "Location lookup isn't configured on this line."; `URLError` returns "I couldn't reach the maps service just now."; no result returns "I have the caller's coordinates but couldn't resolve them to a place name."

### `get_travel_estimate`

| | |
|---|---|
| Signature | `get_travel_estimate(destination: str, mode: str = "drive", include_directions: bool = False)` |
| Held by | all four agents |
| External API | Google Places API (New) Text Search (`POST places.googleapis.com/v1/places:searchText`), Geocoding API (fallback), Routes API (`POST routes.googleapis.com/directions/v2:computeRoutes`) |
| Env | `GOOGLE_MAPS_API_KEY` (required) |

Behaviour:

1. Origin is the caller's live GPS. There is no origin argument; the shared prompt tells the model never to ask for a starting point unless the tool says location is unavailable.
2. `mode` is mapped through `_TRAVEL_MODES` (`drive`/`car`, `walk`/`foot`, `transit`/`bus`/`train`/`public`, `bike`/`bicycle`/`cycling`). Unknown values become `DRIVE`.
3. The destination is resolved with Places Text Search biased to a 50 km circle around the caller (better for business names), falling back to plain geocoding.
4. Routes API returns duration and distance, and, when `include_directions` is true, turn-by-turn steps localised to `userdata.detected_language`.
5. Output: "{place}: about {duration} {verb} ({distance})." With directions, up to 12 numbered steps are listed, then "...and N more turns."

Failures: no coordinates returns a message asking which area they are starting from; no key returns "Travel estimates aren't configured on this line."; unresolved destination returns "I couldn't find a place called ..."; a Routes `URLError` returns "I couldn't reach the maps service just now."; no route returns "I couldn't work out a {mode} route to ...".

Gotcha: the Places and Geocoding calls that resolve the destination are not wrapped in `try`, so a network error there propagates out of the tool instead of returning the friendly message.

### `find_nearby_places`

| | |
|---|---|
| Signature | `find_nearby_places(query: str, count: int = 5, location_hint: str \| None = None, open_now: bool = False, travel_mode: str = "drive")` |
| Held by | all four agents |
| External API | Google Geocoding (for `location_hint`), Google Places API (New) Text Search with `routingParameters`; fallback Brave Search |
| Env | `GOOGLE_MAPS_API_KEY` (preferred), `BRAVE_API_KEY` (fallback) |

Behaviour:

1. Location: if `location_hint` is given and the Google key is set, the hint is geocoded and overrides GPS (the accuracy caveat is then suppressed). Otherwise the caller's GPS is used.
2. `count` is clamped to 1 to 5.
3. Google path (`_google_places_nearby`): Text Search with `rankPreference: DISTANCE`, an 8 km location bias, `routingParameters` from the caller with the chosen travel mode, and `openNow` when `open_now` is true. Results further than 50 km straight-line are dropped (the bias only ranks, it does not exclude). Rows are sorted by travel time, then straight-line distance for unroutable places. Each row shows name, travel time and distance, open/closed status, address and phone number when present.
4. If Google returns nothing (or no Google key), Brave is queried with `"{query} near me"` and `X-Loc-Lat` / `X-Loc-Long` headers.

Failures: no coordinates (and no usable hint) returns a message asking for the city or neighbourhood, to pass as `location_hint` or fall back to `web_search`; Google `URLError` returns "I couldn't reach the maps service just now..." (it does not fall through to Brave); no Brave key returns "I couldn't find any ... near the caller's location." when a Google key exists, else "Location search is not configured on this line..."; Brave `URLError` returns "I couldn't reach the search service just now...".

Gotchas: without a Google key, `location_hint` is ignored (it can only be geocoded through Google), so a caller with no GPS gets the "location isn't available" message even if they named an area. The hint geocode call is not wrapped in `try`.

### `request_appointment`

| | |
|---|---|
| Signature | `request_appointment(caller_name: str, caller_email: str, provider_name: str, preferred_start_iso: str, duration_minutes: int = 30, concern_summary: str = "")` |
| Held by | all four agents |
| External API | `POST` JSON to `APPOINTMENT_WEBHOOK_URL` (docstring: typically a Zapier Zap that creates a Google Calendar event with the caller as attendee); Supabase `appointments` and audit log |
| Env | `APPOINTMENT_WEBHOOK_URL` (required to send), Supabase vars (to persist) |
| Status | Not connected by default. Without the webhook the request is only noted. |

Logic lives in `_request_appointment(userdata, ...)`; the decorated function is a one-line wrapper.

1. Email must match `EMAIL_RE` (`^[\w.\-+]+@[\w.\-]+\.\w+$`), else the model is told to ask the caller to spell it.
2. `preferred_start_iso` must parse with `datetime.fromisoformat`, else the model is told to ask again.
3. `duration_minutes` outside 1 to 240 is reset to 30.
4. `userdata.caller_name`, `caller_email` and `preferred_provider` are updated.
5. Payload sent to the webhook:

| Field | Source |
|---|---|
| `caller_name` | argument |
| `caller_email` | argument, stripped |
| `provider_name` | argument |
| `preferred_start_iso` | parsed start, ISO format |
| `preferred_end_iso` | start + duration |
| `duration_minutes` | argument (after clamp) |
| `concern_summary` | argument, else `userdata.top_concern`, else `""` |

6. On a status below 400, for signed-in callers: `storage.insert_appointment(..., status="requested")` and an `appointment.requested` audit row.
7. Returns a confirmation that "A Google Calendar invite ... is on its way" to the caller's email.

Failures: no webhook returns "I've noted your request ... the booking system isn't connected on this line yet. You'll need to reach out to them directly..." and logs only provider name and duration (no PII); `URLError` returns "I couldn't send the request through just now..."; a status of 400 or more returns "The request didn't go through cleanly...". In practice `urlopen` raises `HTTPError` (a `URLError`) for 4xx/5xx, so the `URLError` message is the one usually seen.

Gotcha: the success message asserts a calendar invite is on its way, but the agent only knows the webhook accepted the POST. Whether an invite is sent depends entirely on the external automation.

### `recall_episodic_memory`

| | |
|---|---|
| Signature | `recall_episodic_memory(query: str)` |
| Held by | Therapist only |
| External API | Embeddings API through `embedding.embed_texts` (OpenAI-compatible client; `.env.example` points `EMBEDDING_BASE_URL` at OpenRouter); Supabase RPC `match_messages` |
| Env | `EMBEDDING_API_KEY` or `OPENAI_API_KEY`; Supabase vars |

Logic in `_recall_memory(user_id, query)`:

1. Anonymous caller returns "No prior memory available — this caller is anonymous."
2. Embedding or storage disabled returns "Long-term memory recall is not configured on this line."
3. Empty query returns "Recall query was empty; nothing to look up." Queries are cut to 500 characters.
4. The query is embedded; a failed embed returns "Memory recall failed — try again later."
5. `storage.match_messages(user_id, vector, match_count=5, min_similarity=0.7)`. No matches (including an RPC error, which `match_messages` logs and turns into `[]`) returns "Nothing similar in prior sessions came up for that query."
6. Success: up to five lines `[YYYY-MM-DD] Caller|Counselor: text`, each text cut to 280 characters, followed by an instruction to paraphrase rather than recite.

See [Memory](memory.md).

### `update_profile`

| | |
|---|---|
| Signature | `update_profile(full_name: str \| None = None, age: int \| None = None, gender: str \| None = None, email: str \| None = None, preferred_language: str \| None = None)` |
| Held by | Therapist, Psychologist |
| External API | Supabase `profiles` via `storage.upsert_profile_fields` |
| Env | Supabase vars |

Logic in `_update_profile(userdata, ...)`:

| Field | Validation |
|---|---|
| `full_name` | `sanitize_untrusted_text(max_len=80, single_line=True)` (stored-prompt-injection defence, since it is re-injected into later prompts) |
| `age` | coerced to `int`, kept only if 1 to 120 |
| `gender` | `sanitize_untrusted_text(max_len=40, single_line=True)` |
| `email` | must match `EMAIL_RE` |
| `preferred_language` | stripped, length 2 to 12 |

Invalid values are dropped silently. The result is filtered again against `_PROFILE_UPDATABLE_FIELDS`; the storage layer has its own allowlist as a second guard. After a successful upsert the values are mirrored into `userdata` (`caller_name`, `caller_email`, `age`, `gender`, `detected_language`).

Failures: anonymous returns "I can't update your profile right now — you're using this anonymously."; nothing valid returns "Nothing to update — no valid changes were given."; storage disabled returns "Profile updates aren't configured on this line right now..."; upsert returning `None` returns "I tried to update the profile but something didn't go through." Success returns "Profile updated: {fields}. Got it."

Note: setting `preferred_language` here only updates `userdata.detected_language`; it does not retune TTS or STT. The docstring directs the model to `switch_language` for in-the-moment switches.

## Agent-specific tools

These are methods on agent or task classes, not shared tools. Listed for completeness; details belong to the docs linked.

| Tool | Defined on | External dependency | Notes |
|---|---|---|---|
| `transfer_to_crisis_agent` | Therapist, Mindfulness, Psychologist | none | Handoff. See [Agents](agents.md), [Safety](safety.md). |
| `transfer_to_mindfulness_coach` | Therapist, Crisis, Psychologist | none | Handoff. |
| `transfer_to_psychologist` | Therapist, Crisis, Mindfulness | none | Handoff. |
| `transfer_to_therapist` | Crisis, Mindfulness, Psychologist | none | Handoff. |
| `start_safety_plan` | Crisis | none | Runs `SafetyPlanTask`; result stored on `userdata.safety_plan`. |
| `transfer_to_human_responder` | Crisis | LiveKit SIP via `livekit.agents.beta.workflows.WarmTransferTask`; env `CRISIS_HUMAN_NUMBER` (required), `LIVEKIT_SIP_OUTBOUND_TRUNK` (optional) | If the import fails, the number is unset, or the transfer raises, the agent speaks a fixed 988 safety fallback (`_CRISIS_SAFETY_FALLBACK`) and tells the model to stay with the caller. Not usable unless a SIP number is configured. See [Safety](safety.md). |
| `start_screening(include_depression, include_anxiety)` | Psychologist | none | Runs PHQ-9 / GAD-7 tasks. |
| `record_response`, `complete_early` | `PHQ9Task`, `GAD7Task` (`agents/tasks/`) | none | Screener task tools. |
| `record_warning_signs`, `record_coping_strategies`, `record_people_to_contact`, `record_means_to_remove` | `SafetyPlanTask` | none | Safety-plan task tools. |

No tool in the current tree is marked "coming soon" or raises `NotImplementedError`. The two that are effectively inactive in a default deployment are `request_appointment` (without `APPOINTMENT_WEBHOOK_URL`) and `transfer_to_human_responder` (without `CRISIS_HUMAN_NUMBER`).

## How to add a tool

1. **Write the logic as a plain async function** in `voice support/src/agents/tools.py`, taking `userdata` (or the specific values it needs) instead of `RunContext`. `_request_appointment`, `_update_profile` and `_recall_memory` follow this pattern so tests can call them directly; the comment in `_request_appointment` notes that reaching into the `FunctionTool` object broke across SDK versions.
2. **Add a thin wrapper** decorated with `@function_tool()`:

   ```python
   @function_tool()
   async def update_profile(
       context: RunContext,
       full_name: str | None = None,
       ...
   ) -> str:
       """Persist a caller-surfaced correction to their stored profile. ..."""
       userdata = getattr(context.session, "userdata", None)
       return await _update_profile(userdata, full_name=full_name, ...)
   ```

   The docstring is the tool description the LLM sees. State when to use it, when not to, and document each argument under `Args:`.
3. **Never raise for expected failures.** Check the env var first and return a short instruction such as "... isn't configured on this line." Wrap network calls in `asyncio.to_thread` with a timeout and catch the errors you expect. Do not log PII (see the no-webhook branch of `_request_appointment`).
4. **Treat free text as untrusted** if it will be stored or re-injected into prompts: use `sanitize_untrusted_text` from `voice support/src/sanitize.py`.
5. **Give it to agents** by importing it in the agent module and adding it to `tools=[...]` in `__init__`. Decide deliberately whether Crisis should have it; Crisis has the narrowest tool set.
6. **Describe it in the agent prompt's tools section** (each agent's instructions list its tools in plain language). If it touches TTS, use `_effective_tts(session)`; if it changes speed or volume, call `voice_baseline(tts)` first.
7. **Document env vars** in `voice support/.env.example` and in [Configuration](configuration.md), and add the tool to this doc.
8. **Add offline tests** under `voice support/tests/`, calling the pure function and monkeypatching `storage`, `embedding` or `urlopen` as `test_scheduling.py`, `test_update_profile.py`, `test_recall.py` and `test_location.py` do.

## Gotchas and invariants

- Only `URLError` is caught around network calls. A socket timeout during a read, or a JSON decode error, escapes the tool.
- In `get_travel_estimate` and `find_nearby_places`, the Places/Geocoding resolution calls are outside the `try`.
- The `resp.status != 200` branches in the Google and Brave helpers rarely run, because `urlopen` raises `HTTPError` for non-2xx responses.
- Location tools read live participant attributes each call; coordinates are never persisted by these tools.
- `request_appointment` writes the caller's name and email into `userdata` before the webhook is attempted, even if the send then fails.

## Tests

| File | Covers |
|---|---|
| `voice support/tests/test_location.py` | Formatting helpers, accuracy caveat, `_caller_latlng` fallback, Places ranking/capping/`openNow`/routing payload, no-location message, business-name resolution via Places, hint overriding GPS. |
| `voice support/tests/test_scheduling.py` | Invalid email, unparseable start, no-webhook fallback, webhook payload shape. |
| `voice support/tests/test_update_profile.py` | Anonymous, empty, blank, storage disabled, range/email validation, int coercion, persistence and `userdata` mirroring, partial updates, upsert failure. |
| `voice support/tests/test_recall.py` | Anonymous, disabled, empty query, embed failure, no matches, formatting, truncation. |
| `voice support/tests/test_prompt_injection.py` | Sanitisation on `_update_profile`. |

## Related docs

- [Agents](agents.md): tool lists and prompts per agent.
- [Voice output](voice-output.md): `set_voice_tone`, `_effective_tts`, voice overrides.
- [Emotion detection](emotion.md)
- [Language](language.md): `switch_language` and STT/TTS language helpers.
- [Memory](memory.md): episodic recall and embeddings.
- [Safety](safety.md): crisis tools and human transfer.
- [Data model](data-model.md): `profiles`, `appointments`, audit log.
- [Configuration](configuration.md)
