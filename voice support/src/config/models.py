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

# TTS — Cartesia Sonic-3. Multilingual (40+ languages including Bangla). The
# voice identity persists across languages; the spoken language is set at
# runtime via tools.switch_language() → tts.update_options(language=...).
# To swap voices, browse https://play.cartesia.ai/voices and copy the UUID.
TTS_PROVIDER_MODEL = "sonic-3"

# Session-level voice — TherapistAgent (entry) inherits this.
TTS_VOICE_THERAPIST    = "f31cc6a7-c1e8-4764-980c-60a361443dd1"  # Robyn — neutral, mature, AU female (warm)

# Per-specialist voices — overridden on each Agent class via cartesia.TTS.
# Different character per agent so handoffs feel like distinct people.
TTS_VOICE_CRISIS       = "a167e0f3-df7e-4d52-a9c3-f949145efdab"  # Blake — American adult male
TTS_VOICE_MINDFULNESS  = "5c5ad5e7-1020-476b-8b91-fdcbe9cc313c"  # Daniela — calm, trusting, MX female
TTS_VOICE_PSYCHOLOGIST = "9626c31c-bec5-4cca-baa8-f8ba9e84c8bc"  # Jacqueline — confident, young, US female

# --- Backwards-compat aliases (still used by tests + older code paths) ---
STT_MODEL = f"deepgram/{STT_PROVIDER_MODEL}:multi"
TTS_MODEL_NAME = f"cartesia/{TTS_PROVIDER_MODEL}"
TTS_MODEL = f"{TTS_MODEL_NAME}:{TTS_VOICE_THERAPIST}"

JUDGE_MODEL = "openai/gpt-5.3-chat-latest"

# LLM defaults — used only when LLM_MODEL env var is not set.
DEFAULT_LLM_INFERENCE = "openai/gpt-5.3-chat-latest"
DEFAULT_LLM_OPENROUTER = "anthropic/claude-sonnet-4.5"
DEFAULT_LLM_REALTIME = "gpt-realtime"


def is_realtime_llm() -> bool:
    """True when LLM_PROVIDER selects a speech-to-speech realtime model.

    In that mode, AgentSession does not take separate STT or TTS — the
    realtime model handles the whole pipeline."""
    return os.getenv("LLM_PROVIDER", "inference").strip().lower() == "openai_realtime"


def build_llm() -> LLMLike:
    provider = os.getenv("LLM_PROVIDER", "inference").strip().lower()

    if provider == "inference":
        return os.getenv("LLM_MODEL", DEFAULT_LLM_INFERENCE)

    if provider == "openrouter":
        kwargs: dict = {"model": os.getenv("LLM_MODEL", DEFAULT_LLM_OPENROUTER)}
        if site_url := os.getenv("OPENROUTER_SITE_URL"):
            kwargs["site_url"] = site_url
        if app_name := os.getenv("OPENROUTER_APP_NAME"):
            kwargs["app_name"] = app_name
        return openai.LLM.with_openrouter(**kwargs)

    if provider == "openai_compatible":
        base_url = os.environ["OPENAI_BASE_URL"]
        api_key = os.environ["OPENAI_API_KEY"]
        model = os.environ["LLM_MODEL"]
        return openai.LLM(model=model, base_url=base_url, api_key=api_key)

    if provider == "openai_realtime":
        model = os.getenv("LLM_MODEL", DEFAULT_LLM_REALTIME)
        voice = os.getenv("REALTIME_VOICE", "coral")
        return openai.realtime.RealtimeModel(model=model, voice=voice)

    raise ValueError(
        f"Unknown LLM_PROVIDER={provider!r}. Expected 'inference', "
        "'openrouter', 'openai_compatible', or 'openai_realtime'."
    )
