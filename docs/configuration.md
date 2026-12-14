# Configuration

This document lists every environment variable that Kensho code reads, grouped by service, with whether it is required, its default as found in code, and what it does. It also lists the hard-coded model constants in `voice support/src/config/models.py`. The list was built by grepping for `os.getenv`, `os.environ` and `environ.get` in `voice support/`, `process.env` and `import.meta.env` in `frontend/`, and `Deno.env` in `supabase/`, and then reading each call site. Variables that are read only inside third-party SDKs or plugins are listed separately, since they do not appear in a grep. How the values are used at runtime is covered in [Agent runtime](agent-runtime.md).

## Overview

| Service | Code | How env is loaded | Template |
|---|---|---|---|
| Voice agent worker | `voice support/src/agent.py` and the modules it imports | `config.load_environment()` (`python-dotenv` `load_dotenv()`) at import | `voice support/.env.example` |
| Token and static API (FastAPI) | `voice support/src/api.py` | `load_environment()` at import | `voice support/.env.example` |
| Web server (Express, local) / Vercel functions | `frontend/server.js`, `frontend/src/routes/livekit-token.js`, `frontend/api/*.js` | process environment | `frontend/.env.example` |
| Web app (Vite build) | `frontend/src/lib/config.ts` | `import.meta.env.VITE_*` at build time | none |
| Supabase Edge Function | `supabase/functions/rebuild-formulation/index.ts` | `Deno.env` | none |
| Evals (offline tooling) | `voice support/evals/` | process environment | none |

Required means the feature named in the Purpose column fails or is disabled without the variable. Most backend integrations are optional and degrade by turning a feature off.

## Voice agent worker

### LiveKit and core

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `LIVEKIT_URL` | yes | none | LiveKit server URL. The worker reads it through the LiveKit Agents SDK, not a direct `os.getenv`. Also read directly by `api.py`. |
| `LIVEKIT_API_KEY` | yes | none | LiveKit credentials. Read by the SDK for the worker and for LiveKit Inference (`LLM_PROVIDER=inference`, `SAFETY_CHECK_MODEL`). `agents/formulation.py` (`is_enabled`) checks it when `FORMULATION_PROVIDER=inference`. |
| `LIVEKIT_API_SECRET` | yes | none | As above. |

### Conversation LLM (`config/models.py`)

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `LLM_PROVIDER` | no | `inference` | `inference`, `openrouter`, `litellm`, `openai_compatible` or `openai_realtime`. Any other value raises `ValueError` in `build_llm()`. `.env.example` sets `openrouter`. |
| `LLM_MODEL` | required for `openai_compatible`; otherwise optional | `google/gemini-3.1-flash-lite` (inference), `anthropic/claude-sonnet-4.5` (openrouter), `gpt-realtime` (realtime), `kensho-chat` (litellm) | Model slug, interpreted per provider. For `litellm` it is a `model_name` from `voice support/litellm/config.yaml`. |
| `LLM_TEMPERATURE` | no | `0.3` | Sampling temperature, clamped to 0.0-1.0. An unparsable value falls back to 0.3. The realtime branch raises it to at least 0.6. |
| `OPENROUTER_API_KEY` | yes for `openrouter` | none | Read by the LiveKit OpenAI plugin's `with_openrouter`. |
| `OPENROUTER_SITE_URL` | no | unset | Passed as `site_url` to OpenRouter. |
| `OPENROUTER_APP_NAME` | no | unset | Passed as `app_name` to OpenRouter. |
| `OPENROUTER_PROVIDER_ORDER` | no | unset | Comma-separated OpenRouter provider preference order, for example `google-ai-studio`. `require_parameters` and `allow_fallbacks` are always on. |
| `LITELLM_API_KEY` | yes for `litellm` | none (`KeyError` if missing) | Key the worker sends to the LiteLLM proxy: its master key or a virtual key. |
| `LITELLM_BASE_URL` | no | `http://localhost:4000` | LiteLLM proxy URL. Trailing slash is stripped. |
| `OPENAI_BASE_URL` | yes for `openai_compatible` | none (`KeyError` if missing) | Endpoint for an OpenAI-compatible server. |
| `OPENAI_API_KEY` | yes for `openai_compatible` and `openai_realtime` | none | API key. Read directly for `openai_compatible` and by the plugin for realtime. Also the fallback key for formulation and embeddings. |
| `REALTIME_VOICE` | no | `coral` | OpenAI realtime voice. |

LiteLLM proxy process (`./run.sh litellm`, reads `voice support/.env`): `LITELLM_MASTER_KEY` (proxy auth key), the provider keys referenced in `litellm/config.yaml` (currently `OPENROUTER_API_KEY`), and optional `LITELLM_PORT` (default `4000`) and `LITELLM_IMAGE` (default `ghcr.io/berriai/litellm:v1.83.7-stable`) for `run.sh`. See [LLM gateway](llm-gateway.md).

### Speech (STT/TTS) and language detection

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `DEEPGRAM_API_KEY` | yes (non-realtime) | none | Deepgram STT. Read by the plugin, and directly by `agents/language.py` (`detect_language`) for language probes. |
| `CARTESIA_API_KEY` | yes (non-realtime) | none | Cartesia TTS. Read by the plugin. The specialist agents construct a `cartesia.TTS` in `__init__` in every mode. |
| `LANGUAGE_AUTO_DETECT` | no | `1` | `1`/`true`/`yes` enables the background spoken-language detector. See [Language](language.md). |
| `LANGUAGE_CANDIDATES` | no | `bn,en,hi,ur,ar,ta` (`DEFAULT_CANDIDATES`) | Comma-separated candidate languages for the detection race. Codes not in `STT_SUPPORTED_LANGUAGES` are dropped; if none remain, the default is used. |
| `LANGUAGE_CONFIDENCE_FLOOR` | no | `0.5` | Minimum probe confidence to accept a language. |
| `LANGUAGE_MARGIN` | no | `0.05` | Required margin between the best and second-best probe. |
| `LANGUAGE_MAX_REPROBES` | no | `3` | Maximum re-probes after the language has settled (for example on a script mismatch). |

### Safety check

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `SAFETY_CHECK` | no | on | The per-turn crisis classifier is disabled only by `0`, `false` or `no`. See [Safety](safety.md). |
| `SAFETY_CHECK_TIMEOUT` | no | `3` (seconds, minimum `0.5`) | Timeout for one check. Fail-open on timeout. |
| `SAFETY_CHECK_MODEL` | no | unset: uses the session LLM | LiveKit Inference model for the classifier, run at temperature 0. If unset and the session LLM is a realtime model, the check is skipped. |

### Crisis human transfer

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `CRISIS_HUMAN_NUMBER` | no | unset | Phone number for `CrisisAgent.transfer_to_human_responder` (SIP warm transfer). If unset, the agent reads the 988 fallback instead. |
| `LIVEKIT_SIP_OUTBOUND_TRUNK` | no | unset | SIP outbound trunk id passed as `sip_trunk_id`. |

### Voice output and emotion

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `VOICE_EMOTION_TAGS` | no | `1` | Applies LLM-chosen `[emotion]` tags to TTS. Tags are stripped from audio and transcript either way. See [Voice output](voice-output.md). |
| `EMOTION_AWARE` | no | `0` | Master switch for the audio emotion layer. See [Emotion](emotion.md). |
| `EMOTION_MODEL_PATH` | no | `""`, then falls back to `voice support/models/ser/sed_backbone.onnx` if present | ONNX model path. `.env.example` sets `/app/models/ser/sed_backbone.onnx`. |
| `EMOTION_MEL_FB` | no | `""`, then `sed_melfb.npy` next to the model | Mel filterbank path. |
| `EMOTION_CONFIDENCE_FLOOR` | no | `0.2` | Act on an emotion reading only above this confidence. |
| `EMOTION_ALLOW_POSITIVE` | no | `0` | Allow warming the voice on positive detections (for example laughter). |

### Tools

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `BRAVE_API_KEY` | no | unset | `web_search`, and the fallback for `find_nearby_places` without a Google key. |
| `GOOGLE_MAPS_API_KEY` | no | unset | `find_nearby_places` (Places API New), `get_travel_estimate` (Routes + Geocoding), `where_am_i` (Geocoding), and timezone lookup in `current_time` (Time Zone API). |
| `APPOINTMENT_WEBHOOK_URL` | no | unset | Target for `request_appointment` (`agents/tools.py`, `_request_appointment`). |

See [Tools](tools.md) for behaviour when a key is missing.

### Storage, formulation and embeddings

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `SUPABASE_URL` | no (required for persistence) | none | Storage is enabled only when this and `SUPABASE_SERVICE_ROLE_KEY` are both set (`storage/supabase.py`, `is_enabled`). Without them, hydration and persistence are no-ops. |
| `SUPABASE_SERVICE_ROLE_KEY` | no (required for persistence) | none | Service-role key for the worker's Supabase client. |
| `FORMULATION_PROVIDER` | no | unset (OpenAI-compatible client) | `inference` routes formulation calls through LiveKit Inference instead. |
| `FORMULATION_API_KEY` | no | falls back to `OPENAI_API_KEY` | Key for the case-formulation LLM. Formulation is disabled without a key (or without LiveKit credentials when `FORMULATION_PROVIDER=inference`). |
| `FORMULATION_BASE_URL` | no | unset (OpenAI SDK default) | Base URL for formulation calls. `.env.example` sets `https://openrouter.ai/api/v1`. |
| `FORMULATION_MODEL` | no | `google/gemma-4-31b-it` (`agents/formulation.py`, `DEFAULT_MODEL`) | Formulation model. `.env.example` sets `anthropic/claude-haiku-4.5`. |
| `EMBEDDING_API_KEY` | no | falls back to `OPENAI_API_KEY` | Key for message embeddings (`src/embedding.py`). Without either key, embeddings are disabled. |
| `EMBEDDING_BASE_URL` | no | unset (OpenAI SDK default) | Base URL for embeddings. `.env.example` sets OpenRouter. |
| `EMBEDDING_MODEL` | no | `text-embedding-3-small` | Embedding model. `.env.example` sets `openai/text-embedding-3-small`. |

See [Memory](memory.md).

### Observability

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `LATENCY_METRICS` | no | `1` | Per-turn and per-session latency logs (`src/observability.py`). Read at module import. |

## Token and static API (`voice support/src/api.py`)

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | yes | none | Mint LiveKit tokens. The endpoint returns 500 `livekit not configured` if any is missing. `LIVEKIT_URL` is also served to the browser. |
| `SUPABASE_JWT_SECRET` | yes | none | Verifies Supabase access tokens. 500 `auth not configured` if missing. |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY` | yes for the served frontend | `""` | Exposed to the browser in the generated runtime config. |
| `API_BASE_URL` | no | `""` | Exposed to the browser; set it when the frontend is on a different origin. |
| `AGENT_NAME` | no | `voice-support` | Agent name dispatched into the room. Must match `rtc_session(agent_name=...)` in `agent.py`. |
| `API_CORS_ORIGINS` | no | unset: no cross-origin requests | Comma-separated allowed origins. `*` is for local development only. |
| `FRONTEND_DIR` | no | `../frontend` relative to `voice support/`, if it exists | Static files to serve. |
| `API_PORT` | no | `8000` | Port used by `voice support/run.sh` for uvicorn. Read by the shell script, not by Python. |

The full endpoint contract is in [API](api.md).

## Web server and Vercel functions (`frontend/`)

| Variable | Required | Default | Purpose | Read in |
|---|---|---|---|---|
| `SUPABASE_URL` | yes | `""` | Served by `/api/config`; also used to build the JWKS URL for asymmetric JWT verification. | `server.js`, `api/config.js`, `src/routes/livekit-token.js` |
| `SUPABASE_ANON_KEY` | yes | `""` | Served by `/api/config`. | `server.js`, `api/config.js` |
| `SUPABASE_JWT_SECRET` | only for HS256 tokens | none | Legacy symmetric JWT verification in the token route. | `src/routes/livekit-token.js` |
| `LIVEKIT_URL` | yes | `""` | Served by `/api/config`; used when minting tokens. | `server.js`, `api/config.js`, `src/routes/livekit-token.js` |
| `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | yes | none | Mint LiveKit tokens. | `src/routes/livekit-token.js` |
| `AGENT_NAME` | no | `voice-support` | Agent dispatched into the room and served to the browser. | `server.js`, `api/config.js`, `src/routes/livekit-token.js` |
| `API_BASE_URL` | no | `""` | Served to the browser. | `server.js`, `api/config.js` |
| `PORT` | no | `3000` | Express listen port. | `server.js` |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `VITE_LIVEKIT_URL`, `VITE_API_BASE_URL` | no | `""` | Fallbacks in `api/config.js` when the unprefixed variable is unset. | `api/config.js` |

`server.js` warns at startup and on `/api/config` if `SUPABASE_URL`, `SUPABASE_ANON_KEY` or `LIVEKIT_URL` is missing.

## Web app build (`frontend/src/lib/config.ts`)

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `VITE_SUPABASE_URL` | no | `""` | Baked into the bundle at build time. |
| `VITE_SUPABASE_ANON_KEY` | no | `""` | Baked into the bundle. |
| `VITE_LIVEKIT_URL` | no | `""` | Baked into the bundle. |
| `VITE_API_BASE_URL` | no | `""` | Baked into the bundle. |
| `VITE_AGENT_NAME` | no | `voice-support` | Baked into the bundle. |

`loadConfig()` uses the build-time values when both `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` are set. Otherwise it fetches `GET /api/config` and merges the result over the build-time values. See [Frontend](frontend.md).

## Supabase Edge Function (`supabase/functions/rebuild-formulation/index.ts`)

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `SUPABASE_URL` | yes | none | Admin client. |
| `SUPABASE_SERVICE_ROLE_KEY` | yes | none | Admin client. |
| `FORMULATION_API_KEY` | yes | none | The function returns 503 `rebuild not configured` without it. |
| `FORMULATION_BASE_URL` | no | `https://api.openai.com/v1` | Chat-completions base URL. |
| `FORMULATION_MODEL` | no | `gpt-4o` | Formulation model. |

The defaults here differ from the Python worker's defaults (`google/gemma-4-31b-it`, OpenAI SDK default base URL). Set `FORMULATION_*` explicitly in both places if a rebuilt formulation should come from the same model as a session-end one. See [Memory](memory.md).

## Evals and tests (offline tooling)

| Variable | Required | Default | Purpose | Read in |
|---|---|---|---|---|
| `KENSHO_SRC` | no | `voice support/src` | Point evals at another copy of the agent code for before/after comparisons. | `evals/common.py` |
| `UPSTREAM_BASE_URL`, `UPSTREAM_API_KEY`, `UPSTREAM_MODEL` | yes for the proxy | none | Upstream for the model-alias proxy. | `evals/openai_alias_proxy.py` |
| `VERA_ENDPOINT_KEY` | yes for the endpoint | none | Shared secret for the VERA-MH endpoint. | `evals/vera_endpoint.py` |
| `OPENROUTER_API_KEY`, `LLM_MODEL`, `LLM_PROVIDER`, `OPENROUTER_PROVIDER_ORDER` | for red-team tests only | none | The live confidentiality red-team tests run only when `LLM_PROVIDER=openrouter` and a key and model are set. | `tests/test_prompt_confidentiality.py` |

See [Evals](evals.md) and [Testing](testing.md).

## Container

`voice support/Dockerfile` sets `PYTHONUNBUFFERED=1`, `PIP_DISABLE_PIP_VERSION_CHECK=1`, `HF_HOME=/app/.cache/huggingface` and `PATH` to include `/app/.venv/bin`. No application code reads these directly. See [Deployment](deployment.md).

## Hard-coded model constants

All constants are in `voice support/src/config/models.py`. They are not configurable by environment. Edit the file to change them.

| Constant | Value | Used for |
|---|---|---|
| `STT_PROVIDER_MODEL` | `nova-3` | Deepgram STT model (`agent.py`). |
| `STT_MULTI_LANGUAGES` | `{en, es, fr, de, hi, it, ja, nl, pt, ru}` | Languages nova-3 handles in `language="multi"` mode. |
| `STT_SUPPORTED_LANGUAGES` | 59 codes: `af ar as be bg bn bs ca cs da de el en es et fa fi fr gu he hi hr hu hy id it ja ka kk kn ko lt lv mk mn mr ms ne nl no pa pl ps pt ro ru sk sl sr sv ta te th tl tr uk ur vi zh` | Codes nova-3 accepts explicitly. |
| `TTS_PROVIDER_MODEL` | `sonic-3.6` | Cartesia TTS model, a floating alias for the latest stable 3.6 snapshot. |
| `TTS_VOICE_THERAPIST` | `2ba861ea-7cdc-43d1-8608-4045b5a41de5` | Rubel (Bangla, male). Session-level TTS. |
| `TTS_VOICE_CRISIS` | `2ba861ea-7cdc-43d1-8608-4045b5a41de5` | Rubel, the same voice as the Therapist. |
| `TTS_VOICE_MINDFULNESS` | `48b9e1de-e2fa-4914-8b32-31c437813548` | Ananya (Bangla, female). |
| `TTS_VOICE_PSYCHOLOGIST` | `ddf9ec71-3337-4a8a-a318-9a42f72433e2` | Rupam (Bangla, male). |
| `STT_MODEL` | `deepgram/nova-3:multi` | Backwards-compat alias (tests and older code paths). |
| `TTS_MODEL_NAME` | `cartesia/sonic-3.6` | Backwards-compat alias. |
| `TTS_MODEL` | `cartesia/sonic-3.6:2ba861ea-7cdc-43d1-8608-4045b5a41de5` | Backwards-compat alias. |
| `JUDGE_MODEL` | `google/gemini-3.1-flash-lite` | LLM judge in behavioural tests. |
| `DEFAULT_LLM_INFERENCE` | `google/gemini-3.1-flash-lite` | `LLM_MODEL` default for `inference`. |
| `DEFAULT_LLM_OPENROUTER` | `anthropic/claude-sonnet-4.5` | `LLM_MODEL` default for `openrouter`. |
| `DEFAULT_LLM_REALTIME` | `gpt-realtime` | `LLM_MODEL` default for `openai_realtime`. |
| `DEFAULT_LLM_TEMPERATURE` | `0.3` | `LLM_TEMPERATURE` default. |

The voice IDs are per-agent defaults. A user's `profiles.voice_preferences` (hydrated into `userdata.voice_overrides`, keys `therapist`, `crisis`, `mindfulness`, `psychologist`) overrides them at runtime. The same IDs are offered in `frontend/src/lib/profile.ts` (`AGENT_VOICES`). The comment in `models.py` records the previous English defaults (Jacqueline, Daniel, Skylar, Gemma).

Other hard-coded per-agent TTS settings, in each `cartesia.TTS(...)` call:

| Agent | `emotion` baseline | `speed` | `language` at construction |
|---|---|---|---|
| Therapist (session TTS, `agent.py`) | `content` | `1.0` | `en` |
| Psychologist | `content` | `1.0` | `en` |
| Mindfulness | `calm` | `1.0` | `en` |
| Crisis | `calm` | `1.0` | `en` |

All use `word_timestamps=False`. The construction language is replaced in `on_enter` by `apply_session_language`.

## Gotchas

- `load_environment()` calls `load_dotenv()` with no path. `python-dotenv`'s `find_dotenv()` then walks up from the directory of the calling file (`voice support/src/config/settings.py`), not from the working directory, so `voice support/.env` is found whether the worker is started from `src/` (`run.sh`) or elsewhere. It falls back to the working directory under a REPL, a debugger or a frozen build. Existing environment variables are not overridden (the `load_dotenv` default).
- Several variables used in code are not in `voice support/.env.example`: `OPENROUTER_SITE_URL`, `OPENROUTER_APP_NAME`, `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `REALTIME_VOICE`, `LATENCY_METRICS`, `VOICE_EMOTION_TAGS`, `SAFETY_CHECK`, `SAFETY_CHECK_TIMEOUT`, `SAFETY_CHECK_MODEL`, `LANGUAGE_*`, `FORMULATION_PROVIDER`, `AGENT_NAME`, `API_BASE_URL`, `FRONTEND_DIR`. `frontend/.env.example` does not list the `VITE_*` variables.
- `.env.example` says the emotion confidence floor defaults to "0.2 for SED, 0.5 for SER". The code default in `agents/emotion/integration.py` (`build_analyzer`) is `0.2` regardless.
- `openai_compatible` reads `OPENAI_BASE_URL`, `OPENAI_API_KEY` and `LLM_MODEL` with `os.environ[...]`, so a missing value raises `KeyError` when the session is built, not at startup.

## Related docs

- [Agent runtime](agent-runtime.md): how `build_llm` and the constants are used, and how to swap providers.
- [Deployment](deployment.md): where each service's variables are set in production.
- [Safety](safety.md), [Language](language.md), [Emotion](emotion.md), [Tools](tools.md), [Memory](memory.md), [API](api.md), [Frontend](frontend.md).
