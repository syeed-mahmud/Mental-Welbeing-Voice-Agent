"""Comfort-biased emotion → response policy.

Three layers, deliberately decoupled (see docs in the build thread):
  - detection  : the provider emits raw labels + scores (rich)
  - this policy : maps any raw label to one of a few RESPONSE FAMILIES, each
                  carrying an LLM hint (free, rich) + coarse Cartesia output
                  controls (the only hard limit — TTS can't render dozens of
                  timbres)
  - smoothing   : EmotionSmoother eases between families across turns and is
                  biased toward comfort so a single blip never whiplashes the
                  voice (e.g. a nervous laugh after long sadness)

Cartesia controls: speed/volume are reliable floats anchored to the agent's
0.85 baseline. The Sonic-3 `emotion` string vocab (beta) is uncertain, so it
defaults to None (omitted) per family — populate `cartesia_emotion` once the
exact accepted values are confirmed, no code change needed elsewhere.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from .types import EmotionState


def _allow_positive() -> bool:
    """Whether to modulate toward 'warm'/cheerful on positive detections.

    OFF by default: asymmetric-harm safety. SER misreads distress (crying)
    as 'happy' fairly often, and sounding cheerful at a distressed caller is
    harmful — whereas a wrong 'gentle' read is harmless. So positive
    modulation is gated; enable only after validating the model on real
    speech. Set EMOTION_ALLOW_POSITIVE=1 to turn warmth back on."""
    return os.getenv("EMOTION_ALLOW_POSITIVE", "0").strip().lower() in ("1", "true", "yes")

# Fallback only. On return to neutral the integration restores each TTS's own
# creation speed (tools.voice_baseline); this is used when that is unknown.
_BASE_SPEED = 1.0


@dataclass(frozen=True)
class ResponseStyle:
    family: str
    llm_hint: str          # injected into the turn; free, as rich as we like
    speed: float           # absolute Cartesia speed
    volume: float          # absolute Cartesia volume
    cartesia_emotion: str | None = None  # Sonic-3 emotion string, if confirmed


NEUTRAL = ResponseStyle(
    family="neutral",
    llm_hint="",
    speed=_BASE_SPEED,
    volume=1.0,
    cartesia_emotion="content",  # warm, present baseline — not flat/robotic
)

# Comfort-biased family table. Hints are guidance for THIS turn only.
FAMILIES: dict[str, ResponseStyle] = {
    "neutral": NEUTRAL,
    "comfort": ResponseStyle(
        "comfort",
        "The caller sounds tearful or in distress. Slow down, validate first, "
        "be gentle and unhurried. Do not rush to fix.",
        speed=1.0, volume=0.9,
        cartesia_emotion="sad",  # gently moved / with them — empathy, not flat
    ),
    "grounding": ResponseStyle(
        "grounding",
        "The caller sounds anxious or fearful. Stay calm and steady, keep "
        "replies short and grounding, one thing at a time.",
        speed=1.0, volume=1.0,
        cartesia_emotion="calm",
    ),
    "deescalate": ResponseStyle(
        "deescalate",
        "The caller sounds frustrated or angry. Stay non-defensive and even, "
        "acknowledge the frustration, do not argue or over-explain.",
        speed=1.0, volume=0.95,
        cartesia_emotion="calm",
    ),
    "clarify": ResponseStyle(
        "clarify",
        "The caller sounds confused or uncertain. Slow down, simplify, check "
        "understanding, avoid jargon.",
        speed=1.0, volume=1.0,
        cartesia_emotion="content",  # warm, patient
    ),
    "reassure": ResponseStyle(
        "reassure",
        "The caller sounds ashamed, guilty, or embarrassed. Reassure and "
        "normalize gently, no judgment, soften your tone.",
        speed=1.0, volume=0.9,
        cartesia_emotion="content",  # warm, normalizing
    ),
    "reengage": ResponseStyle(
        "reengage",
        "The caller sounds tired, flat, or low-energy. Gently re-engage with "
        "warmth, keep the load light, don't push.",
        speed=1.0, volume=1.0,
        cartesia_emotion="content",
    ),
    "warm": ResponseStyle(
        "warm",
        "The caller sounds lighter or positive. You can warm up a touch and "
        "share in it — stay genuine, don't overdo it.",
        speed=1.0, volume=1.0,
        cartesia_emotion="happy",  # genuine shared lift (gated by allow_positive)
    ),
}

# Map raw model labels (and common emotion words from richer models) to a
# response family. Unknown labels fall through to neutral.
LABEL_TO_FAMILY: dict[str, str] = {
    # core categorical (e.g. IEMOCAP 4-class) ---------------------------------
    "sad": "comfort", "sadness": "comfort", "grief": "comfort",
    "distress": "comfort", "pain": "comfort", "despair": "comfort",
    "angry": "deescalate", "anger": "deescalate", "contempt": "deescalate",
    "disgust": "deescalate", "frustration": "deescalate",
    "happy": "warm", "happiness": "warm", "joy": "warm",
    "amusement": "warm", "excitement": "warm", "content": "warm",
    "neutral": "neutral", "calm": "neutral", "calmness": "neutral",
    # richer models (emotion2vec / Hume-style vocab) --------------------------
    "fear": "grounding", "fearful": "grounding", "anxiety": "grounding",
    "anxious": "grounding", "nervous": "grounding", "worried": "grounding",
    "confusion": "clarify", "confused": "clarify", "doubt": "clarify",
    "shame": "reassure", "guilt": "reassure", "embarrassment": "reassure",
    "tired": "reengage", "tiredness": "reengage", "bored": "reengage",
    "boredom": "reengage", "fatigue": "reengage",
    # SED event labels (cnn8rnn AudioSet) -------------------------------------
    "crying": "comfort", "laughter": "warm", "sigh": "grounding",
}


def family_for_label(label: str) -> str:
    fam = LABEL_TO_FAMILY.get(label.strip().lower(), "neutral")
    # Asymmetric safety: never warm up (cheerful) unless explicitly allowed.
    # A misread of crying-as-happy must not make the agent sound lighter.
    if fam == "warm" and not _allow_positive():
        return "neutral"
    return fam


def build_llm_hint(style: ResponseStyle, state: EmotionState) -> str:
    """The free, rich part. The family hint plus the raw top-3 signal so the
    model can read nuance the coarse family doesn't capture."""
    if style.family == "neutral":
        return ""
    top = ", ".join(f"{lbl} {score:.2f}" for lbl, score in state.topk(3))
    extra = f" (voice signal: {top})" if top else ""
    return f"[Voice emotion — {style.llm_hint}{extra}]"


class EmotionSmoother:
    """Eases between families across turns, biased toward comfort.

    Keeps a decayed score per family. Each update decays all, then adds the
    incoming family's weight (scaled by confidence). Distress families decay
    slower (stickiness) so we don't snap to 'warm' on one light blip after
    sustained sadness. Below `floor`, returns neutral.
    """

    # Families we are slow to leave (comfort bias).
    _STICKY = {"comfort", "grounding", "reassure"}

    def __init__(self, decay: float = 0.6, floor: float = 0.35) -> None:
        self._decay = decay
        self._floor = floor
        self._scores: dict[str, float] = {}

    def update(self, state: EmotionState, confidence_floor: float = 0.3) -> ResponseStyle:
        if state.confidence < confidence_floor:
            family = "neutral"
            weight = 0.0
        else:
            family = family_for_label(state.top_label)
            weight = state.confidence

        for fam in list(self._scores):
            d = self._decay * (1.15 if fam in self._STICKY else 1.0)
            self._scores[fam] = self._scores.get(fam, 0.0) * min(d, 0.95)
            if self._scores[fam] < 1e-3:
                del self._scores[fam]

        if family != "neutral" and weight > 0:
            self._scores[family] = self._scores.get(family, 0.0) + weight

        if not self._scores:
            return FAMILIES["neutral"]
        best = max(self._scores, key=self._scores.get)
        if self._scores[best] < self._floor:
            return FAMILIES["neutral"]
        return FAMILIES.get(best, FAMILIES["neutral"])
