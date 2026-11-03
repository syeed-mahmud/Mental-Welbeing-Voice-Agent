"""Session-scoped state shared across every agent in a single call.

Any agent can read or write via `self.session.userdata` or `context.userdata`
inside a function tool. Lives for the duration of one call.

Some fields (caller_name, caller_email, preferred_language) are *hydrated*
at session start from Supabase if the caller is identified, then mutated by
tools as the conversation progresses, then persisted back at session end.
Other fields (safety_plan, phq9_result, gad7_result) are session-only —
their persistence happens through the dedicated CRUD functions in storage/.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agents.tasks.gad7 import GAD7Result
    from agents.tasks.phq9 import PHQ9Result
    from agents.tasks.safety_plan import SafetyPlanResult


@dataclass
class ScreenerSnapshot:
    """A point-in-time completed screener score, hydrated read-only at
    session start. Lets the Psychologist compare today's result with the
    last one ('your PHQ-9 went from fourteen to eleven — that's a meaningful
    improvement') without re-querying the DB mid-call.

    Severity is the human-friendly form (with spaces, e.g. 'moderately
    severe') so it's safe to read aloud. The DB stores the underscore
    form to satisfy a CHECK constraint; conversion happens at the
    hydration boundary."""
    total: int
    severity: str
    administered_at: str


@dataclass
class SessionUserData:
    # ----- Persistent identity (hydrated at session start) -------------------
    # Supabase auth.users.id of the caller, if we identified them. None for
    # anonymous browser-console testing or when storage is disabled.
    user_id: str | None = None

    # public.sessions.id for THIS call. Created at session start (Phase 2b),
    # finalized at session end (Phase 2c).
    session_id: str | None = None

    # ----- Caller-facing fields (hydrated + mutated during call) -------------
    caller_name: str | None = None
    caller_email: str | None = None

    # Caller-reported demographics, hydrated from profiles. Mutable mid-call
    # via the update_profile tool (e.g. "I'm 29 now"). Used by agents to
    # calibrate tone and by the Psychologist when interpreting screeners.
    age: int | None = None
    gender: str | None = None

    # Language of the caller, BCP-47. Updated by tools.switch_language.
    detected_language: str = "en"

    # ----- In-call soft state (set by tools, persisted at session end) -------
    mood_score: int | None = None
    top_concern: str | None = None
    preferred_provider: str | None = None

    # ----- Live caller geolocation (session-only, not persisted) -------------
    # The caller's LiveKit participant. Location-aware tools read its live
    # `attributes` (set by the browser via setAttributes) so they pick up
    # coordinates even when the geolocation permission resolves mid-call.
    caller_participant: object | None = None
    # Snapshot of coordinates seen at session start, if any. Tools prefer the
    # live participant attributes and fall back to these.
    caller_lat: float | None = None
    caller_lng: float | None = None
    # IANA timezone resolved from the caller's coordinates (lazily, cached by
    # the current_time tool so we look it up at most once per call).
    caller_timezone: str | None = None

    # ----- Task results (live in DB after session end too) -------------------
    safety_plan: "SafetyPlanResult | None" = None
    phq9_result: "PHQ9Result | None" = None
    gad7_result: "GAD7Result | None" = None

    # ----- Returning-caller context (hydrated at session start, read-only) ---
    # The active case formulation text from the last extraction run. Injected
    # into the Therapist's chat_ctx at session start so the agent walks in
    # already knowing the caller. None for first-time callers.
    case_formulation: str | None = None

    # Named people the caller has mentioned across sessions — family, friends,
    # colleagues, anyone. Each entry: {"name": str, "relation": str, "notes": str}.
    # Hydrated from the DB at session start; updated at session end.
    known_people: list[dict] = field(default_factory=list)

    # Short free-text summary of recent prior sessions, hydrated at start.
    recent_sessions_summary: str | None = None
    # The raw session rows behind that summary. Kept so the summary can be
    # re-rendered with the caller's timezone once the browser has sent it
    # (the user_tz attribute often lands after hydration).
    recent_sessions: list = field(default_factory=list)

    # Most recent COMPLETED PHQ-9 / GAD-7 for this caller, hydrated at
    # start. None for first-time callers and for callers who have never
    # finished that screener. The Psychologist's on_enter checks these to
    # offer a comparative follow-up greeting.
    last_phq9: "ScreenerSnapshot | None" = None
    last_gad7: "ScreenerSnapshot | None" = None

    # ----- Bookkeeping --------------------------------------------------------
    # Names of every agent that took control during this call, in order.
    # Each agent appends its name in on_enter (idempotent).
    agents_traversed: list[str] = field(default_factory=list)

    # Per-user TTS voice overrides, hydrated from profiles.voice_preferences.
    # Keys: "therapist" | "crisis" | "mindfulness" | "psychologist".
    # Values: Cartesia voice UUID strings. Missing key / None → use default.
    voice_overrides: dict[str, str] = field(default_factory=dict)

    # Wall-clock Unix timestamp recorded when the session starts. Used as
    # a fallback for duration_seconds when the SDK report doesn't include one.
    session_started_at: float | None = None

    # Per-call UX flags.
    intake_complete: bool = False
