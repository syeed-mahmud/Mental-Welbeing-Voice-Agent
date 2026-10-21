"""Typed dataclasses mirroring the Supabase schema.

These match the migrations in `supabase/migrations/` and serve as the
boundary type between Supabase row-dicts and the rest of the agent code.
The agent should never touch raw dicts from supabase-py — always parse
into one of these.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Profile:
    id: str
    full_name: str | None = None
    phone: str | None = None
    email: str | None = None
    age: int | None = None
    gender: str | None = None
    preferred_language: str = "en"
    timezone: str = "UTC"
    consent_recording: bool = False
    consent_screener_history: bool = False
    consent_family_extraction: bool = False
    voice_preferences: dict[str, Any] = field(default_factory=dict)
    created_at: str | None = None
    updated_at: str | None = None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Profile":
        return cls(
            id=row["id"],
            full_name=row.get("full_name"),
            phone=row.get("phone"),
            email=row.get("email"),
            age=row.get("age"),
            gender=row.get("gender"),
            preferred_language=row.get("preferred_language") or "en",
            timezone=row.get("timezone") or "UTC",
            consent_recording=bool(row.get("consent_recording")),
            consent_screener_history=bool(row.get("consent_screener_history")),
            consent_family_extraction=bool(row.get("consent_family_extraction")),
            voice_preferences=row.get("voice_preferences") or {},
            created_at=row.get("created_at"),
            updated_at=row.get("updated_at"),
        )


@dataclass
class Session:
    id: str
    user_id: str
    livekit_room_name: str | None = None
    livekit_job_id: str | None = None
    started_at: str | None = None
    ended_at: str | None = None
    duration_seconds: int | None = None
    agents_traversed: list[str] = field(default_factory=list)
    detected_language: str = "en"
    end_reason: str | None = None
    recording_uri: str | None = None
    mood_score: int | None = None
    top_concern: str | None = None
    preferred_provider: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str | None = None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Session":
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            livekit_room_name=row.get("livekit_room_name"),
            livekit_job_id=row.get("livekit_job_id"),
            started_at=row.get("started_at"),
            ended_at=row.get("ended_at"),
            duration_seconds=row.get("duration_seconds"),
            agents_traversed=row.get("agents_traversed") or [],
            detected_language=row.get("detected_language") or "en",
            end_reason=row.get("end_reason"),
            recording_uri=row.get("recording_uri"),
            mood_score=row.get("mood_score"),
            top_concern=row.get("top_concern"),
            preferred_provider=row.get("preferred_provider"),
            metadata=row.get("metadata") or {},
            created_at=row.get("created_at"),
        )


@dataclass
class Message:
    id: str
    session_id: str
    user_id: str
    role: str
    content: str
    agent_name: str | None = None
    similarity: float | None = None  # populated only by match_messages
    created_at: str | None = None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Message":
        return cls(
            id=row["id"],
            session_id=row["session_id"],
            user_id=row.get("user_id", ""),
            role=row["role"],
            content=row["content"],
            agent_name=row.get("agent_name"),
            similarity=row.get("similarity"),
            created_at=row.get("created_at"),
        )


@dataclass
class Screener:
    id: str
    user_id: str
    screener_type: str  # 'phq9' | 'gad7'
    responses: dict[str, int] = field(default_factory=dict)
    total_score: int | None = None
    severity: str | None = None
    suicidal_ideation: bool | None = None
    completed: bool = False
    session_id: str | None = None
    administered_at: str | None = None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Screener":
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            screener_type=row["screener_type"],
            responses=row.get("responses") or {},
            total_score=row.get("total_score"),
            severity=row.get("severity"),
            suicidal_ideation=row.get("suicidal_ideation"),
            completed=bool(row.get("completed")),
            session_id=row.get("session_id"),
            administered_at=row.get("administered_at"),
        )


@dataclass
class SafetyPlan:
    id: str
    user_id: str
    version: int
    is_active: bool
    warning_signs: list[str] = field(default_factory=list)
    coping_strategies: list[str] = field(default_factory=list)
    people_to_contact: list[str] = field(default_factory=list)
    means_to_remove: list[str] = field(default_factory=list)
    session_id: str | None = None
    created_at: str | None = None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "SafetyPlan":
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            version=row.get("version", 1),
            is_active=bool(row.get("is_active")),
            warning_signs=row.get("warning_signs") or [],
            coping_strategies=row.get("coping_strategies") or [],
            people_to_contact=row.get("people_to_contact") or [],
            means_to_remove=row.get("means_to_remove") or [],
            session_id=row.get("session_id"),
            created_at=row.get("created_at"),
        )


@dataclass
class Appointment:
    id: str
    user_id: str
    provider_name: str
    requested_start: str
    duration_minutes: int = 30
    requested_end: str | None = None
    concern_summary: str | None = None
    status: str = "requested"
    session_id: str | None = None
    webhook_payload: dict[str, Any] | None = None
    webhook_response: dict[str, Any] | None = None
    created_at: str | None = None
    updated_at: str | None = None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Appointment":
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            provider_name=row["provider_name"],
            requested_start=row["requested_start"],
            duration_minutes=row.get("duration_minutes", 30),
            requested_end=row.get("requested_end"),
            concern_summary=row.get("concern_summary"),
            status=row.get("status", "requested"),
            session_id=row.get("session_id"),
            webhook_payload=row.get("webhook_payload"),
            webhook_response=row.get("webhook_response"),
            created_at=row.get("created_at"),
            updated_at=row.get("updated_at"),
        )


@dataclass
class SessionNote:
    """One note per session, derived only from that session's transcript."""

    id: str
    session_id: str
    user_id: str
    summary: str
    people: list[dict[str, Any]] = field(default_factory=list)
    created_at: str | None = None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "SessionNote":
        return cls(
            id=row["id"],
            session_id=row["session_id"],
            user_id=row["user_id"],
            summary=row.get("summary") or "",
            people=row.get("people") or [],
            created_at=row.get("created_at"),
        )


@dataclass
class CaseFormulation:
    id: str
    user_id: str
    version: int
    is_active: bool
    text: str
    known_people: list[dict[str, Any]] = field(default_factory=list)
    trauma_timeline: list[dict[str, Any]] = field(default_factory=list)
    treatment_goals: list[dict[str, Any]] = field(default_factory=list)
    session_id: str | None = None
    created_at: str | None = None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "CaseFormulation":
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            version=row.get("version", 1),
            is_active=bool(row.get("is_active")),
            text=row.get("text") or "",
            known_people=row.get("family_members") or [],  # DB column kept as family_members
            trauma_timeline=row.get("trauma_timeline") or [],
            treatment_goals=row.get("treatment_goals") or [],
            session_id=row.get("session_id"),
            created_at=row.get("created_at"),
        )
