# HTTP API and LiveKit contract

This document lists every HTTP endpoint Kensho exposes, across the FastAPI service in `voice support/src/api.py`, the Express server in `frontend/server.js`, the Vercel serverless functions in `frontend/api/`, and the Supabase Edge Function in `supabase/functions/rebuild-formulation/`. It also covers how LiveKit access tokens are minted, how the voice agent is dispatched into a room, which participant attributes and data packets pass between browser and agent, and how Supabase JWTs are verified. Read it before changing the token endpoint, the session page, or the agent's room handling.

## Overview

There are two implementations of the token-mint endpoint with the same response shape:

| Implementation | File | Used by | JWT algorithms | Rate limit | `canUpdateOwnMetadata` grant |
| --- | --- | --- | --- | --- | --- |
| Node (shared handler) | `frontend/src/routes/livekit-token.js` | Express (`frontend/server.js`) and Vercel (`frontend/api/livekit-token.js` re-exports it) | HS256 via `SUPABASE_JWT_SECRET`, or asymmetric (ES256/RS256/EdDSA) via the project JWKS | 10 mints per user per hour, in memory | Yes |
| Python | `voice support/src/api.py` (`livekit_token`) | Only when the browser's `apiBaseUrl` points at it, or for local testing | HS256 only | None | No |

The React app calls `POST {apiBaseUrl}/api/livekit-token` from `frontend/src/pages/SessionPage.tsx` (`startCall`). `apiBaseUrl` comes from `frontend/src/lib/config.ts` and is empty by default, so in practice the request goes to the same origin as the web app, which means the Node handler.

```
Browser (SessionPage)                Node handler / FastAPI            LiveKit Cloud              Agent worker
  | supabase.auth.getSession()            |                                  |                          |
  | POST /api/livekit-token  ------------>| verify Supabase JWT              |                          |
  |   Authorization: Bearer <access_token>| identity = sub                   |                          |
  |                                       | room = voice-support-<sub>-<hex> |                          |
  |<---- { wsUrl, token, identity, ... } -| roomConfig.agents=[voice-support]|                          |
  | room.connect(wsUrl, token) ------------------------------------------->  | dispatch "voice-support" |
  |                                                                          |------------------------->|
  | setAttributes({user_lang, user_tz})  ----------------------------------->|  participant attributes  |
  | setMicrophoneEnabled(true)                                               |                          |
  | setAttributes({user_lat, user_lng, user_accuracy})  (if location allowed)|                          |
  |<---------------- audio, transcriptions, agent_name attribute ------------|<-------------------------|
```

## Endpoint reference

### Node: Express (`frontend/server.js`) and Vercel (`frontend/api/`)

| Method | Path | Auth | Source | Notes |
| --- | --- | --- | --- | --- |
| GET | `/api/config` | None | Express: inline route in `server.js`. Vercel: `frontend/api/config.js` (see gotcha on git tracking) | Public runtime config as JSON |
| POST | `/api/livekit-token` | `Authorization: Bearer <Supabase access token>` | `frontend/src/routes/livekit-token.js` (`livekitTokenHandler`) | Mints a LiveKit token and dispatches the agent |
| GET | `/` | None | Express only; Vercel serves `dist/index.html` as a static file | Prerendered landing page |
| GET | `/login`, `/signup`, `/reset-password`, `/profile`, `/session` (with or without trailing slash) | None (auth is enforced client-side) | Express `APP_ROUTES`; Vercel `rewrites` in `frontend/vercel.json` | Serves `dist/app.html`, the empty SPA shell |
| GET | `/legacy-assets/*` | None | Express only | Static files from `frontend/assets/` |
| any | anything else | None | Express 404 handler; Vercel serves `dist/404.html` | HTML clients get `dist/404.html` with status 404; others get `{"error": "Not found"}` with 404 |

#### GET /api/config

Response (`200`, `Cache-Control: no-store, max-age=0`):

```json
{
  "supabaseUrl": "https://xxxx.supabase.co",
  "supabaseAnonKey": "<anon key>",
  "livekitUrl": "wss://xxxx.livekit.cloud",
  "apiBaseUrl": "",
  "agentName": "voice-support"
}
```

- Express reads `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `LIVEKIT_URL`, `API_BASE_URL`, `AGENT_NAME`. It logs a warning, but still returns `200`, when any of the first three is missing.
- `frontend/api/config.js` also falls back to the `VITE_`-prefixed names (`VITE_SUPABASE_URL` and so on).
- The browser only calls this when the build-time `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` are both empty (`loadConfig` in `frontend/src/lib/config.ts`). See [Frontend](frontend.md#runtime-configuration).

#### POST /api/livekit-token (Node)

Request: no body. Headers: `Authorization: Bearer <access_token>`, where the token is `session.access_token` from `supabase.auth.getSession()`.

Success response (`200`):

```json
{
  "wsUrl": "wss://xxxx.livekit.cloud",
  "token": "<LiveKit JWT>",
  "identity": "<supabase user uuid>",
  "roomName": "voice-support-<uuid>-<8 hex chars>",
  "agentName": "voice-support"
}
```

The session page uses only `wsUrl` and `token`.

Errors (all JSON with a `detail` field):

| Status | `detail` | Cause |
| --- | --- | --- |
| 405 | `method not allowed` | Method other than POST |
| 401 | `missing bearer token` | Header missing or not `Bearer ...` (case-insensitive scheme) |
| 401 | `invalid token` | Header not decodable, signature or audience check failed, required secret or URL not configured, or no `sub` claim. The specific reason is only logged (`console.warn`) |
| 429 | `too many sessions — try again later` | More than `RATE_LIMIT_MAX` (10) mints for this user in the current one-hour window |
| 500 | `livekit not configured` | `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` or `LIVEKIT_URL` unset |

Note that a missing `SUPABASE_JWT_SECRET` or `SUPABASE_URL` shows up as `401 invalid token` here, not as a 500.

### Python: FastAPI (`voice support/src/api.py`)

Started with `uvicorn src.api:app` (see `voice support/run.sh`, `run_api`). Default port 8000 (`API_PORT`).

| Method | Path | Auth | Handler | Notes |
| --- | --- | --- | --- | --- |
| GET | `/config.js` | None | `runtime_config` | JavaScript, not JSON |
| POST | `/api/livekit-token` | Bearer Supabase JWT (HS256) | `livekit_token` | Same response shape as the Node handler |
| GET | `/healthz` | None | `healthz` | `{"ok": true}` |
| GET | `/*` | None | `StaticFiles` mount | Only when `FRONTEND_DIR` is set or `../frontend` exists. See gotchas |

#### GET /config.js

Returns `application/javascript; charset=utf-8` with `Cache-Control: no-store`:

```js
// Auto-generated runtime config. Do not edit.
window.KENSHO_CONFIG = {
  supabaseUrl: '...',
  supabaseAnonKey: '...',
  livekitUrl: '...',
  apiBaseUrl: '...',
  agentName: 'voice-support',
};
```

The React app does not read `window.KENSHO_CONFIG` anywhere (it uses `/api/config` or build-time `VITE_*` vars), so this endpoint is only relevant to tests (`voice support/tests/test_api.py::test_config_js_renders_public_config`) and the old static-HTML frontend.

#### POST /api/livekit-token (FastAPI)

Request and success response are the same as the Node handler. The response model is `TokenResponse`.

| Status | `detail` | Cause |
| --- | --- | --- |
| 401 | `missing bearer token` | Header missing or not `Bearer ...` (`get_caller`) |
| 401 | `invalid token` | Any `jwt.PyJWTError` (bad signature, expired, wrong audience, missing `exp` or `sub`), or empty `sub` |
| 500 | `auth not configured` | `SUPABASE_JWT_SECRET` unset |
| 500 | `livekit not configured` | Any of `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `LIVEKIT_URL` unset |
| 422 | FastAPI validation body | Not expected in practice; there are no body parameters |

CORS (`CORSMiddleware`): origins come from `API_CORS_ORIGINS` (comma-separated). Unset means no cross-origin requests are allowed, and a warning is logged at import. Methods `GET, POST, OPTIONS`; headers `Authorization, Content-Type`; `allow_credentials=False`.

### Supabase Edge Function: rebuild-formulation

| Method | Path | Auth | Source |
| --- | --- | --- | --- |
| POST | `{SUPABASE_URL}/functions/v1/rebuild-formulation` | Caller's Supabase access token | `supabase/functions/rebuild-formulation/index.ts` |
| OPTIONS | same | None | CORS preflight, returns `ok` |

The browser calls it after a session delete in `deleteSession` (`frontend/src/lib/profile.ts`) through `supabase.functions.invoke('rebuild-formulation', { method: 'POST' })`. It does not wait for the result.

The handler validates the token with `admin.auth.getUser(token)` using the service-role client. It rebuilds the case formulation only when the user has no `case_formulations` row. The rebuild runs after the response returns, through `EdgeRuntime.waitUntil(rebuild(...))`.

| Status | Body | Cause |
| --- | --- | --- |
| 202 | `{"status": "rebuilding"}` | No formulation row, so a rebuild was started |
| 200 | `{"status": "up_to_date"}` | A formulation row already exists |
| 401 | `{"error": "missing bearer token"}` / `{"error": "invalid token"}` | No token, or `getUser` failed |
| 405 | `{"error": "method not allowed"}` | Not POST or OPTIONS |
| 500 | `{"error": "lookup failed"}` | Counting `case_formulations` failed |
| 503 | `{"error": "rebuild not configured"}` | `FORMULATION_API_KEY` unset |

CORS: `Access-Control-Allow-Origin: *`, methods `POST, OPTIONS`. For the rebuild logic and the `set_formulation_if_current` RPC, see [Memory](memory.md).

### Supabase PostgREST (direct from the browser)

The frontend reads Supabase tables directly with the anon key and the user's session. These are not Kensho endpoints, but they are part of the client contract. They are listed in `frontend/src/lib/profile.ts` and limited by `supabase/migrations/20261023000000_lock_down_client_access.sql`:

- `SELECT` on `profiles`, `sessions`, `messages`, `session_notes`, `screeners`, `safety_plans`.
- `UPDATE` on `profiles`, limited to the columns `full_name, phone, age, gender, preferred_language, timezone, consent_screener_history, consent_family_extraction, voice_preferences`.
- `rpc('delete_session_cascade', { p_session_id })`, which returns `true` when it deleted something.

See [Data model](data-model.md) for the tables.

## LiveKit token minting and agent dispatch

Both implementations build the token the same way:

| Field | Value | Code |
| --- | --- | --- |
| Identity | Supabase `sub` (user UUID) | `new AccessToken(apiKey, apiSecret, { identity: userId })`; Python `.with_identity(user_id)` |
| Room | `voice-support-${sub}-${randomBytes(4).hex}`, a fresh room for every call | `roomName` in both files |
| Grants (Node) | `roomJoin: true, room: roomName, canUpdateOwnMetadata: true` | `at.addGrant(...)` |
| Grants (Python) | `room_join=True, room=room_name` | `lk.VideoGrants(...)` |
| Dispatch | `RoomConfiguration{ agents: [RoomAgentDispatch{ agentName: AGENT_NAME }] }` | `at.roomConfig = ...`; Python `.with_room_config(...)` |
| TTL | Library default; no explicit TTL is set | |
| Metadata | None; the token carries no participant metadata | |

`AGENT_NAME` defaults to `voice-support`. The worker registers under that name in `voice support/src/agent.py` (`@server.rtc_session(agent_name="voice-support", ...)`). The worker's name is hardcoded and not read from `AGENT_NAME`.

### How the agent identifies the caller

`identify_caller` in `voice support/src/agents/hydration.py` uses only `participant.identity`, and only if it matches a UUID regex. The identity is signed into the token after JWT verification, so the client cannot forge it. `participant.metadata` is ignored on purpose. A non-UUID identity, such as one from a test token, results in an anonymous session: hydration has no user, and no `sessions` row is created.

## Browser and agent room contract

### Participant attributes set by the browser (local participant)

All of these are set in `frontend/src/pages/SessionPage.tsx` after `room.connect()` resolves. They need the `canUpdateOwnMetadata` grant.

| Attribute | Value | Set in | Read by the agent in |
| --- | --- | --- | --- |
| `user_lang` | Base language code from `getLanguage()` (`en`, `bn`, `hi`, `ur`, `ar`, `ta`) | `startCall`, before the mic is enabled | `voice_support` in `agent.py` (at join, and in the `participant_attributes_changed` handler, which retunes STT/TTS through `apply_session_language`) |
| `user_tz` | `Intl.DateTimeFormat().resolvedOptions().timeZone` | `startCall`, together with `user_lang` | `_apply_caller_timezone` in `agent.py` (validated against tzdata) |
| `user_lat`, `user_lng` | Stringified coordinates | `shareDeviceLocation` (fast coarse fix, then `watchPosition`) | Snapshot at join in `agent.py`; live reads in `voice support/src/agents/tools.py` |
| `user_accuracy` | Rounded metres, as a string | `shareDeviceLocation` | `voice support/src/agents/tools.py` |

The agent reads attributes the moment `wait_for_participant()` returns, which is usually before the browser has set them. The `participant_attributes_changed` handler exists to cover that race. See [Language](language.md) and [Tools](tools.md).

### Attributes set by the agent

| Attribute | Value | Set in | Read by the browser in |
| --- | --- | --- | --- |
| `agent_name` | `Therapist`, `Psychologist`, `Mindfulness Coach`, `Crisis Support`, falling back to `Kensho` (`_AGENT_DISPLAY_NAMES`) | `publish_agent_identity` in `voice support/src/agents/tools.py`, on each handoff | `readAgentName` in `SessionPage.tsx`. It labels transcript lines and inserts a "Transferring call…" line when the name changes away from a real agent |

### Typed text: data channel

When the user types a message, the browser publishes a reliable data packet on topic `lk.chat` with the UTF-8 JSON payload `{"type": "user_text", "text": "..."}` (`sendUserText`). The agent's `on_data_received` in `agent.py` drops the packet unless:

- the topic is `lk.chat`;
- the sender identity equals the identity captured at session start;
- the packet is at most `_MAX_CHAT_PACKET_BYTES` (16 KiB) and is valid JSON;
- `type == "user_text"`, and `text` is a non-empty string of at most `_MAX_CHAT_TEXT_CHARS` (2000) characters after stripping.

Accepted text starts the safety check (`check_typed_turn`) and then calls `session.generate_reply(user_input=text)`. See [Safety](safety.md).

### Transcripts and agent state

The browser renders only final segments from `RoomEvent.TranscriptionReceived`. Speaking or listening state comes from `RoomEvent.ActiveSpeakersChanged`: any remote speaker sets the state to `speaking`. See [Frontend](frontend.md#session-page).

## JWT verification against Supabase

### Node (`verifySupabaseJwt`)

1. `decodeProtectedHeader(token)`. If that fails, the token is rejected as malformed.
2. If `alg === 'HS256'`: `jwtVerify` with `SUPABASE_JWT_SECRET`, `algorithms: ['HS256']`, `audience: 'authenticated'`.
3. Otherwise: `jwtVerify` against `createRemoteJWKSet(${SUPABASE_URL}/auth/v1/.well-known/jwks.json)` with `audience: 'authenticated'`. The JWKS fetcher is created once per process and cached (`getJwks`).
4. The handler then requires a truthy `sub`.

`jose` checks `exp` when the claim is present, but this code does not mark `exp` as required.

### Python (`_verify_supabase_jwt`)

`jwt.decode(token, SUPABASE_JWT_SECRET, algorithms=["HS256"], audience="authenticated", options={"require": ["exp", "sub"]})`. There is no JWKS path, so FastAPI rejects tokens from a Supabase project that has moved to asymmetric signing keys.

### Edge Function

`admin.auth.getUser(token)` asks Supabase Auth to validate the token. The function does no local signature verification.

## Configuration

| Variable | Used by | Default | Purpose |
| --- | --- | --- | --- |
| `LIVEKIT_URL` | Node handler, FastAPI, `/api/config`, `/config.js` | none | `wss://` URL returned as `wsUrl` |
| `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | Node handler, FastAPI | none | Sign LiveKit tokens. Server-only |
| `SUPABASE_URL` | Node handler (JWKS), `/api/config`, `/config.js` | none | Supabase project URL |
| `SUPABASE_ANON_KEY` | `/api/config`, `/config.js` | none | Public anon key |
| `SUPABASE_JWT_SECRET` | Node handler (HS256 path), FastAPI | none | Legacy HS256 secret. Server-only |
| `AGENT_NAME` | Node handler, FastAPI, config endpoints | `voice-support` | Agent name to dispatch. Must equal the worker's hardcoded name |
| `API_BASE_URL` | `/api/config`, `/config.js` | empty | Origin prefix for the token call |
| `API_CORS_ORIGINS` | FastAPI | unset (no CORS) | Allowed origins |
| `FRONTEND_DIR` | FastAPI | `../frontend` if it exists | Static mount directory |
| `API_PORT` | `run.sh` | `8000` | Uvicorn port |
| `PORT` | Express | `3000` | Express port |
| `FORMULATION_API_KEY` | Edge Function | none (503 without it) | OpenAI-compatible key for the rebuild |
| `FORMULATION_BASE_URL` | Edge Function | `https://api.openai.com/v1` | Chat-completions base URL |
| `FORMULATION_MODEL` | Edge Function | `gpt-4o` | Model for the rebuild |
| `SUPABASE_SERVICE_ROLE_KEY` | Edge Function (provided by the platform) | platform | Admin client |

| Constant | Value | Location |
| --- | --- | --- |
| `RATE_LIMIT_MAX` | 10 | `frontend/src/routes/livekit-token.js` |
| `RATE_LIMIT_WINDOW_MS` | 3,600,000 (1 h) | same |
| Room suffix | 4 random bytes (8 hex chars) | both token handlers |
| `REBUILD_ATTEMPTS` | 3 | `supabase/functions/rebuild-formulation/index.ts` |

## Extension points

### How to add a new participant attribute

1. Set it in `SessionPage.tsx` with `room.localParticipant.setAttributes({...})` after `room.connect()`.
2. Read it in `agent.py` at join, and handle it in `_on_attributes_changed` for late arrival.
3. Treat it as untrusted browser input: validate and length-cap it, the way `_apply_caller_timezone` does.
4. Keep the `canUpdateOwnMetadata` grant in whichever token handler is in use.

### How to add a new HTTP endpoint for the web app

Add a route module under `frontend/src/routes/`. Mount it in `server.js` for local runs, and add a matching file under `frontend/api/` for Vercel, following the re-export pattern in `frontend/api/livekit-token.js`. Add the path to `PRIVATE_ROUTES` in `frontend/src/seo/files.ts` only if it is not under `/api/`, which is already disallowed.

## Gotchas and invariants

- The worker's agent name is a literal in `@server.rtc_session(agent_name="voice-support")`. Setting `AGENT_NAME` to anything else in the web tier dispatches to an agent that does not exist, and no agent joins the room.
- The FastAPI token does not grant `canUpdateOwnMetadata`. If the browser is pointed at FastAPI (`apiBaseUrl`), `setAttributes` fails, so the agent never receives `user_lang`, `user_tz` or location. The session page logs a warning and carries on.
- FastAPI accepts HS256 only; the Node handler also accepts JWKS-signed tokens. Keep them in sync or retire one.
- The Node rate limit lives in process memory. On Vercel each function instance has its own map and loses it on cold start, so treat the limit as best-effort. The comment above it says "max 3 token mints" but the code uses 10.
- `frontend/api/config.js` exists in the working tree but is ignored by the `config.js` pattern in `frontend/.gitignore` and is not tracked. A Vercel deployment built from git will not include `/api/config`. See [Deployment](deployment.md#vercel-deploy).
- The FastAPI static mount serves every file under `FRONTEND_DIR` (Starlette `StaticFiles` does not hide dotfiles), and `run.sh` binds `0.0.0.0`. With the default `../frontend` and a local `frontend/.env`, `GET /.env` returns the web tier's secrets. Set `FRONTEND_DIR` to a directory that does not exist (as `tests/test_api.py` does), or point it at `frontend/dist`, when running the API.
- A token is valid only for its single room. Every call gets a new room name, so the agent always starts a new job, and the session row is keyed by `livekit_room_name`.

Open question: is the FastAPI token endpoint still used in any deployment, or is it kept only for tests and local experiments? The React app always calls the same-origin Node handler unless `API_BASE_URL` / `VITE_API_BASE_URL` is set.

## Related docs

- [Frontend](frontend.md)
- [Deployment](deployment.md)
- [Agent runtime](agent-runtime.md)
- [Language](language.md)
- [Tools](tools.md)
- [Safety](safety.md)
- [Memory](memory.md)
- [Data model](data-model.md)
