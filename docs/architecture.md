# Architecture

This document describes how the parts of Kensho fit together: which processes exist, where they run, how a call flows from the browser to the agent and back, and where state is kept. Each section links to the document that covers the subsystem in depth.

## System overview

Kensho is a voice assistant for mental wellbeing. A caller talks to it in the browser. One LiveKit Agents worker runs a single `AgentSession` per call, and the call is handed between specialist agents as needed. State that must outlive a call is stored in Supabase.

```mermaid
flowchart LR
    subgraph Browser
        SPA["React SPA<br/>frontend/src"]
    end
    subgraph Vercel
        TOK["/api/livekit-token<br/>frontend/api/livekit-token.js"]
        CFG["/api/config"]
    end
    subgraph LiveKit Cloud
        ROOM[(Room)]
        WRK["Agent worker 'voice-support'<br/>voice support/src/agent.py"]
    end
    subgraph Supabase
        AUTH[Auth]
        DB[(Postgres + RLS)]
        EF["Edge function<br/>rebuild-formulation"]
    end
    subgraph Providers
        STT[Deepgram STT]
        LLM[LLM: Inference / OpenRouter / LiteLLM proxy / OpenAI / ...]
        TTS[Cartesia TTS]
        EXT[Google Maps, Brave Search,<br/>appointment webhook, SIP]
    end

    SPA -- sign in --> AUTH
    SPA -- Bearer JWT --> TOK
    TOK -- verify JWT --> AUTH
    TOK -- token + agent dispatch --> SPA
    SPA <-- WebRTC audio, transcripts, attributes, lk.chat --> ROOM
    ROOM <--> WRK
    WRK --> STT & LLM & TTS & EXT
    WRK -- service role --> DB
    SPA -- anon key, RLS-scoped reads --> DB
    SPA -- invoke --> EF
    EF --> DB
```

| Component | Code | Runs on | Doc |
|---|---|---|---|
| Agent worker | `voice support/src/agent.py`, `voice support/src/agents/` | LiveKit Cloud Agents (Docker image from `voice support/Dockerfile`) | [Agent runtime](agent-runtime.md), [Agents](agents.md) |
| Web app | `frontend/src/` | Vercel (static build + serverless functions) | [Frontend](frontend.md) |
| Token / config API | `frontend/api/`, `frontend/src/routes/livekit-token.js`. A legacy FastAPI version is in `voice support/src/api.py` | Vercel serverless; `frontend/server.js` for local Express | [API](api.md) |
| Database and auth | `voice support/src/storage/`, `supabase/migrations/` | Supabase | [Data model](data-model.md) |
| Formulation rebuild | `supabase/functions/rebuild-formulation/` | Supabase Edge Functions (Deno) | [Memory](memory.md) |
| Evaluations | `voice support/evals/` | Developer machine | [Evals](evals.md) |

## Call flow

1. **Sign in.** The SPA authenticates with Supabase Auth and holds a user JWT.
2. **Token.** The SPA POSTs to `/api/livekit-token` with `Authorization: Bearer <jwt>`. The function verifies the JWT, mints a LiveKit access token for a new room and dispatches the agent named `voice-support`. The worker hard-codes this name in `@server.rtc_session(agent_name="voice-support")`, so the web tier's `AGENT_NAME` must match it.
3. **Join.** The browser connects and publishes the microphone. After connecting, it sets participant attributes: `user_lang`, `user_tz`, and optionally `user_lat` / `user_lng`.
4. **Worker boot** (`voice_support` in `agent.py`):
   - Connects, waits for the participant and identifies the caller.
   - Hydrates `SessionUserData` from Supabase: profile, active case formulation, recent sessions, voice overrides.
   - Reads attributes. A late `participant_attributes_changed` event retunes STT/TTS.
   - Inserts a `sessions` row.
   - Builds the `AgentSession`: Silero VAD, multilingual turn detector, Deepgram STT opened in the known or `multi` language, Cartesia TTS, LLM from `build_llm()`.
   - Starts `TherapistAgent` with a chat context seeded with the returning-caller summary.
   - Pins `record=False`.
5. **Background layers.** These start after `session.start`, off the reply path, and fail open:
   - spoken-language detection (`agents/language.py`)
   - emotion detection (`agents/emotion/`)
   - latency metrics (`observability.py`)
6. **Each user turn:**
   - Mixin hooks apply any pending language change and an emotion hint.
   - The crisis safety check runs in parallel with the reply (`agents/safety_check.py`). Typed `lk.chat` turns get the same check through `check_typed_turn`.
   - Detected risk interrupts the reply and hands off to `CrisisAgent`.
7. **Handoffs.** Agents switch by returning a new agent from a `@function_tool`. Chat history is not copied over; the new agent receives a summary from `workflows/handoff.py`. `SessionUserData` is shared across all agents.
8. **Session end.** `_on_session_end` builds the session report and calls `persist_session_end`. That writes messages, the session note and duration, and may update the case formulation. All of it is best-effort and bounded by the session-end timeout.

## Agent topology

```mermaid
flowchart TD
    T[TherapistAgent<br/>entry]
    P[PsychologistAgent]
    M[MindfulnessCoach]
    C[CrisisAgent]
    T <--> P
    T <--> M
    P <--> M
    T & P & M -->|tool or safety check| C
    C --> T & P & M
    P -.-> PHQ[[PHQ9Task]] -.->|severe| C
    P -.-> GAD[[GAD7Task]]
    C -.-> SP[[SafetyPlanTask]]
    C -.->|optional, CRISIS_HUMAN_NUMBER| WT((Warm transfer via SIP))
```

Every agent can hand off to every other agent. Dotted edges are tasks awaited inside a tool. Control returns to the calling agent afterwards, except when a severe PHQ-9 result routes to Crisis. Besides the LLM's own tool calls, `CrisisGuardMixin` can move the caller to Crisis without a tool call. The exact handoff tools and labels are listed in [Agents](agents.md#handoff-graph). The crisis path, the single-handoff claim and the fail-safe behaviour are covered in [Safety](safety.md).

## Model pipeline

| Stage | Default | Where set |
|---|---|---|
| VAD | Silero, loaded once per process in `prewarm` | `agent.py` |
| Turn detection | LiveKit `MultilingualModel` | `agent.py` |
| Noise cancellation | ai-coustics `SPARROW_S` | `agent.py` |
| STT | Deepgram `nova-3`; language resolved by `resolve_stt_language` | `config/models.py`, `agents/language.py` |
| LLM | env-driven (`LLM_PROVIDER`, `LLM_MODEL`) via `build_llm()`; optionally through a LiteLLM proxy ([LLM gateway](llm-gateway.md)) | `config/models.py`, `litellm/config.yaml` |
| TTS | Cartesia Sonic-3 family, one voice per agent | `config/models.py` |
| Safety classifier | separate model (`SAFETY_CHECK_MODEL`) | `agents/safety_check.py` |
| Formulation / notes | `FORMULATION_*` settings (worker) or the edge function's own model | `agents/formulation.py`, `supabase/functions/` |
| Embeddings | `EMBEDDING_*` settings | `embedding.py` |

The defaults change often. Treat [Configuration](configuration.md) and `config/models.py` as the reference.

## State

| State | Lifetime | Location |
|---|---|---|
| `SessionUserData` | one call, shared by all agents | worker memory (`config/userdata.py`) |
| Chat context | per active agent; summarised at handoff | worker memory |
| Profile, sessions, messages, formulations, safety plans, screener results | persistent | Supabase Postgres (see [Data model](data-model.md)) |
| Caller language, timezone, location | per call, from participant attributes | LiveKit participant attributes, copied into `SessionUserData` |
| Audio and recordings | never stored by Kensho (`record=False`) | n/a |

The worker uses the Supabase service-role key. The browser uses the anon key, and Row Level Security scopes its reads to the signed-in user. Storage is optional: without Supabase credentials the worker runs anonymous sessions and skips persistence.

## Design principles visible in the code

- **Fail open.** Language detection, emotion, location and persistence never block or crash a call. The per-turn safety check is fail-open too: if its classifier times out or errors, the turn counts as not flagged, and crisis routing falls back to the agents' own `transfer_to_crisis_agent` tools and the severe PHQ-9 rule. This trades some detection for lower latency; see [Safety](safety.md#failure-modes-and-fail-safe-behaviour).
- **Off the critical path.** Detection layers and safety checks run concurrently with reply generation to protect turn latency. Latency is measured as the time from when the caller stops speaking to when the agent starts speaking; see [Evals](evals.md).
- **Untrusted input is bounded.** `lk.chat` packets are checked for sender identity, size and shape. Browser attributes are validated (timezone against tzdata, language against the supported list). Stored text injected into prompts goes through `sanitize.py`.
- **Prompt hygiene.** Every agent prompt ends with the shared maker and confidentiality blocks, and `tests/test_prompt_confidentiality.py` enforces this.

## Known gaps

These are collected from the per-subsystem docs. Each is described in detail where it is linked.

- `voice support/README.md` and `frontend/README.md` are partly out of date. Examples: an IntakeAgent that no longer exists, MCP servers, the Inworld TTS, and FastAPI-based local dev for the SPA. Prefer this `docs/` folder.
- The base Supabase schema and RPCs (`match_messages`, `set_formulation_if_current`, `delete_session_cascade`) are not versioned in the repo. See [Data model](data-model.md).
- The crisis handoff claim is not released if `prepare_handoff` raises. See [Safety](safety.md).
- The local FastAPI server (`voice support/src/api.py`) serves `../frontend` statically while bound to `0.0.0.0`. It can expose dotfiles such as `frontend/.env`. See [API](api.md).
- The worker (`FORMULATION_MODEL` in `.env.example`) and the edge function use different formulation models by default. See [Memory](memory.md).

## Related docs

[README](README.md) · [Agent runtime](agent-runtime.md) · [Agents](agents.md) · [Safety](safety.md) · [Memory](memory.md) · [Deployment](deployment.md)
