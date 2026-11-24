import json
import logging
import time
from datetime import timedelta

from livekit.agents import (
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    TurnHandlingOptions,
    cli,
    room_io,
)
from livekit.plugins import ai_coustics, cartesia, deepgram, silero
from livekit.plugins.turn_detector.multilingual import MultilingualModel

import storage
from agents import TherapistAgent
from agents.hydration import build_initial_chat_ctx, hydrate_userdata, identify_caller
from agents.persistence import persist_session_end
from config import (
    SessionUserData,
    STT_PROVIDER_MODEL,
    TTS_PROVIDER_MODEL,
    TTS_VOICE_THERAPIST,
    build_llm,
    is_realtime_llm,
    load_environment,
)

load_environment()

logger = logging.getLogger("voice-support")

# Bounds for the lk.chat text-input channel (defense against abuse of a
# direct LLM input path).
_MAX_CHAT_PACKET_BYTES = 16 * 1024
_MAX_CHAT_TEXT_CHARS = 2000

server = AgentServer()


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()
    # Load the emotion model once per worker process (not per call) so its
    # memory isn't paid repeatedly. No-op when EMOTION_AWARE is off.
    from agents.emotion import load_provider
    proc.userdata["emotion_provider"] = load_provider()


server.setup_fnc = prewarm


def _apply_caller_timezone(userdata, raw) -> None:
    """Take the browser's IANA timezone (user_tz attribute) if it is valid.

    Used to tell the agent the caller's local date/time and to render past
    session times locally. Browser-supplied, so validated against tzdata and
    length-capped; anything unusable is ignored and UTC stays the fallback.
    """
    try:
        name = (raw or "").strip()
        if not name or len(name) > 64:
            return
        from zoneinfo import ZoneInfo

        ZoneInfo(name)
        if name != userdata.caller_timezone:
            userdata.caller_timezone = name
            logger.info("caller timezone via attributes: %s", name)
    except Exception:  # noqa: BLE001 - invalid names are simply ignored
        pass


async def _on_session_end(ctx: JobContext) -> None:
    """Flush the call's in-memory state to Supabase and emit a session log.

    Runs after the voice pipeline closes; `session.history` is finalized at
    this point. Bounded by `session_end_timeout` (default 5 min) on the
    rtc_session decorator. All persistence is best-effort — never raises."""
    report = None
    try:
        report = ctx.make_session_report()
    except Exception as exc:  # noqa: BLE001
        logger.warning("make_session_report failed: %s", exc)

    # The framework attaches the active AgentSession to the JobContext when
    # session.start() runs. We use it to recover userdata at session end.
    session = getattr(ctx, "_primary_agent_session", None)
    userdata = getattr(session, "userdata", None) if session is not None else None

    duration_seconds: int | None = None
    chat_ctx = None
    if report is not None:
        d = getattr(report, "duration", None)
        if isinstance(d, timedelta):
            duration_seconds = int(d.total_seconds())
        elif isinstance(d, (int, float)):
            duration_seconds = int(d)
        chat_ctx = getattr(report, "chat_history", None)

    # Fallback: compute from the wall-clock timestamp recorded at session start.
    if duration_seconds is None:
        started_at = getattr(userdata, "session_started_at", None)
        if started_at is not None:
            duration_seconds = max(0, int(time.time() - started_at))

    logger.info(
        "session ended",
        extra={
            "room": ctx.room.name,
            "duration_s": duration_seconds,
            "user_id": getattr(userdata, "user_id", None),
            "agents_traversed": getattr(userdata, "agents_traversed", None),
            "safety_plan_recorded": bool(getattr(userdata, "safety_plan", None)),
        },
    )

    if userdata is None:
        return

    await persist_session_end(
        userdata=userdata,
        chat_ctx=chat_ctx,
        duration_seconds=duration_seconds,
        end_reason="completed",
    )


@server.rtc_session(
    agent_name="voice-support",
    on_session_end=_on_session_end,
)
async def voice_support(ctx: JobContext) -> None:
    ctx.log_context_fields = {
        "room": ctx.room.name,
        "agent": "voice-support",
    }

    # ------------------------------------------------------------------
    # Connect to the room first (explicit, so we can identify the caller
    # before the first agent's on_enter fires).
    # ------------------------------------------------------------------
    await ctx.connect()

    # Wait for the caller to join. wait_for_participant returns the linked
    # participant whether they joined before or after we did.
    try:
        participant = await ctx.wait_for_participant()
    except Exception as exc:  # noqa: BLE001
        # Defensive: never block agent boot on participant timing.
        logger.warning("wait_for_participant failed: %s", exc)
        participant = None

    # ------------------------------------------------------------------
    # Identify caller and hydrate from Supabase (no-op when storage off).
    # ------------------------------------------------------------------
    user_id = identify_caller(participant)
    userdata = await hydrate_userdata(user_id=user_id)

    # Attach the caller's participant so location-aware tools can read the
    # live browser geolocation shared via participant attributes. Also
    # snapshot any coordinates already present at join time.
    userdata.caller_participant = participant
    try:
        attrs = getattr(participant, "attributes", None) or {}
        lat, lng = attrs.get("user_lat"), attrs.get("user_lng")
        if lat is not None and lng is not None:
            userdata.caller_lat = float(lat)
            userdata.caller_lng = float(lng)
        logger.info(
            "caller geolocation at join: lat=%s lng=%s (attrs keys=%s)",
            lat, lng, list(attrs.keys()),
        )
    except (TypeError, ValueError):
        pass

    # Browser-declared language. This is the only signal available for a
    # FIRST-TIME caller — they have no profile row yet, so hydration cannot
    # supply one. Takes precedence over the hydrated profile value because it
    # reflects what the caller picked for this call.
    try:
        from agents.language import is_supported, normalize_language

        declared = normalize_language((getattr(participant, "attributes", None) or {}).get("user_lang"))
        if declared and is_supported(declared):
            userdata.detected_language = declared
            logger.info("caller declared language via attributes: %s", declared)
    except Exception as exc:  # noqa: BLE001
        logger.debug("reading user_lang attribute failed: %s", exc)

    _apply_caller_timezone(userdata, (getattr(participant, "attributes", None) or {}).get("user_tz"))

    # The read above usually loses a race: the browser calls setAttributes()
    # only after room.connect() resolves, while we read attributes the moment
    # wait_for_participant() returns. So also listen for the late arrival and
    # apply it — before session.start() it just seeds userdata (the STT is
    # built from it below); afterwards it retunes the live STT and TTS.
    _session_ref: list = []

    @ctx.room.on("participant_attributes_changed")
    def _on_attributes_changed(changed: dict, part) -> None:
        try:
            if getattr(part, "identity", None) != getattr(participant, "identity", None):
                return
            if "user_tz" in (changed or {}):
                _apply_caller_timezone(userdata, changed.get("user_tz"))
            if "user_lang" not in (changed or {}):
                return
            from agents.language import is_supported, normalize_language

            declared = normalize_language(changed.get("user_lang"))
            if not declared or not is_supported(declared):
                return
            if declared == userdata.detected_language:
                return
            userdata.detected_language = declared
            logger.info("caller language arrived via attributes: %s", declared)
            if _session_ref:
                from agents.tools import apply_session_language

                apply_session_language(_session_ref[0])
        except Exception as exc:  # noqa: BLE001
            logger.debug("participant_attributes_changed handler failed: %s", exc)

    if user_id and userdata.user_id:
        logger.info(
            "hydrated returning caller",
            extra={
                "user_id": user_id,
                "has_formulation": userdata.case_formulation is not None,
                "name_known": userdata.caller_name is not None,
                "language": userdata.detected_language,
            },
        )
    else:
        logger.info(
            "anonymous session (no user_id or no profile)",
            extra={"identity": getattr(participant, "identity", None)},
        )

    # Create a sessions row so subsequent message inserts have a session_id
    # to reference. No-op when storage disabled.
    if userdata.user_id:
        session_row = await storage.create_session(
            user_id=userdata.user_id,
            livekit_room_name=ctx.room.name,
            livekit_job_id=getattr(getattr(ctx, "job", None), "id", None),
            detected_language=userdata.detected_language,
        )
        if session_row is not None:
            userdata.session_id = session_row.id

    # ------------------------------------------------------------------
    # Build the AgentSession with the hydrated userdata.
    # ------------------------------------------------------------------
    llm = build_llm()
    realtime = is_realtime_llm()

    session_kwargs: dict = {
        "vad": ctx.proc.userdata["vad"],
        "llm": llm,
        "turn_handling": TurnHandlingOptions(
            turn_detection=MultilingualModel(),
        ),
        "userdata": userdata,
        "max_tool_steps": 20,
    }
    if not realtime:
        # Direct provider plugins — bypasses LiveKit Inference quota.
        # Open the STT in the language we already know the caller speaks.
        # resolve_stt_language returns "multi" for the 10 languages Deepgram's
        # multilingual model covers (so they keep code-switching) and an
        # explicit code for everything else — Bangla, Arabic, Tamil, Urdu and
        # ~55 more, which `multi` cannot transcribe at all. When we know
        # nothing this resolves to "multi" and the background detector below
        # settles it from the caller's first couple of seconds of speech.
        from agents.language import resolve_stt_language

        stt_language = resolve_stt_language(userdata.detected_language)
        logger.info(
            "STT opening with language=%r (caller language=%r)",
            stt_language, userdata.detected_language,
        )
        session_kwargs["stt"] = deepgram.STT(
            model=STT_PROVIDER_MODEL,
            language=stt_language,
        )
        session_kwargs["tts"] = cartesia.TTS(
            model=TTS_PROVIDER_MODEL,
            voice=TTS_VOICE_THERAPIST,
            language="en",
            speed=1.0,
            # Sonic-3 emotion is a single word from Cartesia's vocab (calm,
            # content, sad, …). The old "positivity:low" style is Sonic-1/2
            # and is silently ignored by Sonic-3 — which flattened the voice.
            # Warm "content" baseline; the emotion layer shifts it per turn.
            emotion=["content"],
            # Off: word timestamps only cover en/de/es/fr on sonic, and we run
            # multilingual — leaving them on breaks the transcription sync.
            word_timestamps=False,
        )

    session = AgentSession[SessionUserData](**session_kwargs)
    _session_ref.append(session)

    # Pure-logging latency observability (per-turn e2e + session summary).
    # No behavior change; gated by LATENCY_METRICS env (default on).
    from observability import attach_latency_metrics
    attach_latency_metrics(session, ctx)

    # Text-chat channel. Strictly validated: packets must come from the
    # caller we identified at session start, be well-formed JSON of the
    # expected shape, and fit a length cap — anything else is dropped.
    # This is a direct input path into the LLM, so no lenient fallbacks.
    expected_identity = getattr(participant, "identity", None)

    @ctx.room.on("data_received")
    def on_data_received(data_packet):
        if data_packet.topic != "lk.chat":
            return
        sender = getattr(data_packet.participant, "identity", None)
        if not expected_identity or sender != expected_identity:
            logger.warning(
                "dropping lk.chat packet from unexpected sender",
                extra={"sender": sender},
            )
            return
        if len(data_packet.data) > _MAX_CHAT_PACKET_BYTES:
            logger.warning("dropping oversized lk.chat packet")
            return
        try:
            payload = json.loads(data_packet.data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            logger.warning("dropping malformed lk.chat packet")
            return
        if not isinstance(payload, dict) or payload.get("type") != "user_text":
            return
        text = payload.get("text")
        if not isinstance(text, str):
            return
        text = text.strip()
        if not text or len(text) > _MAX_CHAT_TEXT_CHARS:
            return
        # Typed turns skip on_user_turn_completed, where spoken turns get the
        # crisis safety check, so start it here. It runs in parallel with the
        # reply and interrupts it if the message is a warning sign.
        from agents.safety_check import check_typed_turn  # noqa: PLC0415

        try:
            check_typed_turn(session, text)
        except Exception as exc:  # noqa: BLE001
            logger.warning("text safety check failed to start: %s", exc)
        session.generate_reply(user_input=text)
    # ------------------------------------------------------------------
    # Build the Therapist agent. For a returning caller, we seed its
    # chat_ctx with a system message containing the case formulation +
    # recent-session summary so its on_enter can personalize the greeting.
    # ------------------------------------------------------------------
    initial_chat_ctx = build_initial_chat_ctx(userdata)
    therapist = TherapistAgent(chat_ctx=initial_chat_ctx)

    userdata.session_started_at = time.time()

    await session.start(
        room=ctx.room,
        agent=therapist,
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(
                noise_cancellation=ai_coustics.audio_enhancement(
                    model=ai_coustics.EnhancerModel.SPARROW_S,
                ),
            ),
            # Disable TTS word-level transcription sync. Cartesia word_timestamps
            # only support en/de/es/fr on sonic models; with Sonic-3 + multilingual
            # (e.g. Bangla) the aligned-transcript synchronizer crashes
            # (`assert _start_wall_time is not None`), which stalls the opening
            # greeting ~30s and later drops user speech ("speech scheduling
            # paused"). Transcription is still forwarded, just not word-synced.
            text_output=room_io.TextOutputOptions(sync_transcription=False),
        ),
        # Kensho never records calls. Without this, LiveKit falls back to the
        # project's Agent observability setting and, if someone turns that on
        # in the dashboard, uploads call audio, transcripts, traces and logs
        # to LiveKit Cloud. Pinning it off keeps that a code decision.
        record=False,
    )

    # Emotion-aware layer. No-op unless EMOTION_AWARE is set; fail-open so a
    # missing model or rtc-API mismatch never disrupts the session. Runs off
    # the reply critical path (background inference; agents read the latest).
    from agents.emotion import start_emotion
    start_emotion(session, ctx, participant)

    # Automatic spoken-language detection. Races candidate languages against a
    # few seconds of the caller's real speech and hands the winner to the STT
    # on the next turn boundary. Needed because no provider auto-detects
    # Bangla: Deepgram's own detect_language returns an EMPTY transcript for it
    # and is refused by the streaming API outright. Runs off the reply critical
    # path and fails open. See src/agents/language.py.
    from agents.language import start_language_detection

    start_language_detection(
        session, ctx, participant, prefer=userdata.detected_language
    )


if __name__ == "__main__":
    cli.run_app(server)
