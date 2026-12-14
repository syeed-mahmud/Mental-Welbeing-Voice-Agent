"""Model selection.

LLM is env-driven (so OpenRouter / Inference / any OpenAI-compatible endpoint
can be swapped without code changes). STT, TTS, and the test judge LLM are
plain constants — edit them here if you want to change them.

LLM env vars:
  LLM_PROVIDER: "inference" (default) | "openrouter" | "litellm" | "openai_compatible" | "openai_realtime"
  LLM_MODEL:    model slug, interpretation depends on LLM_PROVIDER
                  - inference         → LiveKit Inference string, e.g. "google/gemini-3.1-flash-lite"
                  - openrouter        → OpenRouter slug, e.g. "anthropic/claude-sonnet-4.5"
                  - litellm           → a `model_name` from litellm/config.yaml, e.g. "kensho-chat"
                  - openai_compatible → whatever your endpoint exposes
                  - openai_realtime   → OpenAI realtime model id, e.g. "gpt-realtime"

Provider-specific env for LLM:
  openrouter        → OPENROUTER_API_KEY (required), OPENROUTER_SITE_URL, OPENROUTER_APP_NAME (optional)
  litellm           → LITELLM_API_KEY (required: the proxy master key or a virtual key),
                      LITELLM_BASE_URL (optional, default http://localhost:4000).
                      Provider keys live on the proxy, not on the worker.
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

# STT — Deepgram Nova-3.
#
# CAREFUL: nova-3 has two different multilingual behaviours and conflating them
# was a real bug here. Verified against the live /v1/models endpoint and by
# transcribing real audio:
#
#   language="multi"   → ONE jointly-trained model covering exactly the 10
#                        languages in STT_MULTI_LANGUAGES below. Auto-detects
#                        and code-switches, but ONLY among those 10. Bengali
#                        script is not in its output space, so Bangla audio
#                        comes back as Devanagari/romanised nonsense at ~0.73
#                        confidence — high enough that nothing flags it.
#   language="bn"      → a SEPARATE monolingual build (multilingual=False on
#                        the model listing). Transcribes Bangla at 0.994-0.998.
#
# So nova-3 does support Bangla, Arabic, Tamil, Urdu and ~55 more — but only
# when the language is named explicitly. See src/agents/language.py for how the
# spoken language is resolved and detected at runtime.
STT_PROVIDER_MODEL = "nova-3"

# The complete set of languages nova-3 handles in language="multi" mode.
# Anything outside this set MUST be requested by explicit language code or it
# is silently mis-transcribed into the nearest in-set language.
STT_MULTI_LANGUAGES = frozenset(
    {"en", "es", "fr", "de", "hi", "it", "ja", "nl", "pt", "ru"}
)

# Base language codes nova-3 accepts explicitly (derived from the /v1/models
# listing). Used to reject codes the model cannot serve before we ask for them.
STT_SUPPORTED_LANGUAGES = frozenset({
    "af", "ar", "as", "be", "bg", "bn", "bs", "ca", "cs", "da", "de", "el",
    "en", "es", "et", "fa", "fi", "fr", "gu", "he", "hi", "hr", "hu", "hy",
    "id", "it", "ja", "ka", "kk", "kn", "ko", "lt", "lv", "mk", "mn", "mr",
    "ms", "ne", "nl", "no", "pa", "pl", "ps", "pt", "ro", "ru", "sk", "sl",
    "sr", "sv", "ta", "te", "th", "tl", "tr", "uk", "ur", "vi", "zh",
})

# TTS — Cartesia Sonic 3.6 (pinned snapshot; 44 languages, incl. Bangla,
# Hindi, Arabic, Tamil, Urdu, Odia). Voice identity persists across language
# switches; the spoken language is set at runtime via
# tools.switch_language() → tts.update_options(language=...).
#
# Floating alias: tracks the most recent stable snapshot, per Cartesia's
# recommendation. Trades reproducibility for staying current — a new stable
# snapshot changes prosody and emotion rendering with no code change here,
# which is worth knowing when triaging "the voice sounds different" reports.
# To pin instead, set a dated snapshot (e.g. "sonic-3.6-2026-08-27"); the
# code paths below are identical either way.
#
# Do NOT point this at "sonic-preview" — beta, changes without notice.
#
# Backwards compatible with the sonic-3 snapshot this replaced. Verified
# against the live API: generation_config (emotion/speed/volume) is accepted,
# speed range is unchanged at 0.6-1.5, and the plugin's _is_sonic_3() matches
# on the "sonic-3" prefix so the sonic-3 payload path still applies.
# Measured on identical Bangla text: 100% round-trip fidelity vs 99.4% on
# sonic-3, with ~16% shorter audio at the same speed (better pacing).
#
# NOTE: 3.6 also accepts a `locale` field (e.g. en-GB) for date/number
# reading, but `language` and `locale` are mutually exclusive — the plugin
# sends `language`, so locale is unavailable without a plugin change.
TTS_PROVIDER_MODEL = "sonic-3.6"

# Default voices — native Bangla voices from Cartesia's public library
# (language bn), since Bangla is the primary audience. The same IDs are
# offered in the frontend picker (frontend/src/lib/profile.ts AGENT_VOICES).
# All are overridden per-user at runtime via voice_preferences in profiles.
# Previous English defaults, for reference: Therapist Jacqueline
# 9626c31c-bec5-4cca-baa8-f8ba9e84c8bc, Crisis Daniel
# 47c38ca4-5f35-497b-b1a3-415245fb35e1, Mindfulness Skylar
# db6b0ed5-d5d3-463d-ae85-518a07d3c2b4, Psychologist Gemma
# 62ae83ad-4f6a-430b-af41-a9bede9286ca.

# Therapist — Rubel (Bangla, male).
TTS_VOICE_THERAPIST    = "2ba861ea-7cdc-43d1-8608-4045b5a41de5"

# Crisis — Rubel (Bangla, male). Same voice as the Therapist, so the crisis
# handoff sounds like the same person staying with the caller.
TTS_VOICE_CRISIS       = "2ba861ea-7cdc-43d1-8608-4045b5a41de5"

# Mindfulness — Ananya (Bangla, female).
TTS_VOICE_MINDFULNESS  = "48b9e1de-e2fa-4914-8b32-31c437813548"

# Psychologist — Rupam (Bangla, male).
TTS_VOICE_PSYCHOLOGIST = "ddf9ec71-3337-4a8a-a318-9a42f72433e2"

# --- Backwards-compat aliases (still used by tests + older code paths) ---
STT_MODEL = f"deepgram/{STT_PROVIDER_MODEL}:multi"
TTS_MODEL_NAME = f"cartesia/{TTS_PROVIDER_MODEL}"
TTS_MODEL = f"{TTS_MODEL_NAME}:{TTS_VOICE_THERAPIST}"

JUDGE_MODEL = "google/gemini-3.1-flash-lite"

# LLM defaults — used only when LLM_MODEL env var is not set.
DEFAULT_LLM_INFERENCE = "google/gemini-3.1-flash-lite"
DEFAULT_LLM_OPENROUTER = "anthropic/claude-sonnet-4.5"
DEFAULT_LLM_REALTIME = "gpt-realtime"
DEFAULT_LLM_LITELLM = "kensho-chat"  # a model_name in litellm/config.yaml
DEFAULT_LITELLM_BASE_URL = "http://localhost:4000"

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

    if provider == "litellm":
        # LiteLLM proxy (OpenAI-compatible gateway). Routing, fallbacks and
        # provider keys are configured on the proxy in litellm/config.yaml;
        # LLM_MODEL names one of its `model_name` entries.
        return openai.LLM(
            model=os.getenv("LLM_MODEL", DEFAULT_LLM_LITELLM),
            base_url=os.getenv("LITELLM_BASE_URL", DEFAULT_LITELLM_BASE_URL).rstrip("/"),
            api_key=os.environ["LITELLM_API_KEY"],
            temperature=temperature,
        )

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
        "'openrouter', 'litellm', 'openai_compatible', or 'openai_realtime'."
    )
