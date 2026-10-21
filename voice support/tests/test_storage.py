"""Smoke tests for the storage layer.

Real DB integration tests require a live Supabase project — they belong in
a separate test environment with its own SUPABASE_URL. These tests cover
two cheap-but-valuable cases:
  1. The disabled path: with no env vars set, every function should return
     None / empty / no-op without raising.
  2. The dataclass parsers: Profile.from_row, etc. correctly handle real
     Supabase row shapes including missing/null fields.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from storage import (  # noqa: E402
    Appointment,
    CaseFormulation,
    Message,
    Profile,
    SafetyPlan,
    Screener,
    Session,
    audit,
    create_session,
    finalize_session,
    get_active_formulation,
    get_active_safety_plan,
    get_profile,
    insert_appointment,
    insert_formulation,
    insert_messages,
    insert_safety_plan,
    insert_screener,
    is_enabled,
    latest_screener,
    match_messages,
    recent_session_summaries,
    screener_history,
    upsert_profile_fields,
)


# ---------------------------------------------------------------------------
# Disabled-path: agent must run cleanly without Supabase env vars.
# ---------------------------------------------------------------------------


@pytest.fixture
def disabled_env(monkeypatch):
    """Strip Supabase env vars so storage runs in disabled mode."""
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    # Reset module-level client cache so each test gets a clean state.
    import storage.supabase as sb

    sb._client = None
    sb._disabled_logged = False
    return monkeypatch


def test_is_enabled_false_when_env_missing(disabled_env) -> None:
    assert is_enabled() is False


@pytest.mark.asyncio
async def test_get_profile_returns_none_when_disabled(disabled_env) -> None:
    assert await get_profile("any-uuid") is None


@pytest.mark.asyncio
async def test_create_session_returns_none_when_disabled(disabled_env) -> None:
    assert await create_session(user_id="any-uuid") is None


@pytest.mark.asyncio
async def test_finalize_session_returns_none_when_disabled(disabled_env) -> None:
    assert (
        await finalize_session("any-uuid", duration_seconds=120, end_reason="test")
        is None
    )


@pytest.mark.asyncio
async def test_recent_session_summaries_returns_empty_when_disabled(
    disabled_env,
) -> None:
    assert await recent_session_summaries("any-uuid") == []


@pytest.mark.asyncio
async def test_insert_messages_returns_empty_when_disabled(disabled_env) -> None:
    rows = [
        {
            "session_id": "s",
            "user_id": "u",
            "role": "user",
            "content": "hi",
        }
    ]
    assert await insert_messages(rows) == []


@pytest.mark.asyncio
async def test_update_message_embeddings_returns_zero_when_disabled(
    disabled_env,
) -> None:
    from storage import update_message_embeddings  # noqa: PLC0415

    assert await update_message_embeddings([("id-1", [0.0] * 1536)]) == 0


@pytest.mark.asyncio
async def test_match_messages_returns_empty_when_disabled(disabled_env) -> None:
    assert await match_messages("u", [0.0] * 1536) == []


@pytest.mark.asyncio
async def test_insert_screener_returns_none_when_disabled(disabled_env) -> None:
    assert (
        await insert_screener(
            user_id="u",
            screener_type="phq9",
            responses={"1": 2},
            total_score=2,
            severity="minimal",
            completed=False,
        )
        is None
    )


@pytest.mark.asyncio
async def test_screener_history_empty_when_disabled(disabled_env) -> None:
    assert await screener_history("u", "phq9") == []


@pytest.mark.asyncio
async def test_latest_screener_none_when_disabled(disabled_env) -> None:
    assert await latest_screener("u", "gad7") is None


@pytest.mark.asyncio
async def test_safety_plan_path_is_disabled(disabled_env) -> None:
    assert await get_active_safety_plan("u") is None
    assert (
        await insert_safety_plan(
            user_id="u",
            warning_signs=["x"],
            coping_strategies=[],
            people_to_contact=[],
            means_to_remove=[],
        )
        is None
    )


@pytest.mark.asyncio
async def test_appointment_path_is_disabled(disabled_env) -> None:
    assert (
        await insert_appointment(
            user_id="u",
            provider_name="Lifespring",
            requested_start="2026-05-07T14:00:00+06:00",
        )
        is None
    )


@pytest.mark.asyncio
async def test_formulation_path_is_disabled(disabled_env) -> None:
    assert await get_active_formulation("u") is None
    assert (
        await insert_formulation(user_id="u", text="formulation text") is None
    )


@pytest.mark.asyncio
async def test_audit_no_op_when_disabled(disabled_env) -> None:
    # Should not raise — audit failures must never break the agent.
    await audit(action="test", user_id="u")


@pytest.mark.asyncio
async def test_upsert_profile_fields_disabled(disabled_env) -> None:
    assert await upsert_profile_fields("u", {"full_name": "x"}) is None


# ---------------------------------------------------------------------------
# Dataclass parsers: tolerate real Supabase row shapes.
# ---------------------------------------------------------------------------


def test_profile_from_row_parses_full_row() -> None:
    p = Profile.from_row(
        {
            "id": "uuid-1",
            "full_name": "Amir",
            "phone": "+8801700000000",
            "email": "amir@example.com",
            "preferred_language": "bn",
            "timezone": "Asia/Dhaka",
            "consent_recording": True,
            "consent_screener_history": False,
            "consent_family_extraction": False,
            "created_at": "2026-04-25T00:00:00Z",
            "updated_at": "2026-04-25T00:00:00Z",
        }
    )
    assert p.id == "uuid-1"
    assert p.preferred_language == "bn"
    assert p.consent_recording is True
    assert p.consent_screener_history is False


def test_profile_from_row_tolerates_minimal_row() -> None:
    p = Profile.from_row({"id": "uuid-1"})
    assert p.id == "uuid-1"
    assert p.preferred_language == "en"
    assert p.timezone == "UTC"
    assert p.consent_recording is False


def test_session_from_row_handles_null_arrays() -> None:
    s = Session.from_row(
        {
            "id": "sess-1",
            "user_id": "uuid-1",
            "agents_traversed": None,
            "metadata": None,
        }
    )
    assert s.agents_traversed == []
    assert s.metadata == {}


def test_screener_from_row_phq9_with_suicidal_ideation() -> None:
    s = Screener.from_row(
        {
            "id": "scr-1",
            "user_id": "uuid-1",
            "screener_type": "phq9",
            "responses": {"1": 3, "2": 2, "9": 2},
            "total_score": 7,
            "severity": "mild",
            "suicidal_ideation": True,
            "completed": True,
        }
    )
    assert s.screener_type == "phq9"
    assert s.responses == {"1": 3, "2": 2, "9": 2}
    assert s.suicidal_ideation is True


def test_safety_plan_from_row_defaults_arrays() -> None:
    sp = SafetyPlan.from_row(
        {
            "id": "sp-1",
            "user_id": "uuid-1",
            "version": 2,
            "is_active": True,
            "warning_signs": None,
            "coping_strategies": None,
            "people_to_contact": None,
            "means_to_remove": None,
        }
    )
    assert sp.is_active is True
    assert sp.warning_signs == []
    assert sp.coping_strategies == []
    assert sp.people_to_contact == []
    assert sp.means_to_remove == []


def test_appointment_from_row_minimal() -> None:
    a = Appointment.from_row(
        {
            "id": "apt-1",
            "user_id": "uuid-1",
            "provider_name": "Lifespring",
            "requested_start": "2026-05-07T14:00:00+06:00",
        }
    )
    assert a.duration_minutes == 30
    assert a.status == "requested"


def test_case_formulation_from_row_defaults_jsonb() -> None:
    cf = CaseFormulation.from_row(
        {
            "id": "cf-1",
            "user_id": "uuid-1",
            "version": 3,
            "is_active": True,
            "text": "Returning caller, anxiety from work...",
            "family_members": None,
            "trauma_timeline": None,
            "treatment_goals": None,
        }
    )
    assert cf.is_active is True
    assert cf.text.startswith("Returning")
    assert cf.known_people == []  # DB column is still family_members; attribute was renamed
    assert cf.trauma_timeline == []
    assert cf.treatment_goals == []


def test_message_from_row_with_similarity_from_rpc() -> None:
    m = Message.from_row(
        {
            "id": "msg-1",
            "session_id": "sess-1",
            "user_id": "uuid-1",
            "role": "user",
            "content": "I've been anxious",
            "similarity": 0.83,
        }
    )
    assert m.similarity == 0.83
    assert m.content == "I've been anxious"


@pytest.mark.asyncio
async def test_session_note_and_formulation_paths_disabled(disabled_env) -> None:
    import storage  # noqa: PLC0415

    assert await storage.insert_session_note(user_id="u", session_id="s", summary="x") is None
    assert await storage.list_session_notes("u") == []
    assert (
        await storage.set_formulation_if_current(
            user_id="u", text="t", known_people=[], note_ids=[]
        )
        is None
    )

