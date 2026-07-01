"""Emotion-aware voice layer.

Detects the caller's vocal emotion (self-hosted ONNX SER, off the reply
critical path) and shapes each turn comfort-first: a rich LLM hint plus
coarse Cartesia speed/volume. Inert unless EMOTION_AWARE is set.
"""

from .analyzer import EmotionAnalyzer
from .integration import (
    EmotionAwareMixin,
    build_analyzer,
    emotion_enabled,
    load_provider,
    start_emotion,
)
from .policy import FAMILIES, EmotionSmoother, ResponseStyle, build_llm_hint, family_for_label
from .provider import EmotionProvider, SedProvider
from .types import EmotionState

__all__ = [
    "EmotionAnalyzer",
    "EmotionAwareMixin",
    "EmotionProvider",
    "SedProvider",
    "EmotionSmoother",
    "EmotionState",
    "ResponseStyle",
    "FAMILIES",
    "build_analyzer",
    "build_llm_hint",
    "emotion_enabled",
    "family_for_label",
    "load_provider",
    "start_emotion",
]
