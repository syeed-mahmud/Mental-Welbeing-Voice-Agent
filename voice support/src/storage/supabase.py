"""Async Supabase client + typed CRUD wrappers for the agent.

Auth model
----------
The agent runs as a trusted backend service. It uses the SUPABASE_SERVICE_ROLE_KEY
which bypasses Row Level Security (RLS). Every function below scopes its
queries to a specific `user_id` so the agent never accidentally reads or
writes another user's data — that scoping is the agent's responsibility,
not RLS's, when using the service role.

Env vars
--------
- SUPABASE_URL                 (required to enable storage)
- SUPABASE_SERVICE_ROLE_KEY    (required to enable storage)

If either is unset, the storage layer is **disabled**. Every function
returns None / empty / no-op so the agent still runs in dev without a DB.
This is checked once on first use; toggle by restarting the worker.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from .types import (
    Appointment,
    CaseFormulation,
    Message,
    Profile,
    SafetyPlan,
    Screener,
    Session,
    SessionNote,
)

logger = logging.getLogger("voice-support.storage")

# ---------------------------------------------------------------------------
# Lazy async client init
# ---------------------------------------------------------------------------

# Imported lazily because supabase is an optional dependency for local dev
# (you can run the agent without it; storage just becomes a no-op).
_client: Any = None
_client_lock = asyncio.Lock()
_disabled_logged = False


def is_enabled() -> bool:
    """True when both SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are set.

    Cheap check (no I/O). Use to short-circuit hot paths."""
    return bool(os.getenv("SUPABASE_URL")) and bool(os.getenv("SUPABASE_SERVICE_ROLE_KEY"))


async def _get_client() -> Any | None:
    """Return the async Supabase client, or None if storage is disabled.

    First call lazily creates the client; subsequent calls reuse it."""
    global _client, _disabled_logged

    if _client is not None:
        return _client

    if not is_enabled():
        if not _disabled_logged:
            logger.info(
                "storage disabled — SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY not set; "
                "all storage operations will be no-ops"
            )
            _disabled_logged = True
        return None

    async with _client_lock:
        if _client is not None:
            return _client
        try:
            # Imported here so the agent can boot without supabase installed.
            from supabase import acreate_client  # noqa: PLC0415
        except ImportError:
            logger.warning("supabase package not installed; storage disabled")
            return None

        url = os.environ["SUPABASE_URL"]
        key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
        try:
            _client = await acreate_client(url, key)
            logger.info("supabase client initialized")
        except Exception as exc:  # noqa: BLE001
            logger.error("supabase client init failed: %s", exc)
            return None

    return _client


# ---------------------------------------------------------------------------
# profiles
# ---------------------------------------------------------------------------


async def get_profile(user_id: str) -> Profile | None:
    client = await _get_client()
    if client is None:
        return None
    try:
        resp = (
            await client.table("profiles")
            .select("*")
            .eq("id", user_id)
            .maybe_single()
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("get_profile(%s) failed: %s", user_id, exc)
        return None
    if not resp or not resp.data:
        return None
    return Profile.from_row(resp.data)


async def upsert_profile_fields(user_id: str, fields: dict[str, Any]) -> Profile | None:
    """Update only the given fields on a profile. Used to persist things
    the agent learned during a call (caller_name, preferred_language, etc.).
    Does NOT change consent flags — those are caller-controlled via the
    frontend."""
    client = await _get_client()
    if client is None:
        return None

    if not fields:
        return await get_profile(user_id)

    # Strip protected fields just in case the caller passed them.
    safe = {
        k: v
        for k, v in fields.items()
        if k
        in {
            "full_name",
            "phone",
            "email",
            "age",
            "gender",
            "preferred_language",
            "timezone",
        }
    }
    if not safe:
        return await get_profile(user_id)

    try:
        resp = (
            await client.table("profiles")
            .update(safe)
            .eq("id", user_id)
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("upsert_profile_fields(%s) failed: %s", user_id, exc)
        return None
    if not resp.data:
        return None
    return Profile.from_row(resp.data[0])


# ---------------------------------------------------------------------------
# sessions
# ---------------------------------------------------------------------------


async def create_session(
    *,
    user_id: str,
    livekit_room_name: str | None = None,
    livekit_job_id: str | None = None,
    detected_language: str = "en",
) -> Session | None:
    """Create a session row at call start. Returns the created row including
    its generated UUID. Use that UUID in subsequent message inserts."""
    client = await _get_client()
    if client is None:
        return None

    payload = {
        "user_id": user_id,
        "livekit_room_name": livekit_room_name,
        "livekit_job_id": livekit_job_id,
        "detected_language": detected_language,
    }
    try:
        resp = await client.table("sessions").insert(payload).execute()
    except Exception as exc:  # noqa: BLE001
        logger.error("create_session(%s) failed: %s", user_id, exc)
        return None
    if not resp.data:
        return None
    return Session.from_row(resp.data[0])


async def finalize_session(
    session_id: str,
    *,
    duration_seconds: int | None = None,
    agents_traversed: list[str] | None = None,
    detected_language: str | None = None,
    end_reason: str | None = None,
    recording_uri: str | None = None,
    mood_score: int | None = None,
    top_concern: str | None = None,
    preferred_provider: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> Session | None:
    """Update a session row at call end. Pass only the fields you have."""
    client = await _get_client()
    if client is None:
        return None

    fields: dict[str, Any] = {"ended_at": "now()"}
    if duration_seconds is not None:
        fields["duration_seconds"] = duration_seconds
    if agents_traversed is not None:
        fields["agents_traversed"] = agents_traversed
    if detected_language is not None:
        fields["detected_language"] = detected_language
    if end_reason is not None:
        fields["end_reason"] = end_reason
    if recording_uri is not None:
        fields["recording_uri"] = recording_uri
    if mood_score is not None:
        fields["mood_score"] = mood_score
    if top_concern is not None:
        fields["top_concern"] = top_concern
    if preferred_provider is not None:
        fields["preferred_provider"] = preferred_provider
    if metadata is not None:
        fields["metadata"] = metadata

    try:
        resp = (
            await client.table("sessions")
            .update(fields)
            .eq("id", session_id)
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("finalize_session(%s) failed: %s", session_id, exc)
        return None
    if not resp.data:
        return None
    return Session.from_row(resp.data[0])


async def recent_session_summaries(
    user_id: str, limit: int = 3
) -> list[Session]:
    """Get the most recent N completed sessions for a user. Used to give
    the Therapist context at the start of a returning user's call."""
    client = await _get_client()
    if client is None:
        return []

    try:
        resp = (
            await client.table("sessions")
            .select(
                "id,user_id,started_at,ended_at,duration_seconds,"
                "agents_traversed,detected_language,end_reason,"
                "mood_score,top_concern,preferred_provider"
            )
            .eq("user_id", user_id)
            .not_.is_("ended_at", "null")
            .order("started_at", desc=True)
            .limit(limit)
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("recent_session_summaries(%s) failed: %s", user_id, exc)
        return []
    return [Session.from_row(r) for r in (resp.data or [])]


# ---------------------------------------------------------------------------
# messages
# ---------------------------------------------------------------------------


async def insert_messages(rows: list[dict[str, Any]]) -> list[Message]:
    """Bulk-insert message rows. Each row needs at least
    {session_id, user_id, role, content}. agent_name and embedding optional.
    Returns the inserted rows as Message objects (with their generated UUIDs)
    in input order. Returns [] on failure or when storage disabled."""
    client = await _get_client()
    if client is None or not rows:
        return []

    try:
        resp = await client.table("messages").insert(rows).execute()
    except Exception as exc:  # noqa: BLE001
        logger.error("insert_messages(%d rows) failed: %s", len(rows), exc)
        return []
    return [Message.from_row(r) for r in (resp.data or [])]


async def update_message_embeddings(items: list[tuple[str, list[float]]]) -> int:
    """Set the embedding column on a batch of messages. Each item is
    (message_id, vector). Returns count of rows successfully updated.

    Each row is updated independently and concurrently; per-row failures
    are logged and skipped. Used by the post-session embedding pipeline.
    """
    client = await _get_client()
    if client is None or not items:
        return 0

    async def _one(message_id: str, embedding: list[float]) -> bool:
        try:
            await (
                client.table("messages")
                .update({"embedding": embedding})
                .eq("id", message_id)
                .execute()
            )
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "update_message_embeddings(id=%s) failed: %s", message_id, exc
            )
            return False

    results = await asyncio.gather(
        *[_one(mid, vec) for mid, vec in items], return_exceptions=False
    )
    return sum(1 for ok in results if ok)


async def match_messages(
    user_id: str,
    query_embedding: list[float],
    *,
    match_count: int = 5,
    min_similarity: float = 0.7,
) -> list[Message]:
    """Vector similarity recall, scoped to one user. Calls the
    public.match_messages RPC defined in migration 03."""
    client = await _get_client()
    if client is None:
        return []

    try:
        resp = await client.rpc(
            "match_messages",
            {
                "p_user_id": user_id,
                "p_query_embedding": query_embedding,
                "p_match_count": match_count,
                "p_min_similarity": min_similarity,
            },
        ).execute()
    except Exception as exc:  # noqa: BLE001
        logger.warning("match_messages(%s) failed: %s", user_id, exc)
        return []
    return [Message.from_row(r) for r in (resp.data or [])]


# ---------------------------------------------------------------------------
# screeners
# ---------------------------------------------------------------------------


async def insert_screener(
    *,
    user_id: str,
    screener_type: str,
    responses: dict[str, int],
    total_score: int | None,
    severity: str | None,
    completed: bool,
    suicidal_ideation: bool | None = None,
    session_id: str | None = None,
) -> Screener | None:
    client = await _get_client()
    if client is None:
        return None

    # PHQ-9 produces "moderately severe" (spoken to caller) but the DB
    # check constraint uses "moderately_severe". Normalize at the boundary
    # so the agent layer can keep the human form.
    normalized_severity = (
        severity.replace(" ", "_") if isinstance(severity, str) else severity
    )

    payload = {
        "user_id": user_id,
        "session_id": session_id,
        "screener_type": screener_type,
        "responses": responses,
        "total_score": total_score,
        "severity": normalized_severity,
        "suicidal_ideation": suicidal_ideation,
        "completed": completed,
    }
    try:
        resp = await client.table("screeners").insert(payload).execute()
    except Exception as exc:  # noqa: BLE001
        logger.error("insert_screener(%s) failed: %s", user_id, exc)
        return None
    if not resp.data:
        return None
    return Screener.from_row(resp.data[0])


async def latest_screener(
    user_id: str, screener_type: str
) -> Screener | None:
    client = await _get_client()
    if client is None:
        return None

    try:
        resp = (
            await client.table("screeners")
            .select("*")
            .eq("user_id", user_id)
            .eq("screener_type", screener_type)
            .eq("completed", True)
            .order("administered_at", desc=True)
            .limit(1)
            .maybe_single()
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("latest_screener(%s) failed: %s", user_id, exc)
        return None
    if not resp or not resp.data:
        return None
    return Screener.from_row(resp.data)


async def screener_history(
    user_id: str, screener_type: str, *, limit: int = 6
) -> list[Screener]:
    """Most recent N completed screeners of one type, newest first.
    Useful for showing trend ('PHQ-9: 14 → 11 → 9 over three sessions')."""
    client = await _get_client()
    if client is None:
        return []

    try:
        resp = (
            await client.table("screeners")
            .select("*")
            .eq("user_id", user_id)
            .eq("screener_type", screener_type)
            .eq("completed", True)
            .order("administered_at", desc=True)
            .limit(limit)
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("screener_history(%s) failed: %s", user_id, exc)
        return []
    return [Screener.from_row(r) for r in (resp.data or [])]


# ---------------------------------------------------------------------------
# safety plans
# ---------------------------------------------------------------------------


async def get_active_safety_plan(user_id: str) -> SafetyPlan | None:
    client = await _get_client()
    if client is None:
        return None

    try:
        resp = (
            await client.table("safety_plans")
            .select("*")
            .eq("user_id", user_id)
            .eq("is_active", True)
            .maybe_single()
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("get_active_safety_plan(%s) failed: %s", user_id, exc)
        return None
    if not resp or not resp.data:
        return None
    return SafetyPlan.from_row(resp.data)


async def insert_safety_plan(
    *,
    user_id: str,
    warning_signs: list[str],
    coping_strategies: list[str],
    people_to_contact: list[str],
    means_to_remove: list[str],
    session_id: str | None = None,
) -> SafetyPlan | None:
    """Insert a new safety plan as the active one. The
    `safety_plans_single_active` trigger deactivates any prior active plan."""
    client = await _get_client()
    if client is None:
        return None

    # Compute next version number for this user.
    next_version = 1
    try:
        latest = (
            await client.table("safety_plans")
            .select("version")
            .eq("user_id", user_id)
            .order("version", desc=True)
            .limit(1)
            .execute()
        )
        if latest.data:
            next_version = (latest.data[0].get("version") or 0) + 1
    except Exception as exc:  # noqa: BLE001
        logger.warning("safety_plan version lookup failed: %s", exc)

    payload = {
        "user_id": user_id,
        "session_id": session_id,
        "version": next_version,
        "is_active": True,
        "warning_signs": warning_signs,
        "coping_strategies": coping_strategies,
        "people_to_contact": people_to_contact,
        "means_to_remove": means_to_remove,
    }
    try:
        resp = await client.table("safety_plans").insert(payload).execute()
    except Exception as exc:  # noqa: BLE001
        logger.error("insert_safety_plan(%s) failed: %s", user_id, exc)
        return None
    if not resp.data:
        return None
    return SafetyPlan.from_row(resp.data[0])


# ---------------------------------------------------------------------------
# appointments
# ---------------------------------------------------------------------------


async def insert_appointment(
    *,
    user_id: str,
    provider_name: str,
    requested_start: str,
    duration_minutes: int = 30,
    requested_end: str | None = None,
    concern_summary: str | None = None,
    session_id: str | None = None,
    webhook_payload: dict[str, Any] | None = None,
    webhook_response: dict[str, Any] | None = None,
    status: str = "requested",
) -> Appointment | None:
    client = await _get_client()
    if client is None:
        return None

    payload = {
        "user_id": user_id,
        "session_id": session_id,
        "provider_name": provider_name,
        "requested_start": requested_start,
        "requested_end": requested_end,
        "duration_minutes": duration_minutes,
        "concern_summary": concern_summary,
        "status": status,
        "webhook_payload": webhook_payload,
        "webhook_response": webhook_response,
    }
    try:
        resp = await client.table("appointments").insert(payload).execute()
    except Exception as exc:  # noqa: BLE001
        logger.error("insert_appointment(%s) failed: %s", user_id, exc)
        return None
    if not resp.data:
        return None
    return Appointment.from_row(resp.data[0])


# ---------------------------------------------------------------------------
# case formulations
# ---------------------------------------------------------------------------


async def get_active_formulation(user_id: str) -> CaseFormulation | None:
    """Fetch the active case formulation. Inject this into Therapist's
    on_enter for returning users."""
    client = await _get_client()
    if client is None:
        return None

    try:
        resp = (
            await client.table("case_formulations")
            .select("*")
            .eq("user_id", user_id)
            .eq("is_active", True)
            .maybe_single()
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("get_active_formulation(%s) failed: %s", user_id, exc)
        return None
    if not resp or not resp.data:
        return None
    return CaseFormulation.from_row(resp.data)


async def insert_formulation(
    *,
    user_id: str,
    text: str,
    known_people: list[dict[str, Any]] | None = None,
    trauma_timeline: list[dict[str, Any]] | None = None,
    treatment_goals: list[dict[str, Any]] | None = None,
    session_id: str | None = None,
) -> CaseFormulation | None:
    """Insert a new active formulation. The single-active trigger deactivates
    any prior active formulation for this user."""
    client = await _get_client()
    if client is None:
        return None

    # Compute next version.
    next_version = 1
    try:
        latest = (
            await client.table("case_formulations")
            .select("version")
            .eq("user_id", user_id)
            .order("version", desc=True)
            .limit(1)
            .execute()
        )
        if latest.data:
            next_version = (latest.data[0].get("version") or 0) + 1
    except Exception as exc:  # noqa: BLE001
        logger.warning("case_formulation version lookup failed: %s", exc)

    payload = {
        "user_id": user_id,
        "session_id": session_id,
        "version": next_version,
        "is_active": True,
        "text": text,
        "family_members": known_people or [],  # DB column kept as family_members
        "trauma_timeline": trauma_timeline or [],
        "treatment_goals": treatment_goals or [],
    }
    try:
        resp = await client.table("case_formulations").insert(payload).execute()
    except Exception as exc:  # noqa: BLE001
        logger.error("insert_formulation(%s) failed: %s", user_id, exc)
        return None
    if not resp.data:
        return None
    return CaseFormulation.from_row(resp.data[0])


async def set_formulation_if_current(
    *,
    user_id: str,
    text: str | None,
    known_people: list[dict[str, Any]] | None,
    note_ids: list[str],
) -> bool | None:
    """Replace the caller's aggregate formulation, but only if their current
    set of session_notes is exactly `note_ids` (the set it was built from).

    Runs as one locked DB transaction (set_formulation_if_current RPC) that
    also serializes with delete_session_cascade. A rebuild that started
    before a deletion therefore cannot write deleted content back.

    `text=None` with `note_ids=[]` clears the formulation when no notes
    remain. Returns True on write, False when the note set changed (caller
    should rebuild again), None when storage is disabled or the call failed.
    Never raises."""
    client = await _get_client()
    if client is None:
        return None
    try:
        resp = await client.rpc(
            "set_formulation_if_current",
            {
                "p_user_id": user_id,
                "p_text": text,
                "p_people": known_people or [],
                "p_note_ids": note_ids,
            },
        ).execute()
    except Exception as exc:  # noqa: BLE001
        logger.error("set_formulation_if_current(%s) failed: %s", user_id, exc)
        return None
    return bool(resp.data)


# ---------------------------------------------------------------------------
# session notes
# ---------------------------------------------------------------------------


async def insert_session_note(
    *,
    user_id: str,
    session_id: str,
    summary: str,
    people: list[dict[str, Any]] | None = None,
) -> SessionNote | None:
    """Upsert the note for one session (one row per session)."""
    client = await _get_client()
    if client is None:
        return None
    payload = {
        "user_id": user_id,
        "session_id": session_id,
        "summary": summary,
        "people": people or [],
    }
    try:
        resp = (
            await client.table("session_notes")
            .upsert(payload, on_conflict="session_id")
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("insert_session_note(%s) failed: %s", session_id, exc)
        return None
    if not resp.data:
        return None
    return SessionNote.from_row(resp.data[0])


async def list_session_notes(user_id: str) -> list[SessionNote]:
    """All notes for a caller, oldest first. Input to the aggregate
    formulation. Returns [] on failure or when storage is disabled."""
    client = await _get_client()
    if client is None:
        return []
    try:
        resp = (
            await client.table("session_notes")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=False)
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("list_session_notes(%s) failed: %s", user_id, exc)
        return []
    return [SessionNote.from_row(r) for r in (resp.data or [])]


# ---------------------------------------------------------------------------
# audit log
# ---------------------------------------------------------------------------


async def audit(
    *,
    action: str,
    user_id: str | None = None,
    actor_id: str | None = None,
    table_name: str | None = None,
    record_id: str | None = None,
    purpose: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Append a row to audit_log. Failure is silent — never block agent on
    audit."""
    client = await _get_client()
    if client is None:
        return

    payload = {
        "action": action,
        "user_id": user_id,
        "actor_id": actor_id,
        "table_name": table_name,
        "record_id": record_id,
        "purpose": purpose,
        "metadata": metadata,
    }
    try:
        await client.table("audit_log").insert(payload).execute()
    except Exception as exc:  # noqa: BLE001
        logger.warning("audit(%s) failed: %s", action, exc)
