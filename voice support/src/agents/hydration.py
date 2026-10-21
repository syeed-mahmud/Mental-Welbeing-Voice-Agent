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
from typing import TYPE_CHECKING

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


def _format_sessions_summary(sessions: list) -> str | None:
    """Compact one-paragraph description of the caller's recent sessions.
    Empty list → None. Used as a system-message hint for the Therapist."""
    if not sessions:
        return None

    parts: list[str] = []
    for s in sessions:
        agents = ", ".join(s.agents_traversed) if s.agents_traversed else "therapist"
        # top_concern is LLM-extracted from the caller's transcript — untrusted.
        concern = (
            sanitize_untrusted_text(s.top_concern, max_len=160, single_line=True)
            or "no specific concern noted"
        )
        parts.append(f"  • {s.started_at}: {agents}; {concern}")

    return (
        f"Recent sessions ({len(sessions)} most recent):\n"
        + "\n".join(parts)
    )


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

    # Recent session summaries.
    summary = _format_sessions_summary(recent)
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


# How long call start may wait for an aggregate rebuild before falling back
# to raw recent notes. The rebuild keeps running in the background either way.
_REBUILD_WAIT_SECONDS = 5.0
_FALLBACK_NOTES = 5


async def _recover_formulation(user_id: str, userdata: SessionUserData):
    """Called when the caller has no active formulation. Returns the freshly
    rebuilt CaseFormulation, or None. When the rebuild doesn't finish within
    _REBUILD_WAIT_SECONDS, seeds userdata directly from the most recent
    session notes so this call still has context. Never raises."""
    from agents import formulation as formulation_mod  # noqa: PLC0415
    from agents import persistence  # noqa: PLC0415

    try:
        notes = await storage.list_session_notes(user_id)
        if not notes:
            return None

        task = asyncio.create_task(persistence.rebuild_aggregate(user_id))
        done, _ = await asyncio.wait({task}, timeout=_REBUILD_WAIT_SECONDS)
        if task in done and task.result():
            rebuilt = await storage.get_active_formulation(user_id)
            if rebuilt is not None:
                return rebuilt

        logger.info(
            "formulation rebuild not ready; using recent session notes",
            extra={"user_id": user_id, "notes": len(notes)},
        )
        recent = notes[-_FALLBACK_NOTES:]
        userdata.case_formulation = (
            "Notes from the caller's most recent sessions, oldest first:\n"
            + "\n".join(f"- {n.summary}" for n in recent)
        )
        userdata.known_people = formulation_mod.merge_people([n.people for n in notes])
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

    if userdata.recent_sessions_summary:
        parts.append(userdata.recent_sessions_summary)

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
