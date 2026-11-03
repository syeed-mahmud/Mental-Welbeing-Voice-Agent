"""Spoken-language resolution and automatic detection.

Tests the pure logic in src/agents/language.py plus the STT-mutation helpers in
tools.py. No network: the probe results below are the REAL (confidence,
transcript-length) values measured against Deepgram nova-3 on synthesized
Bangla / English / code-switched audio, so the scoring is exercised against the
data that motivated its design rather than invented numbers.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents.language import (  # noqa: E402
    DEFAULT_CANDIDATES,
    ProbeResult,
    candidate_languages,
    is_supported,
    normalize_language,
    resolve_stt_language,
    score_probes,
)
from agents.tools import apply_stt_language, apply_pending_stt_language  # noqa: E402
from config import STT_MULTI_LANGUAGES, STT_SUPPORTED_LANGUAGES  # noqa: E402


# --- Real measured probe data ------------------------------------------------
# (language, confidence, transcript_length) from live Deepgram nova-3 probes.

BANGLA_1 = [("bn", 0.9941, 45), ("hi", 0.8906, 46), ("ta", 0.6350, 45),
            ("en", 0.0, 0), ("ar", 0.0, 0), ("ur", 0.0, 0)]
BANGLA_2 = [("bn", 0.9980, 60), ("ar", 0.5800, 52), ("ta", 0.5851, 55),
            ("hi", 0.0, 0), ("en", 0.0, 0), ("ur", 0.0, 0)]
ENGLISH = [("en", 1.0000, 66), ("hi", 0.9941, 66), ("ta", 0.9280, 66),
           ("bn", 0.7254, 60), ("ar", 0.0, 0), ("ur", 0.0, 0)]
# The case that breaks naive scoring: `en` reports 0.999 having transcribed only
# the 19-character English tail, discarding the Bangla; `bn` captured all 60.
MIXED_BN_EN = [("bn", 0.9614, 60), ("en", 0.9990, 19), ("hi", 0.9951, 19),
               ("ta", 0.9431, 60), ("ar", 0.0, 0), ("ur", 0.0, 0)]


def _probes(rows):
    return [ProbeResult(lang, conf, "x" * n) for lang, conf, n in rows]


# --- normalization / support -------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("bn", "bn"), ("BN", "bn"), ("bn-BD", "bn"), ("bn-IN", "bn"),
        ("  EN-us  ", "en"), ("zh-TW", "zh"), ("", None), (None, None), (123, None),
    ],
)
def test_normalize_language(raw, expected):
    assert normalize_language(raw) == expected


def test_bangla_is_supported_but_not_in_multi():
    """The whole bug in one assertion."""
    assert "bn" in STT_SUPPORTED_LANGUAGES
    assert "bn" not in STT_MULTI_LANGUAGES
    assert is_supported("bn")


def test_multi_set_is_exactly_the_ten_documented_languages():
    assert STT_MULTI_LANGUAGES == {
        "en", "es", "fr", "de", "hi", "it", "ja", "nl", "pt", "ru"
    }


def test_unsupported_language_is_rejected():
    assert not is_supported("klingon")
    assert not is_supported("xx")


# --- resolve_stt_language ----------------------------------------------------


@pytest.mark.parametrize("code", sorted(STT_MULTI_LANGUAGES))
def test_in_set_languages_stay_on_multi(code):
    """Regression guard: these must keep code-switching, which is what the
    original fix in switch_language protected."""
    assert resolve_stt_language(code) == "multi"


@pytest.mark.parametrize("code", ["bn", "ar", "ta", "ur", "te", "gu", "th"])
def test_out_of_set_languages_are_named_explicitly(code):
    assert resolve_stt_language(code) == code


def test_region_variant_reduces_to_base():
    # bn-IN exists at Deepgram, bn-BD does not; the base code always works.
    assert resolve_stt_language("bn-BD") == "bn"


@pytest.mark.parametrize("code", [None, "", "klingon", "zz"])
def test_unknown_language_falls_back_to_multi(code):
    assert resolve_stt_language(code) == "multi"


# --- scoring -----------------------------------------------------------------


@pytest.mark.parametrize(
    "rows,expected",
    [(BANGLA_1, "bn"), (BANGLA_2, "bn"), (ENGLISH, "en"), (MIXED_BN_EN, "bn")],
)
def test_scoring_picks_the_true_language(rows, expected):
    winner, _ = score_probes(_probes(rows), priority=list(DEFAULT_CANDIDATES))
    assert winner == expected


def test_coverage_weighting_beats_raw_confidence():
    """On the mixed clip, raw confidence would pick `en` (0.999) even though it
    transcribed only the English tail. Coverage weighting must prefer `bn`."""
    naive = max(MIXED_BN_EN, key=lambda r: r[1])[0]
    assert naive == "en"  # what we must NOT do

    winner, scores = score_probes(_probes(MIXED_BN_EN), priority=list(DEFAULT_CANDIDATES))
    assert winner == "bn"
    assert scores["en"] < scores["bn"]


def test_bangla_beats_hindi_not_the_other_way_round():
    """Devanagari is the trap: `multi` mis-transcribes Bangla as Hindi, and the
    conversation LLM guesses "hi" every time. Scoring must not repeat that."""
    winner, scores = score_probes(_probes(BANGLA_1), priority=list(DEFAULT_CANDIDATES))
    assert winner == "bn"
    assert scores["bn"] > scores["hi"]


def test_low_confidence_candidates_are_discarded():
    winner, scores = score_probes(
        _probes([("bn", 0.10, 40), ("ta", 0.20, 40)]), priority=["bn", "ta"]
    )
    assert winner is None
    assert scores == {}


def test_empty_transcripts_are_discarded():
    winner, _ = score_probes(_probes([("bn", 0.99, 0), ("ta", 0.99, 0)]), priority=["bn", "ta"])
    assert winner is None


def test_no_results_returns_none():
    assert score_probes([]) == (None, {})


def test_tie_broken_by_candidate_priority():
    """Tamil transliterates anything at high confidence — 0.943 against Bangla's
    0.961 on the mixed clip. Within the margin, candidate order decides."""
    rows = [("bn", 0.96, 60), ("ta", 0.94, 60)]
    assert score_probes(_probes(rows), priority=["bn", "ta"])[0] == "bn"
    assert score_probes(_probes(rows), priority=["ta", "bn"])[0] == "ta"


def test_caller_hint_overrides_priority_on_a_tie():
    rows = [("bn", 0.96, 60), ("ta", 0.94, 60)]
    assert score_probes(_probes(rows), priority=["bn", "ta"], prefer="ta")[0] == "ta"


def test_hint_does_not_override_a_clear_winner():
    """A hint breaks ties; it must not override an unambiguous result."""
    winner, _ = score_probes(_probes(BANGLA_2), priority=list(DEFAULT_CANDIDATES), prefer="ar")
    assert winner == "bn"


def test_candidate_languages_default(monkeypatch):
    monkeypatch.delenv("LANGUAGE_CANDIDATES", raising=False)
    assert candidate_languages() == list(DEFAULT_CANDIDATES)


def test_candidate_languages_from_env(monkeypatch):
    monkeypatch.setenv("LANGUAGE_CANDIDATES", "bn, EN , bn-BD, klingon")
    # normalized, de-duplicated, unsupported dropped
    assert candidate_languages() == ["bn", "en"]


def test_candidate_languages_empty_env_falls_back(monkeypatch):
    monkeypatch.setenv("LANGUAGE_CANDIDATES", "klingon,zz")
    assert candidate_languages() == list(DEFAULT_CANDIDATES)


# --- STT mutation helpers ----------------------------------------------------


class _STT:
    """Captures update_options calls, like the _TTS fake in test_emotion.py."""

    def __init__(self, language="multi"):
        self._opts = SimpleNamespace(language=language)
        self.calls: list[dict] = []

    def update_options(self, **kw):
        self.calls.append(kw)
        if "language" in kw:
            self._opts.language = kw["language"]


def _session(stt, language="en", user_id=None):
    ud = SimpleNamespace(detected_language=language, user_id=user_id)
    sess = SimpleNamespace(stt=stt, tts=None, userdata=ud)
    sess.current_agent = SimpleNamespace(stt=None, tts=None)
    return sess


def test_apply_stt_language_names_out_of_set_language():
    stt = _STT("multi")
    assert apply_stt_language(_session(stt), "bn") == "bn"
    assert stt.calls == [{"language": "bn"}]


def test_apply_stt_language_keeps_multi_for_in_set_language():
    stt = _STT("multi")
    assert apply_stt_language(_session(stt), "es") == "multi"
    assert stt.calls == []  # already on multi — no websocket churn


def test_apply_stt_language_restores_multi_after_a_switch():
    stt = _STT("bn")
    assert apply_stt_language(_session(stt), "en") == "multi"
    assert stt.calls == [{"language": "multi"}]


def test_apply_stt_language_is_idempotent():
    stt = _STT("bn")
    apply_stt_language(_session(stt), "bn")
    assert stt.calls == []


def test_apply_stt_language_survives_a_broken_stt():
    class _Boom:
        _opts = SimpleNamespace(language="multi")

        def update_options(self, **kw):
            raise RuntimeError("websocket gone")

    assert apply_stt_language(_session(_Boom()), "bn") is None


def test_apply_stt_language_no_stt_is_a_noop():
    sess = SimpleNamespace(stt=None, tts=None, userdata=SimpleNamespace(detected_language="en"))
    sess.current_agent = SimpleNamespace(stt=None, tts=None)
    assert apply_stt_language(sess, "bn") is None


# --- pending-language application (the turn-boundary hook) -------------------


class _Detector:
    def __init__(self, pending):
        self._pending = pending
        self.settled = True

    def take_pending(self):
        lang, self._pending = self._pending, None
        return lang


def test_apply_pending_sets_userdata_and_stt():
    stt = _STT("multi")
    sess = _session(stt, language="en")
    sess._language_detector = _Detector("bn")

    assert apply_pending_stt_language(sess) == "bn"
    assert sess.userdata.detected_language == "bn"
    assert {"language": "bn"} in stt.calls


def test_apply_pending_is_consumed_once():
    stt = _STT("multi")
    sess = _session(stt)
    sess._language_detector = _Detector("bn")

    assert apply_pending_stt_language(sess) == "bn"
    assert apply_pending_stt_language(sess) is None  # already taken


def test_apply_pending_without_detector_is_a_noop():
    assert apply_pending_stt_language(_session(_STT())) is None


def test_apply_pending_with_nothing_detected_is_a_noop():
    sess = _session(_STT())
    sess._language_detector = _Detector(None)
    assert apply_pending_stt_language(sess) is None


# --- mid-call re-detection ----------------------------------------------------
#
# Real transcripts from a 2026-11-03 call: the caller opened in English, moved
# to Bangla, and `multi` wrote the Bangla as Devanagari — so the agent replied
# in Hindi for the rest of the call.

from agents import language as lang_mod  # noqa: E402
from agents.language import (  # noqa: E402
    LanguageDetector,
    script_mismatch,
    transcript_script,
)

GARBLED_BANGLA = "हम यह तो किसी से पूछते सुनाएं, किख हो रहा जाए ढकल."


@pytest.mark.parametrize(
    "text, expected",
    [
        (GARBLED_BANGLA, "devanagari"),
        ("আমি আজকে সত্তর হাজার টাকা পেয়েছি", "bengali"),
        ("So do you remember about the money I got?", "latin"),
        ("क्या आप मुझे कभी तक सुना सकती हो? For my mental well being", "devanagari"),
        ("ok", None),
        ("", None),
        (None, None),
    ],
)
def test_transcript_script(text, expected):
    assert transcript_script(text) == expected


@pytest.mark.parametrize(
    "text, language, expected",
    [
        (GARBLED_BANGLA, "en", True),   # the bug: Bangla came back as Hindi script
        (GARBLED_BANGLA, "bn", True),
        (GARBLED_BANGLA, "hi", False),  # a real Hindi speaker is left alone
        ("আমি ভালো আছি, তুমি কেমন আছো", "bn", False),
        ("আমি ভালো আছি, তুমি কেমন আছো", "en", True),
        ("I am doing fine today", "en", False),
        ("ok", "en", False),             # too short to judge
        ("こんにちは元気ですか", "ja", False),  # script we don't classify
        (GARBLED_BANGLA, None, False),   # unknown caller language
    ],
)
def test_script_mismatch(text, language, expected):
    assert script_mismatch(text, language) is expected


def _settled_detector(monkeypatch, winner="bn"):
    """A detector whose first race has run, with 3s of audio buffered."""
    import numpy as np

    calls = []

    async def fake_detect(samples, *, sample_rate, prefer):
        calls.append(prefer)
        return winner, {winner: 0.99}

    monkeypatch.setattr(lang_mod, "detect_language", fake_detect)
    det = LanguageDetector(prefer="en")
    det.feed_frame(np.zeros(16000 * 3, dtype=np.float32))
    det._done = True
    return det, calls


@pytest.mark.asyncio
async def test_reprobe_runs_without_the_stale_hint(monkeypatch):
    det, calls = _settled_detector(monkeypatch)
    assert det.request_reprobe("test") is True
    await det._task
    assert calls == [None]  # the "en" hint is what we doubt, so it is dropped
    assert det.take_pending() == "bn"


@pytest.mark.asyncio
async def test_reprobe_respects_cooldown(monkeypatch):
    det, _ = _settled_detector(monkeypatch)
    assert det.request_reprobe("first") is True
    await det._task
    assert det.request_reprobe("too soon") is False


@pytest.mark.asyncio
async def test_reprobe_is_capped_per_call(monkeypatch):
    monkeypatch.setattr(lang_mod, "REPROBE_COOLDOWN_S", 0.0)
    det, calls = _settled_detector(monkeypatch)
    for _ in range(det._max_reprobes):
        assert det.request_reprobe("again") is True
        await det._task
    assert det.request_reprobe("one too many") is False
    assert len(calls) == det._max_reprobes


@pytest.mark.asyncio
async def test_reprobe_waits_for_first_race(monkeypatch):
    det, _ = _settled_detector(monkeypatch)
    det._done = False
    assert det.request_reprobe("early") is False


def test_ring_keeps_filling_after_first_race(monkeypatch):
    import numpy as np

    det, _ = _settled_detector(monkeypatch)
    before = det._wpos
    det.feed_frame(np.ones(1600, dtype=np.float32))
    assert det._wpos != before


@pytest.mark.asyncio
async def test_turn_hook_requests_reprobe_on_script_mismatch(monkeypatch):
    det, calls = _settled_detector(monkeypatch)

    class Base:
        async def on_user_turn_completed(self, turn_ctx, new_message):
            return None

    class A(lang_mod.LanguageAwareMixin, Base):
        pass

    agent = A()
    agent.session = SimpleNamespace(
        _language_detector=det,
        userdata=SimpleNamespace(detected_language="en"),
        current_agent=SimpleNamespace(stt=None),
        stt=None,
    )
    await agent.on_user_turn_completed(None, SimpleNamespace(text_content=GARBLED_BANGLA))
    assert det._task is not None
    await det._task
    assert calls == [None]
