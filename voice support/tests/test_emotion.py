"""Tests for the emotion layer (engine only — no live audio / real model).

Covers: family mapping, comfort-biased smoothing, hint building, the ONNX
provider's fail-open behavior, the analyzer's background scheduling +
circuit breaker, and the mixin's flag-gated, fail-open turn hook.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents.emotion import (  # noqa: E402
    EmotionAnalyzer,
    EmotionAwareMixin,
    EmotionSmoother,
    EmotionState,
    build_llm_hint,
    emotion_enabled,
    family_for_label,
)
from agents.emotion.policy import FAMILIES, family_for_label as _ffl  # noqa: E402,F401
from agents.emotion.provider import EmotionProvider, SedProvider  # noqa: E402


# ---------------------------------------------------------------------------
# label -> family
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("label,family", [
    ("sad", "comfort"), ("grief", "comfort"), ("distress", "comfort"),
    ("angry", "deescalate"), ("frustration", "deescalate"),
    # Positive labels are gated to neutral by default (asymmetric safety).
    ("happy", "neutral"), ("joy", "neutral"), ("amusement", "neutral"),
    ("fear", "grounding"), ("anxious", "grounding"),
    ("confusion", "clarify"), ("doubt", "clarify"),
    ("shame", "reassure"), ("guilt", "reassure"),
    ("tired", "reengage"), ("bored", "reengage"),
    ("neutral", "neutral"), ("calm", "neutral"),
    ("something-unknown", "neutral"),
])
def test_family_mapping(label, family) -> None:
    assert family_for_label(label) == family


def test_family_mapping_case_insensitive() -> None:
    assert family_for_label("  SAD ") == "comfort"


def test_positive_gated_off_by_default(monkeypatch) -> None:
    # Asymmetric safety: crying misread as "happy" must NOT make the agent warm.
    monkeypatch.delenv("EMOTION_ALLOW_POSITIVE", raising=False)
    assert family_for_label("happy") == "neutral"


def test_positive_allowed_with_flag(monkeypatch) -> None:
    monkeypatch.setenv("EMOTION_ALLOW_POSITIVE", "1")
    assert family_for_label("happy") == "warm"


# ---------------------------------------------------------------------------
# hint building
# ---------------------------------------------------------------------------


def test_hint_empty_for_neutral() -> None:
    assert build_llm_hint(FAMILIES["neutral"], EmotionState()) == ""


def test_hint_has_guidance_and_raw_signal() -> None:
    st = EmotionState(raw_scores={"sad": 0.7, "neutral": 0.3}, top_label="sad", confidence=0.7)
    hint = build_llm_hint(FAMILIES["comfort"], st)
    assert "tearful" in hint or "distress" in hint
    assert "sad 0.70" in hint  # raw top-k passed through for nuance


# ---------------------------------------------------------------------------
# smoother — comfort bias + neutral floor
# ---------------------------------------------------------------------------


def _state(label, conf):
    return EmotionState(raw_scores={label: conf}, top_label=label, confidence=conf)


def test_smoother_low_confidence_is_neutral() -> None:
    s = EmotionSmoother()
    assert s.update(_state("sad", 0.1), confidence_floor=0.3).family == "neutral"


def test_smoother_sustained_sadness_reaches_comfort() -> None:
    s = EmotionSmoother()
    style = "neutral"
    for _ in range(3):
        style = s.update(_state("sad", 0.8)).family
    assert style == "comfort"


def test_smoother_comfort_bias_no_whiplash_on_single_blip() -> None:
    # Long sadness, then ONE light/positive reading — should not snap to warm.
    s = EmotionSmoother()
    for _ in range(4):
        s.update(_state("sad", 0.85))
    after_blip = s.update(_state("happy", 0.6)).family
    assert after_blip != "warm"  # stays comforting/eased, not whiplashed


def test_smoother_sustained_positive_stays_safe_by_default() -> None:
    # Positive gated off → sustained "happy" reads map to neutral, so the
    # smoother eases out of comfort to neutral, never to warm/cheerful.
    s = EmotionSmoother()
    for _ in range(3):
        s.update(_state("sad", 0.85))
    style = "comfort"
    for _ in range(8):
        style = s.update(_state("happy", 0.9)).family
    assert style == "neutral"


def test_smoother_reaches_warm_when_positive_allowed(monkeypatch) -> None:
    monkeypatch.setenv("EMOTION_ALLOW_POSITIVE", "1")
    s = EmotionSmoother()
    style = "neutral"
    for _ in range(6):
        style = s.update(_state("happy", 0.9)).family
    assert style == "warm"


# ---------------------------------------------------------------------------
# SED provider
# ---------------------------------------------------------------------------

import os as _os  # noqa: E402

_SED_MODEL = str(Path(__file__).resolve().parent.parent / "models" / "ser" / "sed_backbone.onnx")
_SED_FB = str(Path(__file__).resolve().parent.parent / "models" / "ser" / "sed_melfb.npy")
_HAS_SED = _os.path.exists(_SED_MODEL) and _os.path.exists(_SED_FB)


def test_sed_provider_missing_is_neutral() -> None:
    p = SedProvider(model_path="/nope/x.onnx", mel_fb_path="/nope/fb.npy")
    assert p.ready is False
    assert p.infer([0.0] * 32000).confidence == 0.0


def test_sed_provider_sample_rate_is_32k() -> None:
    assert SedProvider(model_path="/nope", mel_fb_path="/nope").sample_rate == 32000


@pytest.mark.skipif(not _HAS_SED, reason="SED model not present")
def test_sed_provider_loads_and_infers() -> None:
    import numpy as np
    p = SedProvider(model_path=_SED_MODEL, mel_fb_path=_SED_FB)
    assert p.ready is True
    st = p.infer((np.random.RandomState(0).randn(32000 * 4) * 0.1).astype(np.float32))
    # groups present, scores are valid probabilities, label maps to a family
    assert set(st.raw_scores) == {"crying", "laughter"}
    assert all(0.0 <= v <= 1.0 for v in st.raw_scores.values())
    assert _ffl(st.top_label) in FAMILIES


def test_sed_event_labels_map_to_families() -> None:
    assert family_for_label("crying") == "comfort"
    assert family_for_label("sigh") == "grounding"
    # laughter gated to neutral by default (asymmetric safety)
    assert family_for_label("laughter") == "neutral"


# ---------------------------------------------------------------------------
# analyzer — background scheduling + circuit breaker
# ---------------------------------------------------------------------------


class _FakeProvider(EmotionProvider):
    def __init__(self, state=None, *, raises=False, sleep=0.0):
        self._state = state or EmotionState()
        self._raises = raises
        self._sleep = sleep

    def infer(self, pcm):
        if self._sleep:
            time.sleep(self._sleep)
        if self._raises:
            raise RuntimeError("boom")
        return self._state


def _silence(n):
    return [0.0] * n


@pytest.mark.asyncio
async def test_analyzer_updates_style_from_provider() -> None:
    prov = _FakeProvider(_state("sad", 0.8))
    a = EmotionAnalyzer(prov, window_s=1.0)
    a.feed_frame(_silence(16000))
    a.maybe_schedule(now=0.0)
    await a._task
    assert a.current_style().family == "comfort"


@pytest.mark.asyncio
async def test_analyzer_window_is_capped() -> None:
    import numpy as np

    a = EmotionAnalyzer(_FakeProvider(), sample_rate=16000, window_s=1.0)
    a.feed_frame(_silence(16000))
    a.feed_frame(_silence(16000))  # 2s fed into a 1s window
    assert a._count == 16000               # ring stays at window size
    assert isinstance(a._ring, np.ndarray)
    assert len(a._ring) == 16000
    assert len(a._ordered_tail()) == 16000  # ordered read returns the window


@pytest.mark.asyncio
async def test_analyzer_ring_preserves_recent_order() -> None:
    import numpy as np
    # Window holds last 4 samples; feed 1..6 → ring should yield [3,4,5,6].
    a = EmotionAnalyzer(_FakeProvider(), sample_rate=4, window_s=1.0)
    for v in (1.0, 2.0, 3.0, 4.0, 5.0, 6.0):
        a.feed_frame([v])
    assert np.allclose(a._ordered_tail(), [3.0, 4.0, 5.0, 6.0])


@pytest.mark.asyncio
async def test_analyzer_breaker_trips_on_repeated_errors() -> None:
    a = EmotionAnalyzer(_FakeProvider(raises=True), window_s=1.0, breaker_threshold=3)
    for i in range(3):
        a.feed_frame(_silence(16000))
        a.maybe_schedule(now=float(i) * 10)  # bypass min-interval
        await a._task
    assert a.tripped is True
    assert a.current_style().family == "neutral"


@pytest.mark.asyncio
async def test_analyzer_breaker_trips_on_slow_inference() -> None:
    a = EmotionAnalyzer(
        _FakeProvider(_state("sad", 0.9), sleep=0.05),
        window_s=1.0, max_latency_s=0.01, breaker_threshold=2,
    )
    for i in range(2):
        a.feed_frame(_silence(16000))
        a.maybe_schedule(now=float(i) * 10)
        await a._task
    assert a.tripped is True


def test_analyzer_min_interval_single_flight() -> None:
    a = EmotionAnalyzer(_FakeProvider(), window_s=1.0)
    a.feed_frame(_silence(16000))
    a.maybe_schedule(now=0.0)
    first = a._task
    a.maybe_schedule(now=0.1)  # within 1.5s min-interval → no new task
    assert a._task is first


# ---------------------------------------------------------------------------
# flag + mixin
# ---------------------------------------------------------------------------


def test_emotion_disabled_by_default(monkeypatch) -> None:
    monkeypatch.delenv("EMOTION_AWARE", raising=False)
    assert emotion_enabled() is False


def test_emotion_flag_on(monkeypatch) -> None:
    monkeypatch.setenv("EMOTION_AWARE", "1")
    assert emotion_enabled() is True


class _Base:
    async def on_user_turn_completed(self, turn_ctx, new_message):
        self.super_called = True


class _Agent(EmotionAwareMixin, _Base):
    def __init__(self, session):
        self.session = session
        self.super_called = False


class _TurnCtx:
    def __init__(self):
        self.messages = []

    def add_message(self, role, content):
        self.messages.append((role, content))


@pytest.mark.asyncio
async def test_mixin_noop_without_analyzer() -> None:
    agent = _Agent(SimpleNamespace(tts=None))  # no _emotion_analyzer attr
    ctx = _TurnCtx()
    await agent.on_user_turn_completed(ctx, object())
    assert agent.super_called is True       # always chains to super
    assert ctx.messages == []               # nothing injected


@pytest.mark.asyncio
async def test_mixin_applies_style_when_analyzer_present() -> None:
    prov = _FakeProvider(_state("sad", 0.9))
    analyzer = EmotionAnalyzer(prov, window_s=1.0)
    analyzer._style = FAMILIES["comfort"]  # pretend a reading landed

    captured = {}

    class _TTS:
        def update_options(self, **kw):
            captured.update(kw)

    session = SimpleNamespace(tts=_TTS(), _emotion_analyzer=analyzer)
    agent = _Agent(session)
    ctx = _TurnCtx()
    await agent.on_user_turn_completed(ctx, object())

    assert agent.super_called is True
    assert any("Voice emotion" in c for _, c in ctx.messages)   # hint injected
    assert captured["speed"] == FAMILIES["comfort"].speed       # tts nudged
    assert captured["volume"] == FAMILIES["comfort"].volume


@pytest.mark.asyncio
async def test_mixin_neutral_does_not_touch_tts() -> None:
    analyzer = EmotionAnalyzer(_FakeProvider(), window_s=1.0)  # style stays NEUTRAL
    touched = {"called": False}

    class _TTS:
        def update_options(self, **kw):
            touched["called"] = True

    session = SimpleNamespace(tts=_TTS(), _emotion_analyzer=analyzer)
    agent = _Agent(session)
    ctx = _TurnCtx()
    await agent.on_user_turn_completed(ctx, object())
    assert touched["called"] is False
    assert ctx.messages == []


@pytest.mark.asyncio
async def test_mixin_neutral_restores_agents_own_speed() -> None:
    """Regression: returning to neutral used to set a global 0.85, leaving the
    Psychologist (created at speed=1.0) slowed for the rest of the call."""
    analyzer = EmotionAnalyzer(_FakeProvider(), window_s=1.0)
    calls = []

    class _TTS:
        def __init__(self):
            self._opts = SimpleNamespace(speed=1.2, volume=None)

        def update_options(self, **kw):
            calls.append(kw)
            for k, v in kw.items():
                if hasattr(self._opts, k):
                    setattr(self._opts, k, v)

    tts = _TTS()
    session = SimpleNamespace(tts=tts, _emotion_analyzer=analyzer)
    agent = _Agent(session)

    analyzer._style = FAMILIES["comfort"]
    await agent.on_user_turn_completed(_TurnCtx(), object())
    assert tts._opts.speed == FAMILIES["comfort"].speed

    analyzer._style = FAMILIES["neutral"]
    await agent.on_user_turn_completed(_TurnCtx(), object())
    assert tts._opts.speed == 1.2          # the agent's own pace, not the fallback
    assert len(calls) == 2


def test_voice_baseline_captured_once() -> None:
    from agents.tools import voice_baseline

    tts = SimpleNamespace(_opts=SimpleNamespace(speed=0.75, volume=None))
    assert voice_baseline(tts)["speed"] == 0.75
    tts._opts.speed = 0.9                  # later change must not move the baseline
    assert voice_baseline(tts)["speed"] == 0.75
