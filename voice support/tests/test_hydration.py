"""Tests for src/agents/hydration.py — caller identification + userdata
hydration. No real Supabase required (storage layer's disabled-mode
covers the no-DB case)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents.hydration import (  # noqa: E402
    build_initial_chat_ctx,
    hydrate_userdata,
    identify_caller,
    note_agent_entry,
)
from config import SessionUserData  # noqa: E402


# ---------------------------------------------------------------------------
# identify_caller
# ---------------------------------------------------------------------------


def test_identify_caller_with_uuid_identity() -> None:
    p = SimpleNamespace(
        identity="11111111-2222-3333-4444-555555555555",
        metadata=None,
    )
    assert identify_caller(p) == "11111111-2222-3333-4444-555555555555"


def test_identify_caller_uuid_case_insensitive() -> None:
    p = SimpleNamespace(
        identity="AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE",
        metadata=None,
    )
    assert identify_caller(p) == "AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE"


def test_identify_caller_ignores_metadata_user_id() -> None:
    # metadata is client-settable — a valid UUID in it must NOT resolve
    # identity, or a forged participant could hydrate another user's data.
    p = SimpleNamespace(
        identity="<local-participant>",
        metadata='{"user_id": "11111111-2222-3333-4444-555555555555"}',
    )
    assert identify_caller(p) is None


def test_identify_caller_anonymous_console_test() -> None:
    p = SimpleNamespace(identity="<local-participant>", metadata=None)
    assert identify_caller(p) is None


def test_identify_caller_invalid_metadata_json() -> None:
    p = SimpleNamespace(identity="<local-participant>", metadata="not-json")
    assert identify_caller(p) is None


def test_identify_caller_metadata_without_user_id_key() -> None:
    p = SimpleNamespace(identity="<local-participant>", metadata='{"foo": "bar"}')
    assert identify_caller(p) is None


def test_identify_caller_metadata_with_non_uuid_user_id() -> None:
    p = SimpleNamespace(identity="x", metadata='{"user_id": "not-a-uuid"}')
    assert identify_caller(p) is None


def test_identify_caller_none_participant() -> None:
    assert identify_caller(None) is None


def test_identify_caller_strips_whitespace_in_identity() -> None:
    p = SimpleNamespace(
        identity="  11111111-2222-3333-4444-555555555555  ",
        metadata=None,
    )
    assert identify_caller(p) == "11111111-2222-3333-4444-555555555555"


# ---------------------------------------------------------------------------
# hydrate_userdata — disabled-storage path (no Supabase env vars)
# ---------------------------------------------------------------------------


@pytest.fixture
def disabled_env(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    import storage.supabase as sb

    sb._client = None
    sb._disabled_logged = False
    return monkeypatch


@pytest.mark.asyncio
async def test_hydrate_with_no_user_id_returns_default(disabled_env) -> None:
    ud = await hydrate_userdata(user_id=None)
    assert ud.user_id is None
    assert ud.case_formulation is None
    assert ud.caller_name is None


@pytest.mark.asyncio
async def test_hydrate_with_user_id_but_storage_disabled(disabled_env) -> None:
    ud = await hydrate_userdata(user_id="11111111-2222-3333-4444-555555555555")
    # Storage disabled — user_id is *not* set on userdata since we couldn't
    # actually verify the profile.
    assert ud.user_id is None
    assert ud.case_formulation is None


@pytest.mark.asyncio
async def test_hydrate_preserves_initial_userdata_fields(disabled_env) -> None:
    initial = SessionUserData(detected_language="bn", caller_name="prefilled")
    ud = await hydrate_userdata(user_id=None, initial=initial)
    assert ud.detected_language == "bn"
    assert ud.caller_name == "prefilled"


@pytest.mark.asyncio
async def test_hydrate_screeners_stay_none_when_disabled(disabled_env) -> None:
    ud = await hydrate_userdata(user_id="11111111-2222-3333-4444-555555555555")
    assert ud.last_phq9 is None
    assert ud.last_gad7 is None


# ---------------------------------------------------------------------------
# _latest_snapshot — pure parser, exercised with monkeypatched storage
# ---------------------------------------------------------------------------


from storage import Screener  # noqa: E402

from agents.hydration import _latest_snapshot  # noqa: E402


@pytest.mark.asyncio
async def test_latest_snapshot_returns_none_when_storage_returns_none(
    monkeypatch,
) -> None:
    async def fake_latest(user_id, screener_type):
        return None

    import agents.hydration as hyd

    monkeypatch.setattr(hyd.storage, "latest_screener", fake_latest)
    assert await _latest_snapshot("u", "phq9") is None


@pytest.mark.asyncio
async def test_latest_snapshot_converts_underscore_severity_to_human(
    monkeypatch,
) -> None:
    async def fake_latest(user_id, screener_type):
        return Screener(
            id="row-1",
            user_id=user_id,
            screener_type=screener_type,
            responses={"1": 2, "2": 2, "3": 2, "4": 2, "5": 2, "6": 2, "7": 2, "8": 2, "9": 0},
            total_score=16,
            severity="moderately_severe",
            suicidal_ideation=False,
            completed=True,
            session_id="sess-1",
            administered_at="2026-04-15T12:00:00Z",
        )

    import agents.hydration as hyd

    monkeypatch.setattr(hyd.storage, "latest_screener", fake_latest)
    snap = await _latest_snapshot("u", "phq9")
    assert snap is not None
    assert snap.total == 16
    # Underscore form in DB → human form on the agent side.
    assert snap.severity == "moderately severe"
    assert snap.administered_at == "2026-04-15T12:00:00Z"


@pytest.mark.asyncio
async def test_latest_snapshot_skips_incomplete_rows(monkeypatch) -> None:
    async def fake_latest(user_id, screener_type):
        return Screener(
            id="row-2",
            user_id=user_id,
            screener_type=screener_type,
            responses={"1": 1, "2": 1},
            total_score=None,
            severity=None,
            suicidal_ideation=None,
            completed=False,
            session_id="sess-1",
            administered_at="2026-04-15T12:00:00Z",
        )

    import agents.hydration as hyd

    monkeypatch.setattr(hyd.storage, "latest_screener", fake_latest)
    assert await _latest_snapshot("u", "phq9") is None


# ---------------------------------------------------------------------------
# build_initial_chat_ctx
# ---------------------------------------------------------------------------


def test_build_initial_chat_ctx_empty_for_new_caller() -> None:
    ud = SessionUserData()
    ctx = build_initial_chat_ctx(ud)
    # ChatContext should be empty — no system messages.
    assert len([i for i in ctx.items if i.type == "message"]) == 0


def test_build_initial_chat_ctx_includes_name_only() -> None:
    ud = SessionUserData(caller_name="Amir")
    ctx = build_initial_chat_ctx(ud)
    msgs = [i for i in ctx.items if i.type == "message"]
    assert len(msgs) == 1
    content = msgs[0].text_content
    assert "Amir" in content


def test_build_initial_chat_ctx_includes_formulation() -> None:
    ud = SessionUserData(
        caller_name="Amir",
        case_formulation="Returning caller. Anxiety from work since Q3 2025.",
    )
    ctx = build_initial_chat_ctx(ud)
    msgs = [i for i in ctx.items if i.type == "message"]
    assert len(msgs) == 1
    content = msgs[0].text_content
    assert "Amir" in content
    assert "Anxiety from work" in content
    assert "do NOT recite" in content  # the warning to the LLM


def test_build_initial_chat_ctx_includes_recent_summary() -> None:
    ud = SessionUserData(
        caller_name="Amir",
        case_formulation="Some formulation",
        recent_sessions_summary="Recent sessions:\n  • last week: anxiety; therapist",
    )
    ctx = build_initial_chat_ctx(ud)
    msgs = [i for i in ctx.items if i.type == "message"]
    assert len(msgs) == 1
    content = msgs[0].text_content
    assert "Recent sessions" in content


def test_build_initial_chat_ctx_includes_prior_scores() -> None:
    from config import ScreenerSnapshot  # noqa: PLC0415

    ud = SessionUserData(
        caller_name="Amir",
        last_phq9=ScreenerSnapshot(
            total=14, severity="moderate", administered_at="2026-04-01T10:00:00Z"
        ),
        last_gad7=ScreenerSnapshot(
            total=8, severity="mild", administered_at="2026-04-01T10:05:00Z"
        ),
    )
    ctx = build_initial_chat_ctx(ud)
    msgs = [i for i in ctx.items if i.type == "message"]
    assert len(msgs) == 1
    content = msgs[0].text_content
    assert "PHQ-9 (depression): total 14" in content
    assert "moderate range" in content
    assert "GAD-7 (anxiety): total 8" in content
    assert "mild range" in content
    assert "do not recite unprompted" in content


def test_build_initial_chat_ctx_no_score_section_when_absent() -> None:
    ud = SessionUserData(caller_name="Amir")
    ctx = build_initial_chat_ctx(ud)
    msgs = [i for i in ctx.items if i.type == "message"]
    assert len(msgs) == 1
    assert "PHQ-9" not in msgs[0].text_content
    assert "GAD-7" not in msgs[0].text_content


# ---------------------------------------------------------------------------
# note_agent_entry
# ---------------------------------------------------------------------------


def test_note_agent_entry_appends_first_time() -> None:
    ud = SessionUserData()
    note_agent_entry(ud, "therapist")
    assert ud.agents_traversed == ["therapist"]


def test_note_agent_entry_idempotent_consecutive() -> None:
    ud = SessionUserData()
    note_agent_entry(ud, "therapist")
    note_agent_entry(ud, "therapist")
    note_agent_entry(ud, "therapist")
    assert ud.agents_traversed == ["therapist"]


def test_note_agent_entry_appends_after_handoff() -> None:
    ud = SessionUserData()
    note_agent_entry(ud, "therapist")
    note_agent_entry(ud, "crisis")
    note_agent_entry(ud, "therapist")  # back to therapist
    assert ud.agents_traversed == ["therapist", "crisis", "therapist"]


def test_note_agent_entry_full_mesh_journey() -> None:
    ud = SessionUserData()
    note_agent_entry(ud, "therapist")
    note_agent_entry(ud, "psychologist")
    note_agent_entry(ud, "crisis")
    note_agent_entry(ud, "mindfulness")
    note_agent_entry(ud, "therapist")
    assert ud.agents_traversed == [
        "therapist",
        "psychologist",
        "crisis",
        "mindfulness",
        "therapist",
    ]


# ---------------------------------------------------------------------------
# _recover_formulation — call start after a session deletion
# ---------------------------------------------------------------------------


def _notes(*summaries):
    from storage import SessionNote  # noqa: PLC0415

    return [
        SessionNote(id=f"n{i}", session_id=f"s{i}", user_id="u", summary=s,
                    people=[{"name": f"P{i}", "relation": "friend"}])
        for i, s in enumerate(summaries)
    ]


@pytest.mark.asyncio
async def test_recover_returns_none_without_notes(monkeypatch) -> None:
    import storage  # noqa: PLC0415
    from agents import hydration  # noqa: PLC0415
    from config import SessionUserData  # noqa: PLC0415

    async def no_notes(uid):
        return []

    monkeypatch.setattr(storage, "list_session_notes", no_notes)
    ud = SessionUserData()
    assert await hydration._recover_formulation("u", ud) is None
    assert ud.case_formulation is None


@pytest.mark.asyncio
async def test_recover_uses_rebuilt_formulation_when_fast(monkeypatch) -> None:
    import storage  # noqa: PLC0415
    from agents import hydration, persistence  # noqa: PLC0415
    from config import SessionUserData  # noqa: PLC0415

    sentinel = object()

    async def notes(uid):
        return _notes("a")

    async def rebuild(uid):
        return True

    async def active(uid):
        return sentinel

    monkeypatch.setattr(storage, "list_session_notes", notes)
    monkeypatch.setattr(persistence, "rebuild_aggregate", rebuild)
    monkeypatch.setattr(storage, "get_active_formulation", active)
    assert await hydration._recover_formulation("u", SessionUserData()) is sentinel


@pytest.mark.asyncio
async def test_recover_falls_back_to_recent_notes_when_slow(monkeypatch) -> None:
    import asyncio  # noqa: PLC0415

    import storage  # noqa: PLC0415
    from agents import hydration, persistence  # noqa: PLC0415
    from config import SessionUserData  # noqa: PLC0415

    async def notes(uid):
        return _notes(*[f"note {i}" for i in range(8)])

    async def slow_rebuild(uid):
        await asyncio.sleep(10)
        return True

    monkeypatch.setattr(storage, "list_session_notes", notes)
    monkeypatch.setattr(persistence, "rebuild_aggregate", slow_rebuild)
    monkeypatch.setattr(hydration, "_REBUILD_WAIT_SECONDS", 0.05)

    ud = SessionUserData()
    assert await hydration._recover_formulation("u", ud) is None
    # Only the most recent _FALLBACK_NOTES notes, oldest first.
    assert "note 3" in ud.case_formulation and "note 7" in ud.case_formulation
    assert "note 2" not in ud.case_formulation
    assert len(ud.known_people) == 8
