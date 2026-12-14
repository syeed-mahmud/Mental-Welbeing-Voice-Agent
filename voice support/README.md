# Kensho voice agent

LiveKit Agents 1.x worker for Kensho, a multi-agent voice assistant for mental wellbeing. Callers talk to it from the web app in `../frontend`. Cross-session memory is stored in Supabase.

> **This is not a substitute for licensed clinical care.** When it detects risk, Kensho hands the caller to a dedicated crisis agent, which surfaces crisis lines and encourages professional help.

Full developer documentation is in [`../docs/`](../docs/README.md). This README is a quick start.

## How a call works

```
TherapistAgent (entry) ─┬─► CrisisAgent ───────► SafetyPlanTask
                        │        └─► warm transfer to a human via SIP (optional, CRISIS_HUMAN_NUMBER)
                        ├─► MindfulnessCoach
                        └─► PsychologistAgent ─┬─► PHQ9Task  (severe result → CrisisAgent)
                                               └─► GAD7Task
```

- **TherapistAgent is the first agent.** `src/agent.py` starts every call with it. There is no separate intake agent.
- **Any agent can hand off to any other.** The new agent gets a summary of the conversation, not the full history (`src/workflows/handoff.py`). See [Agents](../docs/agents.md).

Layers that run on every call, all off the reply path:

| Layer | What it does | Code | Doc |
|---|---|---|---|
| Crisis safety check | Classifies every caller turn, spoken or typed, in parallel with the reply. On risk, interrupts the reply and hands off to `CrisisAgent`. | `src/agents/safety_check.py` | [Safety](../docs/safety.md) |
| Language detection | Detects the spoken language from the caller's first seconds of speech and retunes STT/TTS. Covers Bangla and code-mixed speech, which provider auto-detect cannot handle. | `src/agents/language.py` | [Language](../docs/language.md) |
| Emotion layer | Optional (`EMOTION_AWARE`). An on-device ONNX sound-event model detects crying (and optionally laughter) and adjusts prompt hints and TTS emotion. | `src/agents/emotion/` | [Emotion](../docs/emotion.md) |
| Memory | Loads the profile, case formulation and recent sessions at start. Writes messages, notes and the formulation at the end. | `src/agents/hydration.py`, `src/agents/persistence.py`, `src/agents/formulation.py` | [Memory](../docs/memory.md) |
| Latency metrics | Logs per-turn timing, from when the caller stops speaking to when the agent starts. | `src/observability.py` | [Agent runtime](../docs/agent-runtime.md) |

## Structure

```
src/
  agent.py              worker entrypoint: AgentServer, @server.rtc_session(agent_name="voice-support")
  api.py                legacy FastAPI token service (the web app uses frontend/api instead)
  agents/
    therapist.py        TherapistAgent: entry agent, reflective listening, routing
    crisis.py           CrisisAgent: crisis protocol, safety plan, warm transfer
    mindfulness.py      MindfulnessCoach: grounding and breathing exercises
    psychologist.py     PsychologistAgent: opt-in PHQ-9 / GAD-7 screening
    tasks/              PHQ9Task, GAD7Task, SafetyPlanTask
    safety_check.py     per-turn crisis classifier and the single-handoff claim
    crisis_signals.py   crisis warning-sign prompt block
    language.py         language detection, STT/TTS language resolution
    emotion/            emotion provider, analyzer, policy, agent mixin
    voice_tags.py       [emotion] tags → Cartesia TTS emotion
    tools.py            shared @function_tools (10)
    conversation.py     shared conversation rules for every agent
    identity.py         maker and confidentiality prompt blocks
    hydration.py        session-start memory load
    persistence.py      session-end writes
    formulation.py      session notes and case formulation
  config/
    models.py           STT/TTS/judge constants and build_llm()
    settings.py         .env loader
    userdata.py         SessionUserData shared by all agents in a call
  storage/              Supabase client and row types
  workflows/handoff.py  handoff summaries
  embedding.py          embeddings for semantic recall
  sanitize.py           cleans stored or untrusted text before it is injected into prompts
litellm/config.yaml     optional LiteLLM proxy config (LLM_PROVIDER=litellm)
evals/                  offline evaluation harnesses and datasets
tests/                  pytest suite
models/ser/             ONNX emotion model + mel filterbank
```

## Tools

These are defined in `src/agents/tools.py`; which agents hold which tool is in [Tools](../docs/tools.md).

| Tool | Needs |
|---|---|
| `current_time` | none (`GOOGLE_MAPS_API_KEY` for a timezone from location) |
| `switch_language` | none. Takes a language **code** such as `bn` or `en`, not a name. |
| `set_voice_tone` | none |
| `web_search` | `BRAVE_API_KEY` |
| `where_am_i`, `get_travel_estimate` | `GOOGLE_MAPS_API_KEY` + browser location |
| `find_nearby_places` | `GOOGLE_MAPS_API_KEY` (falls back to Brave) |
| `request_appointment` | `APPOINTMENT_WEBHOOK_URL` |
| `update_profile` | Supabase |
| `recall_episodic_memory` | Supabase + embeddings |

Google Maps and Brave are called directly over HTTP. No MCP servers are used.

## Model pipeline

| Stage | Value | Set in |
|---|---|---|
| LLM | `LLM_PROVIDER` + `LLM_MODEL`. The code default is LiveKit Inference `google/gemini-3.1-flash-lite`; `.env.example` sets OpenRouter `anthropic/claude-sonnet-4.5`. Other options: `litellm`, `openai_compatible`, `openai_realtime`. | `.env`, `src/config/models.py` (`build_llm`) |
| STT | Deepgram `nova-3`, opened in the caller's language, or `multi` until it is detected | `src/config/models.py`, `src/agents/language.py` |
| TTS | Cartesia `sonic-3.6`. Default voices are Bangla: Rubel (Therapist, Crisis), Ananya (Mindfulness), Rupam (Psychologist). Users can override them from their profile. | `src/config/models.py` |
| Test judge | `google/gemini-3.1-flash-lite` (`JUDGE_MODEL`) | `src/config/models.py` |
| VAD | Silero, prewarmed once per process | `src/agent.py` |
| Turn detection | `MultilingualModel` | `src/agent.py` |
| Noise cancellation | ai-coustics `SPARROW_S` | `src/agent.py` |

See [Voice output](../docs/voice-output.md) to change voices and [LLM gateway](../docs/llm-gateway.md) for the LiteLLM option.

## Setup

Python 3.11 (same as the Docker image).

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env                          # fill in keys (see below)
.venv/bin/python src/agent.py download-files  # one-time: VAD, turn detector, noise cancellation weights
```

Minimum keys in `.env` for a working call:

| Variable | Purpose |
|---|---|
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | Worker connection (and LiveKit Inference) |
| `LLM_PROVIDER`, `LLM_MODEL` + the provider key (e.g. `OPENROUTER_API_KEY`) | Conversation LLM |
| `DEEPGRAM_API_KEY` | STT |
| `CARTESIA_API_KEY` | TTS |

Optional groups:
- **Memory:** `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`, plus `FORMULATION_*` and `EMBEDDING_*` (each falls back to `OPENAI_API_KEY`).
- **Tools:** `BRAVE_API_KEY`, `GOOGLE_MAPS_API_KEY`, `APPOINTMENT_WEBHOOK_URL`.
- **Warm transfer:** `CRISIS_HUMAN_NUMBER`, `LIVEKIT_SIP_OUTBOUND_TRUNK`.
- **Emotion layer:** `EMOTION_*`.

Without Supabase the worker runs anonymous sessions and skips persistence. Every variable, with its default, is in [Configuration](../docs/configuration.md).

## Running

```bash
./run.sh agent      # LiveKit worker (cd src && python agent.py dev)
./run.sh litellm    # optional LiteLLM proxy on 127.0.0.1:4000
./run.sh api        # legacy FastAPI token service, not needed by the web app
./run.sh            # agent + api together
```

For the web app, run `npm run dev` in `../frontend`. It mints tokens itself and dispatches the agent named `voice-support`. See [Frontend](../docs/frontend.md).

## Tests

```bash
.venv/bin/python -m pytest -q tests/test_language.py   # one file
```

- Most tests are offline unit tests.
- Behavioural tests run a real agent against LiveKit Inference with an LLM judge. They need `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` (and `CARTESIA_API_KEY` for Mindfulness and Psychologist) **exported in the shell**: the test files do not read `.env`.
- Without credentials these tests error rather than skip.

[Testing](../docs/testing.md) has the exact offline-only command and a known test-isolation issue with `test_api.py`. For accuracy and latency evaluations, see [Evals](../docs/evals.md).

## Production deployment

Three pieces deploy independently. Full steps are in [Deployment](../docs/deployment.md).

### 1. Agent worker → LiveKit Cloud Agents

Built from `Dockerfile` and `.dockerignore` in this folder.

```bash
lk cloud auth                                   # one-time CLI login
lk agent create                                 # first deploy: registers the agent, builds and deploys
lk agent deploy                                 # later deploys after code changes
lk agent update-secrets --secrets-file=.env.local
lk agent status
lk agent logs
```

LiveKit Cloud injects `LIVEKIT_URL`, `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` at runtime. **Do not** put them in the secrets file you push.

What the agent secrets file should contain (see `.env.example`; every variable with its default is in [Configuration](../docs/configuration.md)):

| Variable | Why |
|---|---|
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | Storage: profiles, sessions, messages, formulation. The service role bypasses RLS, so this key is server-side only. |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_TEMPERATURE` + the provider key (`OPENROUTER_API_KEY`, `OPENAI_API_KEY`, or `LITELLM_API_KEY` + `LITELLM_BASE_URL`) | Conversation LLM (`build_llm`). With `inference`, only the LiveKit credentials are needed. |
| `DEEPGRAM_API_KEY` | STT |
| `CARTESIA_API_KEY` | TTS |
| `FORMULATION_API_KEY`, `FORMULATION_BASE_URL`, `FORMULATION_MODEL` (or `FORMULATION_PROVIDER=inference`) | Session notes and case formulation. The key falls back to `OPENAI_API_KEY`. |
| `EMBEDDING_API_KEY`, `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL` | Embeddings for `recall_episodic_memory`. The key falls back to `OPENAI_API_KEY`. |
| `SAFETY_CHECK_MODEL`, `SAFETY_CHECK_TIMEOUT` (optional) | Model and timeout for the per-turn crisis classifier. **Required in realtime mode**, where the check is otherwise off. |
| `BRAVE_API_KEY` (optional) | `web_search`, and the fallback for `find_nearby_places` |
| `GOOGLE_MAPS_API_KEY` (optional) | `find_nearby_places` (Places API New), `get_travel_estimate` (Routes + Geocoding), `where_am_i` (Geocoding), timezone-aware `current_time` (Time Zone). **Enable only those four APIs on the key, and restrict it to them.** |
| `APPOINTMENT_WEBHOOK_URL` (optional) | `request_appointment` |
| `CRISIS_HUMAN_NUMBER`, `LIVEKIT_SIP_OUTBOUND_TRUNK` (optional) | Warm transfer to a human counsellor. Off when the number is unset. |
| `EMOTION_AWARE` and other `EMOTION_*` (optional) | Emotion layer |

`SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET` and `API_CORS_ORIGINS` are only used by the legacy FastAPI service, not by the worker.

### 2. Web app + token API → Vercel

The React app (`../frontend`) and its serverless functions (`/api/livekit-token`, `/api/config`) deploy together. Set Root Directory to `frontend`. The build is `npm run build` and the output goes to `dist/`.

Vercel variables:
- **Secret:** `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `SUPABASE_JWT_SECRET`.
- **Public:** `LIVEKIT_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`.
- **Agent name:** `AGENT_NAME`. Leave it unset or set it to `voice-support`, because the worker's agent name is hard-coded.

`frontend/api/config.js` is gitignored. If Vercel builds from git, also set `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`. See [Deployment → Vercel](../docs/deployment.md#vercel-deploy).

### 3. Edge function → Supabase

`supabase/functions/rebuild-formulation` rebuilds the case formulation after a session is deleted. It needs `FORMULATION_API_KEY`; `FORMULATION_BASE_URL` and `FORMULATION_MODEL` are optional, defaulting to OpenAI and `gpt-4o`. See [Deployment → Supabase](../docs/deployment.md#supabase).

### Verifying the deploy

```bash
# Runtime config (public values only). Only exists if api/config.js was deployed.
curl https://<domain>/api/config

# Token endpoint: must reject unauthenticated requests with 401
curl -X POST https://<domain>/api/livekit-token

# Agent status
lk agent status
```

Then sign up and start a session in the browser, and check:
- `auth.users` and `public.profiles` get a row (Supabase).
- `lk agent logs` shows the worker joining a `voice-support-…` room, and the log line `caller declared language via attributes` (or `caller language arrived via attributes`).
- The agent greets you, and a typed message gets a reply.
- At session end, `public.sessions` gets a row with `duration_seconds` and `agents_traversed`, and the session appears on `/profile`.

The full checklist, covering security headers, prerendering and the edge function, is in [Deployment](../docs/deployment.md#post-deploy-verification-checklist).

## Adding a specialist agent

Follow the 11-step checklist in [Agents → How to add a new specialist agent](../docs/agents.md#how-to-add-a-new-specialist-agent). It covers:
- mixins, prompt block order and the `on_enter` sequence
- handoff tools and the crisis-handoff claim
- the role lookup tables
- the confidentiality test that every agent must pass
