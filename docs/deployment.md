# Deployment

This document covers running Kensho locally and deploying its three production pieces: the voice agent worker on LiveKit Cloud Agents, the web app and token endpoint on Vercel, and the `rebuild-formulation` Edge Function on Supabase. It lists the secrets each service needs and ends with a post-deploy checklist. Commands are taken from repo files: `voice support/Dockerfile`, `voice support/run.sh`, `voice support/README.md`, `frontend/package.json`, `frontend/README.md`, and the function header in `supabase/functions/rebuild-formulation/index.ts`. The Supabase CLI commands are not scripted anywhere in the repo and are marked as such.

## Overview

```
                      +-------------------------------+
 Browser  ----------> | Vercel: frontend/             |  static dist/ + /api/livekit-token (+ /api/config)
   |                  +-------------------------------+
   |  supabase-js (anon key, user session)       |  mints token, dispatches "voice-support"
   v                                             v
 +--------------------+            +----------------------------+
 | Supabase           | <--------- | LiveKit Cloud              |
 |  Auth, Postgres    |  service   |  rooms + hosted agent      |
 |  Edge Function:    |  role      |  (voice support/Dockerfile)|
 |  rebuild-formulation            +----------------------------+
 +--------------------+
```

| Service | Source | Deployed with | Config file |
| --- | --- | --- | --- |
| Agent worker | `voice support/` | `lk agent create` / `lk agent deploy` | `voice support/livekit.toml`, `Dockerfile`, `.dockerignore` |
| Web app and token API | `frontend/` | Vercel, with Root Directory `frontend` | `frontend/vercel.json`, `frontend/package.json` |
| Edge Function | `supabase/functions/rebuild-formulation/` | Supabase CLI (not scripted in repo) | none in repo (no `supabase/config.toml`) |
| Database grants | `supabase/migrations/` | Supabase CLI or SQL editor (not scripted in repo) | |
| FastAPI token service | `voice support/src/api.py` | Not deployed by any file in the repo; local use only | |

## Local development

### Backend (agent worker)

`voice support/run.sh` expects a virtualenv at `voice support/.venv`. The container uses Python 3.11 (`ARG PYTHON_VERSION=3.11` in the Dockerfile), so use the same version locally.

```sh
cd "voice support"
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env                       # fill in keys, see "Secrets per service"
.venv/bin/python src/agent.py download-files   # VAD, turn detector and other model weights (same step as the Dockerfile)
./run.sh agent                             # cd src && ../.venv/bin/python agent.py dev
```

`load_environment()` (`voice support/src/config/settings.py`) calls `load_dotenv()`, so `.env` in `voice support/` is picked up.

`run.sh` modes:

| Command | Runs |
| --- | --- |
| `./run.sh` or `./run.sh both` | Agent worker and FastAPI, both killed on Ctrl-C |
| `./run.sh agent` | `agent.py dev` from `src/` |
| `./run.sh api` | `uvicorn src.api:app --reload --host 0.0.0.0 --port ${API_PORT:-8000}` |

The web app does not need the FastAPI service, because the Node handler in `frontend/` mints tokens. If you do run it, read the static-mount warning under [Gotchas](#gotchas-and-invariants) first.

Offline tests: `cd "voice support" && .venv/bin/python -m pytest`. See [Testing](testing.md) for which tests need live credentials.

### Frontend

```sh
cd frontend
npm install
cp .env.example .env      # SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_JWT_SECRET, LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET
npm run dev               # Express on :3000 plus Vite on :5173 (proxy /api -> :3000)
```

Open `http://localhost:5173`. The `LIVEKIT_*` values must belong to the same LiveKit project the local worker connects to, or the dispatched agent will never join. For a production-like run, use `npm run build && npm start`. See [Frontend](frontend.md#running-locally).

## LiveKit Cloud agent deploy

### Image

`voice support/Dockerfile` is a two-stage build:

1. `base`: `python:3.11-slim`, with `HF_HOME=/app/.cache/huggingface` so that models downloaded at build time are copied into the final image.
2. `build`: installs `gcc g++ python3-dev`, creates `/app/.venv`, runs `pip install -r requirements.txt`, then `COPY . .` and `python src/agent.py download-files`.
3. Final stage: non-root `appuser` (UID 10001), copies `/app` from the build stage, and runs `CMD ["python", "src/agent.py", "start"]` (worker mode).

`.dockerignore` keeps out `tests/`, Python caches, virtualenvs, `.env` and `.env.*`, editor files, `README.md`, `.git/`, `frontend/`, `.agents/` and `.claude/`. It does not exclude `models/`, which is needed because `.env.example` points `EMOTION_MODEL_PATH` at `/app/models/ser/sed_backbone.onnx` and `EMOTION_MEL_FB` at `/app/models/ser/sed_melfb.npy`. It also does not exclude `evals/`, `logs/` or `scripts/`, so those end up in the image as well.

### Target project and agent

`voice support/livekit.toml` pins the deploy target:

```toml
[project]
  subdomain = "mental-support-ii6mslgp"

[agent]
  id = "CA_C4Fzstq23dgy"
```

Run `lk` commands from `voice support/` so the CLI finds this file and the Dockerfile.

### Commands

These come from the Dockerfile header and `voice support/README.md`:

```sh
cd "voice support"
lk cloud auth            # one-time CLI login
lk agent create          # first deploy only: registers the agent, builds and deploys
lk agent deploy          # later deploys after code changes
lk agent update-secrets  # push secrets (README: --secrets-file=<file> or --secrets KEY=VALUE)
lk agent status
lk agent logs
```

`livekit.toml` already has an agent `id`, so the agent is registered and `lk agent deploy` is the normal command. Use `lk agent create` only to set up a new agent.

LiveKit Cloud injects `LIVEKIT_URL`, `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` at runtime (Dockerfile comment). Do not include them in the secrets you push.

The worker registers as `voice-support` (`@server.rtc_session(agent_name="voice-support")` in `voice support/src/agent.py`). That must match `AGENT_NAME` (default `voice-support`) on the token-minting side.

## Vercel deploy

From `frontend/README.md`, checked against the repo:

1. Project Settings, General: set Root Directory to `frontend`.
2. Set the environment variables listed below.
3. Deploy. The build command is `npm run build` (from `package.json`; `vercel.json` does not override it), and the output goes to `dist/`. Files in `frontend/api/` become serverless functions. `frontend/api/livekit-token.js` re-exports `frontend/src/routes/livekit-token.js`.

`vercel.json` adds rewrites from `/(login|signup|reset-password|profile|session)` (with or without a trailing slash) to `/app.html`, and the security headers described in [Frontend](frontend.md#security-headers-and-csp). Unknown paths get `dist/404.html` with status 404.

### How the browser gets config on Vercel

`loadConfig` uses build-time `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` if both are set. Otherwise it calls `GET /api/config`. That function is `frontend/api/config.js`, which is ignored by `frontend/.gitignore` (pattern `config.js`) and is not in git. So:

- If Vercel builds from the git repository, set `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` (optionally `VITE_LIVEKIT_URL`, `VITE_API_BASE_URL`, `VITE_AGENT_NAME`), because `/api/config` will not exist.
- Alternatively, stop ignoring `frontend/api/config.js` and commit it.

Open question: does the current production deployment come from git or from the Vercel CLI uploading the working tree, and which of these two config paths is it actually using?

## Supabase

### Edge Function: rebuild-formulation

The function is at `supabase/functions/rebuild-formulation/` (`index.ts` and `prompts.ts`). `prompts.ts` is generated; regenerate it after changing the aggregate prompts in the Python agent:

```sh
cd "voice support"
.venv/bin/python scripts/gen_edge_prompts.py
```

`tests/test_formulation.py::test_edge_function_prompts_in_sync` fails if the generated file is stale.

Deploy (standard Supabase CLI usage; the repo has no script or `config.toml` for it, so the project must be linked first):

```sh
supabase functions deploy rebuild-formulation
supabase secrets set FORMULATION_API_KEY=... FORMULATION_BASE_URL=... FORMULATION_MODEL=...
```

The function header says `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are provided by the platform. Without `FORMULATION_API_KEY` the function returns `503 rebuild not configured`.

The function checks the caller's token itself (`admin.auth.getUser`). Open question: whether gateway-level JWT verification (`verify_jwt`) is left on in the deployed function is not recorded in the repo.

### Database migrations

`supabase/migrations/` contains only `20261023000000_lock_down_client_access.sql`. That migration revokes client grants, re-grants the reads and the profile columns the frontend uses, and grants `execute` on `delete_session_cascade`. It assumes the tables and functions already exist. Open question: the base schema (tables, RLS policies, `delete_session_cascade`, `set_formulation_if_current`) is not in this directory, so where is it versioned? See [Data model](data-model.md).

### Auth settings

Two settings live in the Supabase dashboard, as code comments in `frontend/src/lib/auth.ts` and `frontend/src/App.tsx` (`RecoveryRedirect`) point out:

- Auth, URL Configuration, Redirect URLs must include `https://<domain>/reset-password` and `https://<domain>/`. If they are missing, recovery links fall back to the Site URL.
- The Google provider must be enabled for "Continue with Google".

## Secrets per service

### Agent worker (LiveKit Cloud secrets, or local `voice support/.env`)

From `voice support/.env.example` and the `os.getenv` calls under `voice support/src/`. The full list, with defaults, is in [Configuration](configuration.md).

| Variable | Required | Purpose |
| --- | --- | --- |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | Local only; injected in the cloud | Worker connection |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | For persistence | Storage layer (service role) |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_TEMPERATURE`, plus the provider key (for example `OPENROUTER_API_KEY` or `OPENAI_API_KEY`) | Yes | Conversation LLM (`build_llm` in `src/config/models.py`) |
| `DEEPGRAM_API_KEY` | Yes | STT |
| `CARTESIA_API_KEY` | Yes | TTS |
| `FORMULATION_API_KEY`, `FORMULATION_BASE_URL`, `FORMULATION_MODEL` | For memory | Session notes and case formulation |
| `EMBEDDING_API_KEY`, `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL` | For recall | Embeddings |
| `BRAVE_API_KEY`, `GOOGLE_MAPS_API_KEY` | Optional | Search and location tools |
| `APPOINTMENT_WEBHOOK_URL` | Optional | `request_appointment` tool |
| `CRISIS_HUMAN_NUMBER`, `LIVEKIT_SIP_OUTBOUND_TRUNK` | Optional | Warm transfer to a human |
| `EMOTION_AWARE`, `EMOTION_MODEL_PATH`, `EMOTION_MEL_FB`, `EMOTION_CONFIDENCE_FLOOR`, `EMOTION_ALLOW_POSITIVE` | Optional | Emotion layer |

`SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET` and `API_CORS_ORIGINS` in `.env.example` are used only by the FastAPI service, not by the worker.

### Vercel (web app and token function)

| Variable | Secret | Read by |
| --- | --- | --- |
| `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | Yes | `src/routes/livekit-token.js` |
| `LIVEKIT_URL` | No | token handler (`wsUrl`), `/api/config` |
| `SUPABASE_JWT_SECRET` | Yes | token handler, HS256 path. Optional once the project uses asymmetric keys |
| `SUPABASE_URL` | No | token handler (JWKS), `/api/config` |
| `SUPABASE_ANON_KEY` | No | `/api/config` |
| `AGENT_NAME` | No | token handler. Leave unset or set it to `voice-support` |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` (and optional `VITE_LIVEKIT_URL`, `VITE_API_BASE_URL`, `VITE_AGENT_NAME`) | No; build time | `src/lib/config.ts` |

### Supabase Edge Function

| Variable | Source |
| --- | --- |
| `FORMULATION_API_KEY` | `supabase secrets` (required) |
| `FORMULATION_BASE_URL` | optional, default `https://api.openai.com/v1` |
| `FORMULATION_MODEL` | optional, default `gpt-4o` |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | provided by the platform |

## Post-deploy verification checklist

Web tier:

- [ ] `curl -s https://<domain>/ | grep -c '<h1'` is at least 1, because the landing page is prerendered. (`frontend/README.md` suggests `curl -A GPTBot https://<domain>/`.)
- [ ] `curl -s https://<domain>/login` returns the shell with `<div id="root"></div>` and `noindex, follow`.
- [ ] `curl -sI https://<domain>/does-not-exist` returns `404`.
- [ ] `curl -sI https://<domain>/` shows `Content-Security-Policy`, `X-Frame-Options: DENY` and `Permissions-Policy`.
- [ ] `https://<domain>/robots.txt`, `/sitemap.xml` and `/llms.txt` are served.
- [ ] If the deployment relies on it, `curl https://<domain>/api/config` returns JSON with non-empty `supabaseUrl` and `supabaseAnonKey`.
- [ ] `curl -s -X POST https://<domain>/api/livekit-token` returns `401 {"detail":"missing bearer token"}`.
- [ ] `curl -s https://<domain>/api/livekit-token` (GET) returns `405`.

Agent:

- [ ] `lk agent status` (from `voice support/`) shows the agent running.
- [ ] `lk agent logs` shows the worker registered, and a job for a `voice-support-<uuid>-<hex>` room when you start a call.

End to end, in a browser:

- [ ] Sign up. Rows appear in `auth.users` and `public.profiles`.
- [ ] Start a session on `/session`. The status changes from "Connecting…" to "Listening", and the agent greets you.
- [ ] The agent logs show `caller declared language via attributes` or `caller language arrived via attributes`, which confirms `user_lang` arrived (it needs the `canUpdateOwnMetadata` grant).
- [ ] Type a message in the composer and confirm the agent replies (the `lk.chat` path).
- [ ] End the call. A `public.sessions` row has `duration_seconds` and `agents_traversed`, and the session appears on `/profile`.
- [ ] Delete that session on `/profile`. The delete succeeds, and the Edge Function logs show `rebuilding` or `up_to_date`.
- [ ] Request a password reset. The link opens `/reset-password` and shows the account email.

## Gotchas and invariants

- `AGENT_NAME` on the web tier and the literal `agent_name="voice-support"` in `agent.py` must match. Nothing checks this.
- The FastAPI static mount (`voice support/src/api.py`, `_frontend_dir`) defaults to `../frontend` and serves every file there, including `frontend/.env`, on `0.0.0.0:8000`. Do not run `./run.sh` or `./run.sh api` on a shared network with the default setting. Set `FRONTEND_DIR` to a directory that does not exist to turn the mount off.
- `frontend/api/config.js` is git-ignored. See [Vercel deploy](#vercel-deploy).
- The FastAPI token handler verifies HS256 only and does not grant `canUpdateOwnMetadata`. Do not point production `API_BASE_URL` at it without fixing both.
- `voice support/README.md` is outdated in parts that affect deployment. It describes an `IntakeAgent`, static HTML pages (`auth/Log In.html`, `js/*.js`) and verification with `curl .../config.js` on Vercel. Vercel has no `/config.js`; the Node config endpoint is `/api/config`.
- `lk agent deploy` builds from the local `voice support/` directory, so untracked files that `.dockerignore` does not exclude (for example `logs/`) are included in the image.

## Related docs

- [API](api.md)
- [Frontend](frontend.md)
- [Configuration](configuration.md)
- [Agent runtime](agent-runtime.md)
- [Memory](memory.md)
- [Data model](data-model.md)
- [Testing](testing.md)
