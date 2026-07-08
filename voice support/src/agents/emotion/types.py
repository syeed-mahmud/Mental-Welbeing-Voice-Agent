"""Shared types for the emotion layer.

EmotionState is a single reading from the speech-emotion model for one
analyzed audio window. It is deliberately small and free of any LiveKit /
torch / onnx imports so config.userdata can reference it without a cycle.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class EmotionState:
    """One emotion reading from the analyzer.

    - raw_scores: model label -> probability (whatever the provider emits)
    - top_label: highest-scoring raw label
    - confidence: score of top_label (0..1)
    - valence/arousal: optional continuous dims if the provider supplies them
    """

    raw_scores: dict[str, float] = field(default_factory=dict)
    top_label: str = "neutral"
    confidence: float = 0.0
    valence: float | None = None
    arousal: float | None = None

    def topk(self, k: int = 3) -> list[tuple[str, float]]:
        return sorted(self.raw_scores.items(), key=lambda kv: kv[1], reverse=True)[:k]
