# LLM gateway (LiteLLM)

Kensho can send its LLM traffic through a [LiteLLM](https://docs.litellm.ai/) proxy instead of calling a provider directly. The proxy exposes an OpenAI-compatible API and owns the provider keys, model routing, retries and fallbacks. The worker only knows the proxy URL, a proxy key and a model alias. This is optional: the default providers (`inference`, `openrouter`) do not need it.

## Overview

```
Agent worker ──(OpenAI API, LITELLM_API_KEY)──► LiteLLM proxy ──► OpenRouter / OpenAI / Anthropic / Gemini / self-hosted
  LLM_PROVIDER=litellm                          litellm/config.yaml
  LLM_MODEL=kensho-chat
```

Why use it:

- **Fallbacks.** If the primary model errors or times out, the proxy retries on another model without a worker change (`router_settings.fallbacks`).
- **One place for provider keys.** Workers hold a single proxy key; rotating or adding provider keys happens on the proxy.
- **Swapping models by config.** Change `litellm_params.model` behind the `kensho-chat` alias and every agent follows, with no worker redeploy.
- **Spend and usage tracking** per key, if the proxy is run with a database (not configured here).

## Key files

| File | Role |
|---|---|
| `voice support/src/config/models.py` (`build_llm`, `litellm` branch) | Builds `openai.LLM(model=LLM_MODEL, base_url=LITELLM_BASE_URL, api_key=LITELLM_API_KEY, temperature=...)` |
| `voice support/litellm/config.yaml` | Proxy config: model aliases, fallbacks, timeouts, logging, master key |
| `voice support/run.sh` (`litellm` mode) | Starts the proxy locally on `127.0.0.1` |
| `voice support/tests/test_llm_provider.py` | Offline tests for the `litellm` branch of `build_llm()` |

## Model aliases

Defined in `voice support/litellm/config.yaml`. The worker refers to aliases, never to provider model ids.

| Alias (`model_name`) | Upstream (`litellm_params.model`) | Used by |
|---|---|---|
| `kensho-chat` | `openrouter/anthropic/claude-sonnet-4.5` | All agents (`LLM_MODEL`, default when unset) |
| `kensho-chat-fallback` | `openrouter/google/gemini-3.1-flash-lite` | Fallback for `kensho-chat` |
| `kensho-formulation` | `openrouter/anthropic/claude-haiku-4.5` | Session notes and case formulation, if routed through the proxy (see below) |

The conversation model must support tool calling: handoffs, screeners and every tool in [Tools](tools.md) depend on it. Check this before changing `kensho-chat` or its fallback.

Open question: the OpenRouter slug `google/gemini-3.1-flash-lite` mirrors the LiveKit Inference default; confirm it exists on OpenRouter before relying on the fallback.

## Proxy settings

| Setting | Value | Reason |
|---|---|---|
| `router_settings.num_retries` | `1` | A voice turn cannot wait through several retries |
| `router_settings.timeout` | `15` (seconds) | Bounds a stuck upstream call; the fallback then takes over |
| `router_settings.fallbacks` | `kensho-chat` → `kensho-chat-fallback` | Keeps calls alive during a provider outage |
| `litellm_settings.turn_off_message_logging` | `true` | Prompts and responses contain mental-health data and must not reach proxy logs or logging callbacks |
| `general_settings.master_key` | `os.environ/LITELLM_MASTER_KEY` | Proxy rejects requests without this key (or a virtual key) |

## What goes through the proxy

With `LLM_PROVIDER=litellm`, `session.llm` is a plain `openai.LLM`, so the following all use the proxy:

- Every agent's conversation turns.
- The per-turn crisis classifier, **unless** `SAFETY_CHECK_MODEL` is set (then it uses LiveKit Inference directly; see [Safety](safety.md)).
- Handoff summaries (`workflows/handoff.py`), which use the session LLM.

Not routed automatically:

| Call | How to route it through the proxy |
|---|---|
| Session notes and case formulation (`agents/formulation.py`) | `FORMULATION_BASE_URL=<proxy>/v1`, `FORMULATION_API_KEY=<proxy key>`, `FORMULATION_MODEL=kensho-formulation` (and leave `FORMULATION_PROVIDER` unset) |
| Embeddings (`embedding.py`) | Add an embedding model entry to `config.yaml`, then set `EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY`, `EMBEDDING_MODEL` to match. No embedding alias is defined yet. |
| Supabase edge function `rebuild-formulation` | Uses its own env in Supabase; it can only reach a proxy with a public URL |
| STT (Deepgram) and TTS (Cartesia) | Not LLM traffic; unaffected |

`LLM_PROVIDER=openai_realtime` cannot use the proxy.

## Configuration

Worker (`voice support/.env`):

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `LLM_PROVIDER` | yes | `inference` | Set to `litellm` |
| `LLM_MODEL` | no | `kensho-chat` | Alias from `config.yaml` |
| `LITELLM_API_KEY` | yes | none (`KeyError` when the session is built) | Proxy master key or a virtual key |
| `LITELLM_BASE_URL` | no | `http://localhost:4000` | Proxy URL; trailing slash stripped |
| `LLM_TEMPERATURE` | no | `0.3` | Still applied; sent with each request |

Proxy process:

| Variable | Purpose |
|---|---|
| `LITELLM_MASTER_KEY` | Proxy auth key. Use a long random value starting with `sk-`. |
| `OPENROUTER_API_KEY` | Upstream key referenced by `config.yaml` (`os.environ/OPENROUTER_API_KEY`) |
| `LITELLM_PORT` | `run.sh` only; host port, default `4000` |
| `LITELLM_IMAGE` | `run.sh` only; Docker image, default `ghcr.io/berriai/litellm:v1.83.7-stable` |

## Running locally

```bash
cd "voice support"
# .env: LLM_PROVIDER=litellm, LITELLM_MASTER_KEY=sk-..., LITELLM_API_KEY=<same>, OPENROUTER_API_KEY=...
./run.sh litellm      # terminal 1: proxy on http://127.0.0.1:4000
./run.sh              # terminal 2: worker + API
```

`run.sh litellm` uses `.venv/bin/litellm` if installed (`pip install 'litellm[proxy]'`), otherwise the pinned Docker image with `--env-file .env` and the config mounted read-only. Either way the proxy is bound to `127.0.0.1` only.

The Docker path passes the whole `.env` to the container. Docker's `--env-file` does not strip quotes, so write values in `.env` without surrounding quotes.

Check the proxy:

```bash
curl -s http://127.0.0.1:4000/v1/models -H "Authorization: Bearer $LITELLM_API_KEY"
```

## Deployment

The production worker runs on LiveKit Cloud, so `localhost` does not reach a proxy on your machine. To use LiteLLM in production:

1. Host the proxy (same Docker image and `config.yaml`) on a service with a public HTTPS URL.
2. Set `LITELLM_MASTER_KEY` and the provider keys as secrets on that host.
3. Add `LLM_PROVIDER=litellm`, `LITELLM_BASE_URL=https://<proxy-host>` and `LITELLM_API_KEY` to the worker secrets (`lk agent update-secrets`; see [Deployment](deployment.md)).
4. Prefer a virtual key with a budget for the worker over the master key. Virtual keys require the proxy to run with a database (`DATABASE_URL`), which this repo does not configure.

Place the proxy in the same region as the LiveKit agents. Every turn adds one network hop, and reply latency is measured end to end (see [Evals](evals.md)).

## Gotchas

- **OpenRouter provider preferences are not applied.** The `openrouter` provider path forces `require_parameters: true` and honours `OPENROUTER_PROVIDER_ORDER`. Through LiteLLM these are not set, so OpenRouter may route to any provider for the model. For tool-heavy use, pick models whose providers all support tools, or route straight to the provider (for example `anthropic/...` with `ANTHROPIC_API_KEY`).
- **Fallback models change behaviour.** A fallback answers in a different voice and follows the crisis prompts with different reliability. Run the crisis-routing eval ([Evals](evals.md)) against any model you add as a fallback.
- **The proxy is a single point of failure** for every LLM call when enabled. The worker does not fall back to a direct provider.
- **The proxy is not exercised by the test suite.** `tests/test_llm_provider.py` checks only how the client is built; it makes no network calls.

## Related docs

[Configuration](configuration.md) · [Agent runtime](agent-runtime.md#llm-build_llm) · [Deployment](deployment.md) · [Safety](safety.md)
