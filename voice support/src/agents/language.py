"""Spoken-language resolution and automatic detection for the STT.

Why this module exists
----------------------
Deepgram nova-3 has two multilingual behaviours that are easy to conflate:

  language="multi"  one jointly-trained model over exactly 10 languages
                    (config.STT_MULTI_LANGUAGES). Auto-detects and
                    code-switches — but only among those 10.
  language="bn"     a separate monolingual build, reachable only by naming
                    the language.

Bengali is not in the `multi` set, and the model cannot emit Bengali script in
that mode, so Bangla audio is forced onto the nearest in-set language. Measured
on real speech: `multi` returns Devanagari nonsense at 0.73 confidence, while
`language=bn` returns the exact sentence at 0.994. 0.73 is high enough that
nothing downstream notices.

No provider auto-detects Bangla. Verified and rejected: Deepgram
`detect_language=true` (identifies Bangla as German/English, returns an EMPTY
transcript, and is refused outright by the streaming websocket), Deepgram Flux
(same 10 languages; `language_hint=bn` kills the connection), AssemblyAI
universal-streaming-multilingual (6 languages) and universal-3-5-pro (19, no
Bengali), ElevenLabs Scribe (retired from LiveKit Inference 2026-08-31), and
Cartesia STT (no auto-detect at all). Asking the conversation LLM is worse than
useless: fed the real Devanagari garble it answers "hi" every time, which would
lock the STT to Hindi permanently.

So detection is done here, by racing candidate languages against the same audio
and comparing scores. Deepgram's confidence IS comparable across languages when
the input is held constant.

Scoring
-------
Raw confidence alone picks the wrong answer on code-switched speech. Measured on
a Bangla-English clip: `en` scored 0.999 having transcribed only the 19-character
English tail and discarded the rest, while `bn` scored 0.961 having captured all
60 characters. So confidence is weighted by coverage:

    score = confidence * min(1.0, len(transcript) / best_len)

Two guards on top, because with a wide candidate set some languages will
transliterate anything at high confidence — Tamil scored 0.943 on that same
Bangla-English clip, only 0.018 behind the correct answer:

  * a confidence floor, to drop the noise (candidates that returned nothing, or
    near-zero confidence)
  * a margin defining how close counts as a tie. Scores within the margin of
    the leader are treated as indistinguishable and broken by candidate
    PRIORITY (the order of LANGUAGE_CANDIDATES), optionally overridden by a
    `prefer` hint from the caller's profile.

Priority-breaks-ties rather than refuse-to-switch: refusing looks safe but
silently leaves a Bangla caller on `multi`, which is the bug being fixed. A
deterministic order is both explainable and correct for a known deployment —
"bn" first for a Bangladeshi service. We only decline to switch when every
candidate is below the floor.

Everything here is fail-open: any error leaves the session on whatever language
it already had. Nothing in this module may raise into the voice pipeline.

Env
---
  LANGUAGE_AUTO_DETECT      1 (default) | 0 — master switch for the race
  LANGUAGE_CANDIDATES       comma-separated codes; default "bn,en,hi,ur,ar,ta"
  LANGUAGE_CONFIDENCE_FLOOR default 0.5
  LANGUAGE_MARGIN           default 0.05
  LANGUAGE_MAX_REPROBES     default 3 — mid-call re-detections allowed per call

Mid-call switches
-----------------
The first race settles the language from the caller's opening seconds. A caller
who starts in English and moves to Bangla later used to stay on `multi` for the
rest of the call, which writes Bangla as Devanagari garble — and the agent then
answered in Hindi. So after every caller turn the transcript's script is
compared with the script the caller's language is written in
(`transcript_script` / `script_mismatch`). A mismatch re-runs the race on the
latest audio, without the caller hint (the hint is the stale language), so
ties fall to candidate priority — Bangla first. Re-probes are capped per call
and spaced by a cooldown so a genuinely mixed-script caller can't churn the STT.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import unicodedata
import wave
from dataclasses import dataclass
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from config import (
    STT_MULTI_LANGUAGES,
    STT_PROVIDER_MODEL,
    STT_SUPPORTED_LANGUAGES,
)

logger = logging.getLogger("voice-support.language")

DEFAULT_CANDIDATES = ("bn", "en", "hi", "ur", "ar", "ta")
DEFAULT_CONFIDENCE_FLOOR = 0.5
DEFAULT_MARGIN = 0.05

# Sample rate we tap the caller's mic at. Deepgram is happy with 16 kHz mono and
# it keeps the probe payloads small.
PROBE_SAMPLE_RATE = 16000

# How much recent audio to probe. Long enough for language ID to be meaningful,
# short enough to stay cheap. Deepgram bills per minute, so ~5s x 6 candidates
# is well under a cent.
PROBE_WINDOW_S = 5.0

# Don't probe until we have at least this much speech — language ID on a
# fragment is unreliable, which is the documented weakness of every provider's
# auto-detect on short telephony utterances.
MIN_PROBE_S = 2.0

# Mid-call re-detection limits. See "Mid-call switches" above.
DEFAULT_MAX_REPROBES = 3
REPROBE_COOLDOWN_S = 15.0

# Fewer letters than this and the script of a turn says nothing ("ok", "হুম").
MIN_SCRIPT_LETTERS = 6


# ---------------------------------------------------------------------------
# Pure helpers (no I/O — unit-testable)
# ---------------------------------------------------------------------------


def normalize_language(code: str | None) -> str | None:
    """Lowercase a BCP-47 code and reduce it to its base subtag.

    "bn-BD" -> "bn", "EN-us" -> "en". Returns None when there is nothing
    usable. Region variants are dropped on purpose: nova-3 accepts every base
    code, while only some region variants exist (bn-IN does, bn-BD does not),
    so the base tag is the safe request.
    """
    if not code or not isinstance(code, str):
        return None
    base = code.strip().lower().split("-")[0]
    return base or None


def is_supported(code: str | None) -> bool:
    """True when nova-3 can serve this language explicitly."""
    return normalize_language(code) in STT_SUPPORTED_LANGUAGES


def resolve_stt_language(code: str | None) -> str:
    """The value to hand Deepgram's `language` for a desired spoken language.

    Returns "multi" for the 10 languages the multilingual model covers, so
    code-switching keeps working for them — this is the behaviour the original
    fix in tools.switch_language protects. Returns the explicit base code for
    anything else nova-3 supports (bn, ar, ta, ur, …). Falls back to "multi"
    for unknown codes rather than sending something the model will reject.
    """
    base = normalize_language(code)
    if base is None:
        return "multi"
    if base in STT_MULTI_LANGUAGES:
        return "multi"
    if base in STT_SUPPORTED_LANGUAGES:
        return base
    logger.warning("language %r is not supported by %s; staying on multi", code, STT_PROVIDER_MODEL)
    return "multi"


# Unicode blocks for the scripts the candidate languages are written in.
_SCRIPT_RANGES = (
    ("bengali", 0x0980, 0x09FF),
    ("devanagari", 0x0900, 0x097F),
    ("arabic", 0x0600, 0x06FF),
    ("tamil", 0x0B80, 0x0BFF),
)

# The script each language is normally transcribed in. Languages not listed
# (ja, zh, ru, …) are never flagged: we only judge scripts we can name.
LANGUAGE_SCRIPTS = {
    "bn": "bengali", "as": "bengali",
    "hi": "devanagari", "mr": "devanagari", "ne": "devanagari",
    "ar": "arabic", "ur": "arabic", "fa": "arabic",
    "ta": "tamil",
    "en": "latin", "es": "latin", "fr": "latin", "de": "latin", "it": "latin",
    "nl": "latin", "pt": "latin", "id": "latin", "ms": "latin", "tr": "latin",
}


def transcript_script(text: str | None) -> str | None:
    """The dominant script of a transcript, or None when there is too little.

    Counts letters and combining marks (Indic vowel signs are marks, and
    skipping them undercounts those scripts against Latin); digits,
    punctuation and spaces are ignored. Returns "latin", "bengali",
    "devanagari", "arabic", "tamil" or "other".
    """
    if not text:
        return None
    counts: dict[str, int] = {}
    for ch in text:
        if unicodedata.category(ch)[0] not in ("L", "M"):
            continue
        cp = ord(ch)
        if cp < 0x0250:
            name = "latin"
        else:
            name = next((n for n, lo, hi in _SCRIPT_RANGES if lo <= cp <= hi), "other")
        counts[name] = counts.get(name, 0) + 1
    if sum(counts.values()) < MIN_SCRIPT_LETTERS:
        return None
    return max(counts, key=counts.get)


def script_mismatch(text: str | None, language: str | None) -> bool:
    """True when `text` is written in a script `language` doesn't use.

    The signal that the STT is on the wrong language: Bangla heard by `multi`
    comes back in Devanagari while the caller's language is still "en" or "bn".
    False whenever either side is unknown — this only ever triggers a re-check,
    and a missed trigger just leaves things as they were.
    """
    expected = LANGUAGE_SCRIPTS.get(normalize_language(language) or "")
    actual = transcript_script(text)
    if expected is None or actual is None or actual == "other":
        return False
    return actual != expected


def candidate_languages() -> list[str]:
    """Candidate set for the detection race, from env or the default."""
    raw = os.getenv("LANGUAGE_CANDIDATES", "").strip()
    codes = [c.strip() for c in raw.split(",")] if raw else list(DEFAULT_CANDIDATES)
    out: list[str] = []
    for c in codes:
        base = normalize_language(c)
        if base and base in STT_SUPPORTED_LANGUAGES and base not in out:
            out.append(base)
    return out or list(DEFAULT_CANDIDATES)


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


@dataclass(frozen=True)
class ProbeResult:
    """One candidate language's transcription of the probe audio."""

    language: str
    confidence: float
    transcript: str

    @property
    def length(self) -> int:
        return len(self.transcript.strip())


def score_probes(
    results: list[ProbeResult],
    *,
    floor: float | None = None,
    margin: float | None = None,
    priority: list[str] | None = None,
    prefer: str | None = None,
) -> tuple[str | None, dict[str, float]]:
    """Pick the winning language, or None when there is nothing usable.

    Returns (winner_or_None, scores_by_language).

    Confidence is weighted by coverage so a candidate that transcribed only a
    fragment at high confidence cannot beat one that captured the whole
    utterance — the failure measured on code-switched Bangla-English audio,
    where `en` scored 0.999 on 19 characters against `bn` at 0.961 on 60.

    Candidates scoring within `margin` of the leader are treated as a tie and
    resolved by `prefer` first, then by `priority` order. None is returned only
    when no candidate clears the confidence floor.
    """
    floor = DEFAULT_CONFIDENCE_FLOOR if floor is None else floor
    margin = DEFAULT_MARGIN if margin is None else margin
    priority = priority or candidate_languages()

    usable = [r for r in results if r.confidence >= floor and r.length > 0]
    if not usable:
        return None, {}

    best_len = max(r.length for r in usable)
    scores = {
        r.language: r.confidence * min(1.0, r.length / best_len) for r in usable
    }

    top_score = max(scores.values())
    tied = [lang for lang, sc in scores.items() if top_score - sc < margin]

    if len(tied) == 1:
        return tied[0], scores

    prefer_base = normalize_language(prefer)
    if prefer_base and prefer_base in tied:
        logger.info(
            "language detection tie %s resolved to %r by caller hint", tied, prefer_base
        )
        return prefer_base, scores

    def rank(lang: str) -> int:
        try:
            return priority.index(lang)
        except ValueError:
            return len(priority)

    winner = min(tied, key=lambda lang: (rank(lang), -scores[lang]))
    logger.info(
        "language detection tie %s resolved to %r by candidate priority", tied, winner
    )
    return winner, scores


def pcm_to_wav(samples, sample_rate: int = PROBE_SAMPLE_RATE) -> bytes:
    """Wrap mono float32 (or int16) PCM in a WAV container for the batch API."""
    import numpy as np  # noqa: PLC0415

    arr = np.asarray(samples)
    if arr.dtype != np.int16:
        arr = np.clip(arr, -1.0, 1.0)
        arr = (arr * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(arr.tobytes())
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Deepgram batch probe
# ---------------------------------------------------------------------------


def _probe_once(wav: bytes, language: str, api_key: str, timeout: float = 12.0) -> ProbeResult:
    """Transcribe `wav` as one candidate language. Never raises."""
    qs = urlencode({"model": STT_PROVIDER_MODEL, "language": language, "punctuate": "true"})
    req = Request(
        f"https://api.deepgram.com/v1/listen?{qs}",
        data=wav,
        headers={"Authorization": f"Token {api_key}", "Content-Type": "audio/wav"},
    )
    try:
        with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed Deepgram host, operator key
            import json  # noqa: PLC0415

            data = json.load(resp)
        alt = data["results"]["channels"][0]["alternatives"][0]
        return ProbeResult(
            language=language,
            confidence=float(alt.get("confidence") or 0.0),
            transcript=(alt.get("transcript") or ""),
        )
    except (URLError, KeyError, IndexError, ValueError, TypeError) as exc:
        logger.debug("language probe failed (%s): %s", language, exc)
        return ProbeResult(language=language, confidence=0.0, transcript="")


async def detect_language(
    samples, *, sample_rate: int = PROBE_SAMPLE_RATE, prefer: str | None = None
) -> tuple[str | None, dict[str, float]]:
    """Race the candidate languages against `samples`. Never raises.

    Returns (winner_or_None, scores). None means "keep the current language" —
    either the probes failed or the outcome was too close to call.
    """
    api_key = os.getenv("DEEPGRAM_API_KEY")
    if not api_key:
        return None, {}

    candidates = candidate_languages()
    if not candidates:
        return None, {}

    try:
        wav = await asyncio.to_thread(pcm_to_wav, samples, sample_rate)
    except Exception as exc:  # noqa: BLE001
        logger.debug("language probe encoding failed: %s", exc)
        return None, {}

    results = await asyncio.gather(
        *[asyncio.to_thread(_probe_once, wav, lang, api_key) for lang in candidates],
        return_exceptions=False,
    )
    winner, scores = score_probes(
        list(results),
        floor=_env_float("LANGUAGE_CONFIDENCE_FLOOR", DEFAULT_CONFIDENCE_FLOOR),
        margin=_env_float("LANGUAGE_MARGIN", DEFAULT_MARGIN),
        priority=candidates,
        prefer=prefer,
    )
    logger.info(
        "language detection: winner=%s scores=%s",
        winner, {k: round(v, 3) for k, v in sorted(scores.items(), key=lambda kv: -kv[1])},
    )
    return winner, scores


# ---------------------------------------------------------------------------
# Live detector: audio tap + one-shot race
# ---------------------------------------------------------------------------


def auto_detect_enabled() -> bool:
    return os.getenv("LANGUAGE_AUTO_DETECT", "1").strip().lower() in ("1", "true", "yes")


class LanguageDetector:
    """Buffers the caller's audio and resolves the spoken language once.

    Ring-buffer mechanics mirror agents/emotion/analyzer.py: a pre-allocated
    numpy buffer written in O(frame) with no per-frame allocation, copied in
    order only at probe time.

    The detected language is published as `pending_language` rather than being
    applied here. Deepgram's update_options() reconnects the websocket, so the
    switch has to land on a turn boundary — applying it mid-utterance can drop
    the caller's audio. tools.apply_pending_stt_language() does that.
    """

    def __init__(self, *, sample_rate: int = PROBE_SAMPLE_RATE, prefer: str | None = None) -> None:
        self._sr = sample_rate
        self._prefer = prefer
        self._window = int(sample_rate * PROBE_WINDOW_S)
        self._ring = None
        self._wpos = 0
        self._count = 0
        self._task: asyncio.Task | None = None
        self._done = False
        self._reprobes = 0
        self._max_reprobes = max(0, int(_env_float("LANGUAGE_MAX_REPROBES", DEFAULT_MAX_REPROBES)))
        self._last_run_at = 0.0
        self.pending_language: str | None = None
        self.scores: dict[str, float] = {}

    # ----- audio in --------------------------------------------------------
    def feed_frame(self, samples) -> None:
        """Write mono float32 samples into the ring. Cheap; never raises."""
        # Keep the ring fresh while a mid-call re-check is still possible.
        if self._done and self._reprobes >= self._max_reprobes:
            return
        try:
            import numpy as np  # noqa: PLC0415

            arr = np.asarray(samples, dtype=np.float32).reshape(-1)
            n = arr.shape[0]
            if n == 0:
                return
            if self._ring is None:
                self._ring = np.zeros(self._window, dtype=np.float32)
            if n >= self._window:
                self._ring[:] = arr[-self._window:]
                self._wpos = 0
                self._count = self._window
                return
            end = self._wpos + n
            if end <= self._window:
                self._ring[self._wpos:end] = arr
            else:
                k = self._window - self._wpos
                self._ring[self._wpos:] = arr[:k]
                self._ring[: n - k] = arr[k:]
            self._wpos = end % self._window
            self._count = min(self._window, self._count + n)
        except Exception as exc:  # noqa: BLE001
            logger.debug("language feed_frame dropped: %s", exc)

    def _ordered_tail(self):
        import numpy as np  # noqa: PLC0415

        if self._count < self._window:
            return self._ring[: self._count].copy()
        return np.concatenate([self._ring[self._wpos:], self._ring[: self._wpos]])

    # ----- scheduling ------------------------------------------------------
    @property
    def settled(self) -> bool:
        """True once detection has run (successfully or not)."""
        return self._done

    def maybe_schedule(self) -> None:
        """Kick the one-shot race if enough audio has accumulated.

        Single-flight and idempotent — safe to call from every turn hook.
        """
        if self._done or self._ring is None:
            return
        if self._task is not None and not self._task.done():
            return
        if self._count < int(self._sr * MIN_PROBE_S):
            return
        self._task = asyncio.ensure_future(self._run())

    def request_reprobe(self, reason: str = "") -> bool:
        """Re-run the race on the latest audio after detection has settled.

        Called when a caller turn's script doesn't match their language. Runs
        without the caller hint, since the hint is the language we now doubt.
        Capped per call and spaced by a cooldown. Returns True if scheduled.
        """
        try:
            if not self._done or self._ring is None:
                return False  # first race hasn't run yet; it will cover this
            if self._task is not None and not self._task.done():
                return False
            if self._reprobes >= self._max_reprobes:
                return False
            loop = asyncio.get_running_loop()
            if loop.time() - self._last_run_at < REPROBE_COOLDOWN_S:
                return False
            if self._count < int(self._sr * MIN_PROBE_S):
                return False
            self._reprobes += 1
            logger.info(
                "language re-check %d/%d scheduled: %s",
                self._reprobes, self._max_reprobes, reason,
            )
            self._task = asyncio.ensure_future(self._run(prefer=None))
            return True
        except Exception as exc:  # noqa: BLE001
            logger.debug("language re-check skipped: %s", exc)
            return False

    async def _run(self, prefer: str | None | object = ...) -> None:
        if prefer is ...:
            prefer = self._prefer
        try:
            self._last_run_at = asyncio.get_running_loop().time()
            tail = self._ordered_tail()
            winner, scores = await detect_language(tail, sample_rate=self._sr, prefer=prefer)
            self.scores = scores
            if winner:
                self.pending_language = winner
                self._done = True  # one confident answer per call is enough
            elif scores:
                # Probes worked but were too close to call. Don't retry forever.
                self._done = True
        except Exception as exc:  # noqa: BLE001
            logger.debug("language detection run failed: %s", exc)
            self._done = True

    def take_pending(self) -> str | None:
        """Return-and-clear the detected language, if any."""
        lang, self.pending_language = self.pending_language, None
        return lang

    async def aclose(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass


class LanguageAwareMixin:
    """Applies a detected language change on a turn boundary.

    Mix into an Agent before the base class. `on_user_turn_completed` fires
    after the caller stops speaking and before the reply is generated, which is
    the safe moment to reconnect the STT websocket — Deepgram's update_options()
    triggers a reconnect, and doing that mid-utterance can drop audio.

    Also nudges the detector, so the race runs as soon as enough audio has
    accumulated without needing its own timer. Fail-open: any error leaves the
    session on its current language.
    """

    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:  # type: ignore[override]
        try:
            from .tools import apply_pending_stt_language  # noqa: PLC0415

            apply_pending_stt_language(self.session)
            detector = getattr(self.session, "_language_detector", None)
            if detector is not None and not detector.settled:
                detector.maybe_schedule()
            elif detector is not None:
                text = getattr(new_message, "text_content", None)
                userdata = getattr(self.session, "userdata", None)
                language = getattr(userdata, "detected_language", None)
                if script_mismatch(text, language):
                    detector.request_reprobe(
                        f"{transcript_script(text)} transcript for caller language {language!r}"
                    )
        except Exception as exc:  # noqa: BLE001
            logger.debug("language turn hook skipped: %s", exc)
        await super().on_user_turn_completed(turn_ctx, new_message)


def start_language_detection(session, ctx, participant, *, prefer: str | None = None):
    """Attach the detector to a live session. Returns it, or None.

    Mirrors agents.emotion.integration.start_emotion: acquire the caller's mic
    stream, pump it into a ring buffer on a background task, and register a
    shutdown callback. Safe to call unconditionally — no-ops when disabled and
    degrades to "keep the current language" on any error.
    """
    if not auto_detect_enabled():
        return None
    try:
        detector = LanguageDetector(prefer=prefer)

        from livekit import rtc  # noqa: PLC0415

        audio_stream = rtc.AudioStream.from_participant(
            participant=participant,
            track_source=rtc.TrackSource.SOURCE_MICROPHONE,
            sample_rate=PROBE_SAMPLE_RATE,
            num_channels=1,
        )

        async def _feed() -> None:
            try:
                async for ev in audio_stream:
                    frame = getattr(ev, "frame", ev)
                    try:
                        import numpy as np  # noqa: PLC0415

                        data = np.frombuffer(frame.data, dtype=np.int16).astype(np.float32) / 32768.0
                        ch = getattr(frame, "num_channels", 1) or 1
                        if ch > 1:
                            data = data.reshape(-1, ch).mean(axis=1)
                        detector.feed_frame(data)
                    except Exception as exc:  # noqa: BLE001
                        logger.debug("language frame skipped: %s", exc)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.warning("language audio feed stopped: %s", exc)

        task = asyncio.ensure_future(_feed())
        setattr(session, "_language_detector", detector)

        async def _cleanup() -> None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            await detector.aclose()

        ctx.add_shutdown_callback(_cleanup)
        logger.info(
            "language auto-detection active (candidates=%s, hint=%s)",
            candidate_languages(), prefer,
        )
        return detector
    except Exception as exc:  # noqa: BLE001
        logger.warning("language detection failed to start: %s", exc)
        return None
