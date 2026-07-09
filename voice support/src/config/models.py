"""Model selection.

LLM is env-driven (so OpenRouter / Inference / any OpenAI-compatible endpoint
can be swapped without code changes). STT, TTS, and the test judge LLM are
plain constants — edit them here if you want to change them.

LLM env vars:
  LLM_PROVIDER: "inference" (default) | "openrouter" | "openai_compatible" | "openai_realtime"
  LLM_MODEL:    model slug, interpretation depends on LLM_PROVIDER
                  - inference         → LiveKit Inference string, e.g. "openai/gpt-5.3-chat-latest"
                  - openrouter        → OpenRouter slug, e.g. "anthropic/claude-sonnet-4.5"
                  - openai_compatible → whatever your endpoint exposes
                  - openai_realtime   → OpenAI realtime model id, e.g. "gpt-realtime"

Provider-specific env for LLM:
  openrouter        → OPENROUTER_API_KEY (required), OPENROUTER_SITE_URL, OPENROUTER_APP_NAME (optional)
  openai_compatible → OPENAI_BASE_URL, OPENAI_API_KEY (both required)
  openai_realtime   → OPENAI_API_KEY (required — realtime does not go through LiveKit Inference).
                      Optional: REALTIME_VOICE (default "coral").
                      In this mode STT and TTS are bundled into the realtime model, so the
                      STT_MODEL / TTS_MODEL constants below are ignored.
"""

from __future__ import annotations

import os
from typing import Union

from livekit.agents import inference
from livekit.agents.llm import LLM as BaseLLM
from livekit.agents.llm import RealtimeModel as BaseRealtimeModel
from livekit.plugins import openai

LLMLike = Union[str, BaseLLM, BaseRealtimeModel]

# Direct provider plugins are used in src/agent.py (deepgram.STT, cartesia.TTS)
# instead of LiveKit Inference strings. The constants below describe the
# pipeline; the keys themselves come from .env (DEEPGRAM_API_KEY, CARTESIA_API_KEY).

# STT — Deepgram Nova-3 multilingual. Supports Bangla (bn), Hindi (hi), Arabic
# (ar), and 60+ other languages.
STT_PROVIDER_MODEL = "nova-3"

# TTS — Cartesia Sonic-3 (pinned snapshot for stability; supports 40+ languages
# including Bangla, Hindi, Arabic, etc.). Voice identity persists across
# language switches; the spoken language is set at runtime via
# tools.switch_language() → tts.update_options(language=...).
# Snapshot: sonic-3-2026-01-12 (stable, production-ready, multilingual)
TTS_PROVIDER_MODEL = "sonic-3-2026-01-12"

# Default voices — all from Cartesia's "stable voices best for voice agents"
# list (Katie, Jacqueline, Brooke · Female; Ronald, Carson · Male).
# Different character per agent so handoffs feel like distinct people.
# These are overridden per-user at runtime via voice_preferences in profiles.

# Therapist — Jacqueline: empathic, reassuring, young US female
TTS_VOICE_THERAPIST    = "9626c31c-bec5-4cca-baa8-f8ba9e84c8bc"

# Crisis — Ronald: steady, deep, calm male — distinct from Therapist
TTS_VOICE_CRISIS       = "5ee9feff-1265-424a-9d7f-8e4d431a12c7"

# Mindfulness — Tessa: warm, gentle female (Cartesia's recommended emotive
# voice; ideal for meditation / breathing exercises)
TTS_VOICE_MINDFULNESS  = "6ccbfb76-1fc6-48f7-b71d-91ac6298247b"

# Psychologist — Brooke: confident, enunciating female — clinically neutral
TTS_VOICE_PSYCHOLOGIST = "e07c00bc-4134-4eae-9ea4-1a55fb45746b"

# --- Backwards-compat aliases (still used by tests + older code paths) ---
STT_MODEL = f"deepgram/{STT_PROVIDER_MODEL}:multi"
TTS_MODEL_NAME = f"cartesia/{TTS_PROVIDER_MODEL}"
TTS_MODEL = f"{TTS_MODEL_NAME}:{TTS_VOICE_THERAPIST}"

JUDGE_MODEL = "openai/gpt-5.3-chat-latest"

# LLM defaults — used only when LLM_MODEL env var is not set.
DEFAULT_LLM_INFERENCE = "openai/gpt-5.3-chat-latest"
DEFAULT_LLM_OPENROUTER = "anthropic/claude-sonnet-4.5"
DEFAULT_LLM_REALTIME = "gpt-realtime"

# Conversation sampling temperature. Pinned low: provider defaults (~1.0)
# add randomness we don't want in a safety-critical therapy/crisis context.
# Override with LLM_TEMPERATURE.
DEFAULT_LLM_TEMPERATURE = 0.3


def _llm_temperature() -> float:
    raw = os.getenv("LLM_TEMPERATURE", "").strip()
    try:
        value = float(raw) if raw else DEFAULT_LLM_TEMPERATURE
    except ValueError:
        return DEFAULT_LLM_TEMPERATURE
    return min(max(value, 0.0), 1.0)


def is_realtime_llm() -> bool:
    """True when LLM_PROVIDER selects a speech-to-speech realtime model.

    In that mode, AgentSession does not take separate STT or TTS — the
    realtime model handles the whole pipeline."""
    return os.getenv("LLM_PROVIDER", "inference").strip().lower() == "openai_realtime"


def build_llm() -> LLMLike:
    provider = os.getenv("LLM_PROVIDER", "inference").strip().lower()
    temperature = _llm_temperature()

    if provider == "inference":
        # inference.LLM (not a bare model string) so the temperature pin
        # reaches LiveKit Inference too.
        return inference.LLM(
            model=os.getenv("LLM_MODEL", DEFAULT_LLM_INFERENCE),
            extra_kwargs={"temperature": temperature},
        )

    if provider == "openrouter":
        kwargs: dict = {
            "model": os.getenv("LLM_MODEL", DEFAULT_LLM_OPENROUTER),
            "temperature": temperature,
        }
        if site_url := os.getenv("OPENROUTER_SITE_URL"):
            kwargs["site_url"] = site_url
        if app_name := os.getenv("OPENROUTER_APP_NAME"):
            kwargs["app_name"] = app_name

        # require_parameters is always on: this agent's handoffs, screeners and
        # tools need function-calling, so never route to a provider without it.
        # Optionally prefer a low-latency provider, e.g.
        #   OPENROUTER_PROVIDER_ORDER=google-ai-studio
        prefs: dict = {"require_parameters": True, "allow_fallbacks": True}
        if order := os.getenv("OPENROUTER_PROVIDER_ORDER"):
            prefs["order"] = [p.strip() for p in order.split(",") if p.strip()]
        kwargs["provider"] = prefs

        return openai.LLM.with_openrouter(**kwargs)

    if provider == "openai_compatible":
        base_url = os.environ["OPENAI_BASE_URL"]
        api_key = os.environ["OPENAI_API_KEY"]
        model = os.environ["LLM_MODEL"]
        return openai.LLM(
            model=model,
            base_url=base_url,
            api_key=api_key,
            temperature=temperature,
        )

    if provider == "openai_realtime":
        model = os.getenv("LLM_MODEL", DEFAULT_LLM_REALTIME)
        voice = os.getenv("REALTIME_VOICE", "coral")
        # The realtime API rejects temperatures below 0.6.
        return openai.realtime.RealtimeModel(
            model=model, voice=voice, temperature=max(temperature, 0.6)
        )

    raise ValueError(
        f"Unknown LLM_PROVIDER={provider!r}. Expected 'inference', "
        "'openrouter', 'openai_compatible', or 'openai_realtime'."
    )
