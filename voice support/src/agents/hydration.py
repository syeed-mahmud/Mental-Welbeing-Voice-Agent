"""Session-start hydration: identify the caller and populate SessionUserData
from Supabase before the first agent's on_enter runs.

This module is *only* used by the entrypoint in src/agent.py. Agents
themselves should never call into Supabase during a turn — they read from
session.userdata which was prepared here.

Identification strategy
-----------------------
The token-mint service (src/api.py) verifies the caller's Supabase JWT and
mints a LiveKit token with participant.identity = the caller's
auth.users.id (UUID). That server-asserted identity is the ONLY source of
user_id we trust. participant.metadata is settable by the client and must
never be used to resolve identity — honoring it would let a participant
with a non-UUID identity (e.g. a future SIP/telephony flow) point the
agent at another user's clinical data.

For the LiveKit Agent Console (browser-based dev testing), the identity is
something like "<local-participant>" and there's no real user. In that case
identification returns None and the agent runs in anonymous mode — fully
functional, just no persistence.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from livekit.agents import ChatContext

if TYPE_CHECKING:
    from livekit.rtc import RemoteParticipant

import storage
from config import ScreenerSnapshot, SessionUserData
from sanitize import sanitize_untrusted_text, wrap_untrusted_block

logger = logging.getLogger("voice-support.hydration")

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def identify_caller(participant: "RemoteParticipant | None") -> str | None:
    """Extract the Supabase user_id from a LiveKit participant.

    Only participant.identity is consulted — it is embedded in the access
    token by the mint service after JWT verification, so the client cannot
    forge it. participant.metadata is client-settable and deliberately
    ignored.

    Returns None if the caller can't be identified (anonymous test,
    no real user behind the call). The agent must handle that case.
    """
    if participant is None:
        return None

    if participant.identity and _UUID_RE.match(participant.identity.strip()):
        return participant.identity.strip()

    return None


def _caller_tz(name: str | None):
    """ZoneInfo for the caller's IANA timezone, or UTC when unknown/invalid."""
    if name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return timezone.utc


def _parse_ts(value) -> datetime | None:
    """ISO timestamp (as Supabase returns it) -> aware datetime, or None."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not value or not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _clock(dt: datetime) -> str:
    return dt.strftime("%-I:%M %p")


def _ago(then: datetime, now: datetime) -> str:
    """Plain-English distance from `then` to `now`: "about 1 hour ago"."""
    secs = (now - then).total_seconds()
    if secs < 120:
        return "just now"
    mins = int(secs // 60)
    if mins < 60:
        return f"{mins} minutes ago"
    hours = int(round(secs / 3600))
    if hours < 24:
        return "about 1 hour ago" if hours == 1 else f"about {hours} hours ago"
    days = int(secs // 86400)
    if days < 14:
        return "1 day ago" if days == 1 else f"{days} days ago"
    weeks = days // 7
    if days < 60:
        return f"{weeks} weeks ago"
    months = days // 30
    return f"about {months} months ago"


def _when(then: datetime, now: datetime) -> str:
    """Caller-local label for a past moment: "today, 7:25 PM" / "Mon 27 Oct, 7:25 PM"."""
    day_gap = (now.date() - then.date()).days
    if day_gap == 0:
        return f"today, {_clock(then)}"
    if day_gap == 1:
        return f"yesterday, {_clock(then)}"
    fmt = "%a %-d %b" if then.year == now.year else "%a %-d %b %Y"
    return f"{then.strftime(fmt)}, {_clock(then)}"


def _format_now(now: datetime, tz_name: str | None) -> str:
    label = tz_name if tz_name and tz_name != "UTC" else "UTC — caller timezone unknown"
    return now.strftime("%A %-d %B %Y, ") + _clock(now) + f" ({label})"


def _format_sessions_summary(
    sessions: list,
    *,
    now: datetime | None = None,
    tz_name: str | None = None,
) -> str | None:
    """Compact description of the caller's recent sessions, with real timing.

    The date arithmetic is done here, in code, and handed to the agent as plain
    sentences ("their last call ended about 1 hour ago"). Given only raw UTC
    timestamps and no current time, the model guessed "the last few days" for
    a call that had ended an hour earlier. Empty list -> None.
    """
    if not sessions:
        return None

    tz = _caller_tz(tz_name)
    now = (now or datetime.now(timezone.utc)).astimezone(tz)

    parts: list[str] = []
    for s in sessions:
        agents = ", ".join(s.agents_traversed) if s.agents_traversed else "therapist"
        # top_concern is LLM-extracted from the caller's transcript — untrusted.
        concern = (
            sanitize_untrusted_text(s.top_concern, max_len=160, single_line=True)
            or "no specific concern noted"
        )
        started = _parse_ts(s.started_at)
        if started is not None:
            started = started.astimezone(tz)
            when = f"{_when(started, now)} ({_ago(started, now)})"
        else:
            when = "unknown time"
        parts.append(f"  • {when}: {agents}; {concern}")

    lines = [f"Right now it is {_format_now(now, tz_name)} for the caller."]
    last = sessions[0]
    last_end = _parse_ts(last.ended_at) or _parse_ts(last.started_at)
    if last_end is not None:
        last_end = last_end.astimezone(tz)
        lines.append(
            f"Their last call ended {_ago(last_end, now)} ({_when(last_end, now)}). "
            "Refer to past conversations with this timing — never guess how long it has been."
        )
    lines.append(f"Recent sessions ({len(sessions)} most recent, newest first):")
    return "\n".join(lines) + "\n" + "\n".join(parts)


async def hydrate_userdata(
    *,
    user_id: str | None,
    initial: SessionUserData | None = None,
) -> SessionUserData:
    """Build a SessionUserData populated from Supabase if the user is known.

    Always returns a valid SessionUserData; if user_id is None or storage is
    disabled, returns one with the defaults (anonymous mode). Never raises.
    """
    userdata = initial or SessionUserData()

    if user_id is None or not storage.is_enabled():
        return userdata

    userdata.user_id = user_id

    # Fire all five reads in parallel — they're independent SELECT queries.
    profile, formulation, recent, phq9_snap, gad7_snap = await asyncio.gather(
        storage.get_profile(user_id),
        storage.get_active_formulation(user_id),
        storage.recent_session_summaries(user_id, limit=3),
        _latest_snapshot(user_id, "phq9"),
        _latest_snapshot(user_id, "gad7"),
    )

    if profile is None:
        # The user_id we got doesn't match any profile. Treat as anonymous —
        # the auth signup flow should have created one via handle_new_user.
        logger.info("user_id=%s has no profile row; running anonymously", user_id)
        userdata.user_id = None
        return userdata

    # Pull into userdata.
    userdata.caller_name = profile.full_name
    userdata.caller_email = profile.email
    userdata.age = profile.age
    userdata.gender = profile.gender
    userdata.detected_language = profile.preferred_language or "en"

    # No aggregate but notes exist → a session was deleted (the delete wipes
    # the aggregate) or a past rebuild failed. Rebuild now.
    if formulation is None:
        formulation = await _recover_formulation(user_id, userdata)

    # Active case formulation — injected as system message later.
    if formulation is not None and formulation.text:
        userdata.case_formulation = formulation.text
    if formulation is not None and formulation.known_people:
        userdata.known_people = formulation.known_people

    # The caller's own timezone for the timing below (and for current_time,
    # which otherwise has to resolve it from GPS). "UTC" is the column default,
    # not a choice, so it doesn't count as known.
    tz_name = (profile.timezone or "").strip() or None
    if tz_name == "UTC" or (tz_name and _caller_tz(tz_name) is timezone.utc):
        tz_name = None
    if tz_name and not userdata.caller_timezone:
        userdata.caller_timezone = tz_name

    # Recent session summaries, with real dates and "how long ago".
    userdata.recent_sessions = list(recent or [])
    summary = _format_sessions_summary(recent, tz_name=tz_name)
    if summary:
        userdata.recent_sessions_summary = summary

    # Most recent COMPLETED screener of each type. Severity in the DB uses the
    # underscore form ('moderately_severe') to satisfy the CHECK constraint; we
    # convert back to the spoken form ('moderately severe') for the agent layer.
    userdata.last_phq9 = phq9_snap
    userdata.last_gad7 = gad7_snap

    # Per-agent TTS voice overrides (null/missing keys are ignored at use site).
    raw_prefs = profile.voice_preferences or {}
    userdata.voice_overrides = {
        k: v
        for k, v in raw_prefs.items()
        if isinstance(v, str) and v.strip()
    }

    # Forensic trail: record that the agent read this user's clinical data.
    await storage.audit(
        action="profile.hydrated",
        user_id=user_id,
        actor_id=user_id,
        table_name="profiles",
        purpose="session-start hydration",
        metadata={
            "actor": "voice-agent",
            "read_formulation": formulation is not None,
            "read_recent_sessions": len(recent or []),
            "read_phq9": phq9_snap is not None,
            "read_gad7": gad7_snap is not None,
        },
    )

    return userdata


_FALLBACK_NOTES = 5

# Strong references to in-flight background rebuilds so they are not
# garbage-collected mid-run.
_background_rebuilds: set[asyncio.Task] = set()


async def _recover_formulation(user_id: str, userdata: SessionUserData):
    """Called when the caller has no active formulation, which normally
    means a session was deleted moments ago (the delete wipes it and the
    rebuild-formulation Edge Function is still running), or an earlier
    rebuild failed.

    Never delays the call: seeds userdata from the caller's most recent
    session notes right away and starts a rebuild in the background as a
    safety net. Always returns None. Never raises."""
    from agents import formulation as formulation_mod  # noqa: PLC0415
    from agents import persistence  # noqa: PLC0415

    try:
        notes = await storage.list_session_notes(user_id)
        if not notes:
            return None

        task = asyncio.create_task(persistence.rebuild_aggregate(user_id))
        _background_rebuilds.add(task)
        task.add_done_callback(_background_rebuilds.discard)

        recent = notes[-_FALLBACK_NOTES:]
        userdata.case_formulation = (
            "Notes from the caller's most recent sessions, oldest first:\n"
            + "\n".join(f"- {n.summary}" for n in recent)
        )
        userdata.known_people = formulation_mod.merge_people([n.people for n in notes])
        logger.info(
            "no formulation at call start; using recent session notes, rebuilding in background",
            extra={"user_id": user_id, "notes": len(notes)},
        )
        return None
    except Exception as exc:  # noqa: BLE001
        logger.warning("_recover_formulation(%s) failed: %s", user_id, exc)
        return None


async def _latest_snapshot(user_id: str, screener_type: str) -> ScreenerSnapshot | None:
    row = await storage.latest_screener(user_id, screener_type)
    if row is None or row.total_score is None or not row.severity:
        return None
    return ScreenerSnapshot(
        total=row.total_score,
        severity=row.severity.replace("_", " "),
        administered_at=row.administered_at or "",
    )


def build_initial_chat_ctx(userdata: SessionUserData) -> ChatContext:
    """Build the chat_ctx the entry agent should start with.

    For new callers, this is empty. For returning callers, it carries a
    system message with the case formulation + recent-session summary
    so the Therapist's first reply can be personalized without making the
    caller repeat themselves.

    Every value here is caller-derived (typed by the caller, or extracted
    from their transcript by an LLM) and re-enters the prompt with elevated
    trust — so each field is sanitized and the whole block is fenced as
    untrusted data. See src/sanitize.py.
    """
    chat_ctx = ChatContext()

    parts: list[str] = []
    caller_name = sanitize_untrusted_text(
        userdata.caller_name, max_len=80, single_line=True
    )
    if caller_name:
        parts.append(f"Caller's name: {caller_name}.")

    if userdata.known_people:
        lines = []
        for p in userdata.known_people:
            name = sanitize_untrusted_text(
                p.get("name", ""), max_len=60, single_line=True
            )
            relation = sanitize_untrusted_text(
                p.get("relation", ""), max_len=60, single_line=True
            )
            notes = sanitize_untrusted_text(
                p.get("notes", ""), max_len=200, single_line=True
            )
            if name:
                entry = f"  • {relation}: {name}" if relation else f"  • {name}"
                if notes:
                    entry += f" ({notes})"
                lines.append(entry)
        if lines:
            parts.append(
                "People the caller has mentioned across sessions "
                "(family, friends, colleagues — use naturally, do NOT recite unprompted):\n"
                + "\n".join(lines)
            )

    formulation = sanitize_untrusted_text(userdata.case_formulation, max_len=4000)
    if formulation:
        parts.append(
            "Case formulation (from prior sessions — do NOT recite back; use "
            f"to inform your presence):\n{formulation}"
        )

    # Re-render with whatever timezone is known now (the browser's user_tz
    # usually arrives after hydration) so "now" and the times are local.
    sessions_summary = (
        _format_sessions_summary(userdata.recent_sessions, tz_name=userdata.caller_timezone)
        if userdata.recent_sessions
        else userdata.recent_sessions_summary
    )
    if sessions_summary:
        parts.append(sessions_summary)

    score_lines: list[str] = []
    if userdata.last_phq9 is not None:
        score_lines.append(
            f"  • PHQ-9 (depression): total {userdata.last_phq9.total}, "
            f"{userdata.last_phq9.severity} range, on "
            f"{userdata.last_phq9.administered_at}"
        )
    if userdata.last_gad7 is not None:
        score_lines.append(
            f"  • GAD-7 (anxiety): total {userdata.last_gad7.total}, "
            f"{userdata.last_gad7.severity} range, on "
            f"{userdata.last_gad7.administered_at}"
        )
    if score_lines:
        parts.append(
            "Most recent completed screeners on file (use to compare "
            "meaningfully if a new screener is run today; do not recite "
            "unprompted):\n" + "\n".join(score_lines)
        )

    if parts:
        chat_ctx.add_message(
            role="system",
            content=(
                "Returning caller context:\n\n"
                + wrap_untrusted_block("\n\n".join(parts))
            ),
        )

    return chat_ctx


def note_agent_entry(userdata: SessionUserData, agent_name: str) -> None:
    """Append agent_name to userdata.agents_traversed if not already last.

    Called from each agent's on_enter so we end up with an ordered list of
    which specialists ran during the call. Used by Phase 2c to persist."""
    if not userdata.agents_traversed or userdata.agents_traversed[-1] != agent_name:
        userdata.agents_traversed.append(agent_name)
