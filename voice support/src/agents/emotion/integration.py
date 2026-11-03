"""Glue between the emotion engine and the live agent session.

- emotion_enabled(): the master flag (EMOTION_AWARE, default OFF).
- EmotionAwareMixin: agents mix this in; its on_user_turn_completed reads the
  latest (background-computed) emotion and shapes THIS turn — injecting a
  free, rich LLM hint and nudging Cartesia speed/volume. Reads are instant
  (no inference on the reply path), so reply latency is unaffected.
- start_emotion(): builds the analyzer + launches the audio-feed task from the
  caller's mic track. Everything is best-effort and fail-open: if the model
  is missing, the rtc audio API differs, or anything throws, the session runs
  exactly as before (neutral).

All of this is inert unless EMOTION_AWARE is set, so production is untouched
until the flag is flipped.
"""

from __future__ import annotations

import asyncio
import logging
import os

from .analyzer import EmotionAnalyzer
from .policy import build_llm_hint
from .provider import EmotionProvider, SedProvider

logger = logging.getLogger("voice-support.emotion")

_SESSION_ATTR = "_emotion_analyzer"


def emotion_enabled() -> bool:
    return os.getenv("EMOTION_AWARE", "0").strip().lower() in ("1", "true", "yes")


def _new_provider() -> EmotionProvider:
    """The emotion provider — SED AudioSet event model (crying/laughter).
    Kept behind a factory so a future provider is a one-line swap."""
    return SedProvider()


def load_provider() -> "EmotionProvider | None":
    """Build the provider once (call from prewarm). Returns None when
    disabled. Loading here — not per call — avoids re-loading the model (and
    its memory) on every session."""
    if not emotion_enabled():
        return None
    provider = _new_provider()
    if not provider.ready:
        logger.warning(
            "EMOTION_AWARE is on but the model isn't ready — emotion stays "
            "neutral (check EMOTION_MODEL_PATH / EMOTION_MEL_FB)."
        )
    return provider


def build_analyzer(provider: "EmotionProvider | None" = None) -> EmotionAnalyzer | None:
    if not emotion_enabled():
        return None
    prov = provider or _new_provider()
    # SED event probabilities run low — default floor 0.2. Tune on real
    # crying/laughing clips via EMOTION_CONFIDENCE_FLOOR.
    try:
        floor = float(os.getenv("EMOTION_CONFIDENCE_FLOOR", "0.2"))
    except ValueError:
        floor = 0.2
    return EmotionAnalyzer(prov, sample_rate=prov.sample_rate, confidence_floor=floor)


def _frame_to_float32(frame):
    """Decode a LiveKit AudioFrame (int16 PCM) to mono float32.

    The AudioStream is created at the model's sample rate + mono, so no
    resampling is needed here — just int16 → float32 (and average channels
    defensively if more than one slips through)."""
    import numpy as np  # noqa: PLC0415

    data = np.frombuffer(frame.data, dtype=np.int16).astype(np.float32) / 32768.0
    ch = getattr(frame, "num_channels", 1) or 1
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data


async def _feed_loop(analyzer: EmotionAnalyzer, audio_stream) -> None:
    """Pump frames from a LiveKit AudioStream into the analyzer. Never raises."""
    try:
        async for ev in audio_stream:
            frame = getattr(ev, "frame", ev)
            try:
                analyzer.feed_frame(_frame_to_float32(frame))
                analyzer.maybe_schedule()
            except Exception as exc:  # noqa: BLE001
                logger.debug("emotion frame skipped: %s", exc)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("emotion audio feed stopped: %s", exc)


def start_emotion(session, ctx, participant) -> EmotionAnalyzer | None:
    """Wire emotion onto a started session. Returns the analyzer (or None).

    Safe to call unconditionally — no-ops when disabled and degrades to
    neutral on any error. The audio-acquisition path is the one piece that
    needs a live deploy to confirm against the installed rtc API."""
    if not emotion_enabled():
        return None
    try:
        # Reuse the worker-wide provider loaded in prewarm; fall back to a
        # fresh one only if prewarm didn't run (e.g. tests).
        shared = None
        proc = getattr(ctx, "proc", None)
        if proc is not None:
            shared = getattr(proc, "userdata", {}).get("emotion_provider")
        analyzer = build_analyzer(shared)
        if analyzer is None:
            return None

        from livekit import rtc  # noqa: PLC0415

        # Caller's mic, resampled server-side to the model's rate (mono) so no
        # manual resampling is needed (16k for SER, 32k for SED).
        audio_stream = rtc.AudioStream.from_participant(
            participant=participant,
            track_source=rtc.TrackSource.SOURCE_MICROPHONE,
            sample_rate=analyzer._sr,
            num_channels=1,
        )
        task = asyncio.ensure_future(_feed_loop(analyzer, audio_stream))

        setattr(session, _SESSION_ATTR, analyzer)

        async def _cleanup() -> None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            await analyzer.aclose()

        ctx.add_shutdown_callback(_cleanup)
        logger.info("emotion layer active (model ready=%s)",
                    getattr(analyzer._provider, "ready", False))
        return analyzer
    except Exception as exc:  # noqa: BLE001
        logger.warning("emotion layer failed to start — running neutral: %s", exc)
        return None


class EmotionAwareMixin:
    """Mix into an Agent before the base class. Shapes the current turn from
    the latest background emotion reading. Fail-open + flag-gated."""

    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:  # type: ignore[override]
        try:
            analyzer = getattr(self.session, _SESSION_ATTR, None)
            if analyzer is not None and not analyzer.tripped:
                analyzer.maybe_schedule()
                style = analyzer.current_style()
                # Hint every active turn (cheap, just turn context).
                if style.family != "neutral":
                    hint = build_llm_hint(style, analyzer.current_state())
                    if hint:
                        turn_ctx.add_message(role="developer", content=hint)
                # Reconfigure TTS ONLY when the family changes (incl. back to
                # neutral, which restores the baseline speed/volume). Calling
                # update_options every turn churns the TTS over long sessions.
                # A tone the agent set via set_voice_tone stays put on ordinary
                # (neutral) turns; a genuinely detected emotion still overrides
                # it (e.g. ease off cheer when the caller starts crying).
                manual = getattr(analyzer, "manual_override", False)
                changed = style.family != analyzer.last_applied_family
                if changed and (style.family != "neutral" or not manual):
                    # Use the EFFECTIVE TTS: Crisis/Mindfulness/Psychologist set
                    # their own agent-level TTS, so session.tts updates would be
                    # a no-op for them (only the Therapist uses session-level).
                    from ..tools import _effective_tts, voice_baseline  # local import avoids load cycle
                    tts = _effective_tts(self.session)
                    upd = getattr(tts, "update_options", None)
                    if callable(upd):
                        kwargs = {"speed": style.speed, "volume": style.volume}
                        # Neutral means "back to this agent's own pace", not a
                        # global 0.85 — the Psychologist is created at 1.0 and
                        # used to stay slowed for the rest of the call.
                        base = voice_baseline(tts)
                        if style.family == "neutral":
                            if base.get("speed") is not None:
                                kwargs["speed"] = base["speed"]
                            if base.get("volume") is not None:
                                kwargs["volume"] = base["volume"]
                        if style.cartesia_emotion:
                            kwargs["emotion"] = style.cartesia_emotion
                        upd(**kwargs)
                    analyzer.last_applied_family = style.family
                    if style.family != "neutral":
                        analyzer.manual_override = False  # real emotion cancels manual tone
        except Exception as exc:  # noqa: BLE001
            logger.debug("emotion turn hook skipped: %s", exc)
        await super().on_user_turn_completed(turn_ctx, new_message)
