# Kensho developer documentation

Internal documentation for engineers working on Kensho, a multi-agent voice assistant for mental wellbeing. The stack is LiveKit Agents (Python) for the agent worker, a React/Vite web app on Vercel, and Supabase for auth, storage and the formulation edge function.

These documents describe the code as it is in the working tree. `voice support/README.md` is a quick start that links here. `frontend/README.md` is partly out of date; where it disagrees with these documents, these documents are correct. Each document ends with its open questions and gotchas.

## Start here

1. [Architecture](architecture.md): components, call flow, agent topology, where state lives.
2. [Deployment](deployment.md): local setup for worker and web app, LiveKit Cloud, Vercel and Supabase deploys.
3. [Configuration](configuration.md): every environment variable, by service.

## Agent worker (`voice support/`)

| Doc | Covers |
|---|---|
| [LLM gateway](llm-gateway.md) | Optional LiteLLM proxy: `LLM_PROVIDER=litellm`, proxy config, fallbacks, running and deploying it |
| [Agent runtime](agent-runtime.md) | Worker entrypoint, session lifecycle, `AgentSession` setup, `lk.chat` text channel, handoff summarisation, observability, LLM provider matrix |
| [Agents](agents.md) | Therapist, Psychologist, Mindfulness and Crisis agents; PHQ-9, GAD-7 and safety-plan tasks; handoff graph; shared prompt blocks; adding a specialist |
| [Safety](safety.md) | Per-turn crisis check, crisis protocol, safety plan, SIP warm transfer, prompt-injection and confidentiality defences, failure modes |
| [Language](language.md) | Supported languages, automatic detection, STT/TTS per language, Bangla and code-mixed speech, adding a language |
| [Emotion](emotion.md) | Sound-event emotion model (ONNX), analyzer, policy, how signals change prompts and TTS |
| [Voice output](voice-output.md) | Cartesia TTS, per-agent voices, emotion tags, changing a voice |
| [Tools](tools.md) | Reference for every `@function_tool`: arguments, external APIs, keys, failure behaviour |
| [Memory](memory.md) | Hydration, session persistence, notes, case formulation, embeddings and recall, privacy |

## Data, API and web app

| Doc | Covers |
|---|---|
| [Data model](data-model.md) | Supabase tables, RPCs, RLS and grants, service-role vs anon access, edge function contract |
| [API](api.md) | Token minting and agent dispatch, runtime config endpoint, JWT verification, legacy FastAPI service |
| [Frontend](frontend.md) | SPA routing, auth gate, session page and LiveKit client, profile page, build/prerender, SEO, security headers |
| [Live /docs module](live-docs-module.md) | Public pitch deck + technical docs at `/docs`, admin panel, visibility scheduling, team section, aggregate live stats |

## Quality

| Doc | Covers |
|---|---|
| [Evals](evals.md) | Crisis routing, multilingual and held-out sets, screener mapping, latency report, VERA-MH endpoint |
| [Testing](testing.md) | Test layout, offline vs live tests, running subsets, conventions, known isolation issue |

## Repository layout

```
voice support/        LiveKit agent worker (Python)
  src/agent.py        worker entrypoint
  src/agents/         agents, tasks, safety, language, emotion, tools, memory
  src/config/         models, settings, per-session userdata
  src/storage/        Supabase client and types
  src/workflows/      handoff summarisation
  evals/              offline evaluation harnesses and data
  tests/              pytest suite
frontend/             React SPA + Vercel functions
supabase/             edge function and migrations
docs/                 this documentation
```

## Maintaining these docs

- Update the relevant document in the same change that alters behaviour, configuration or a public contract (endpoint, table, env var, handoff).
- Reference code by repo-relative path and symbol name rather than line number.
- Record anything unresolved as an `Open question:` line instead of guessing.
- When you remove or rename an env var, update [Configuration](configuration.md) and the matching `.env.example`.
