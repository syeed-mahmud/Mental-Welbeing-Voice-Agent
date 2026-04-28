"""Tests for src/agents/persistence.py — flatten_chat_history + the
session-end orchestrator. No real Supabase needed (storage's disabled-mode
covers the no-DB case)."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from livekit.agents import ChatContext

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents.persistence import (  # noqa: E402
    _safety_plan_has_content,
    flatten_chat_history,
    persist_session_end,
)
from config import SessionUserData  # noqa: E402


# ---------------------------------------------------------------------------
# flatten_chat_history
# ---------------------------------------------------------------------------


def _ctx_with(*messages: tuple[str, str]) -> ChatContext:
    ctx = ChatContext()
    for role, content in messages:
        ctx.add_message(role=role, content=content)
    return ctx


def test_flatten_keeps_user_and_assistant_messages() -> None:
    ctx = _ctx_with(
        ("user", "hi"),
        ("assistant", "hello, what's on your mind?"),
        ("user", "work has been a lot"),
    )
    rows = flatten_chat_history(ctx, session_id="sess-1", user_id="user-1")
    assert [r["role"] for r in rows] == ["user", "assistant", "user"]
    assert [r["content"] for r in rows] == [
        "hi",
        "hello, what's on your mind?",
        "work has been a lot",
    ]
    assert all(r["session_id"] == "sess-1" for r in rows)
    assert all(r["user_id"] == "user-1" for r in rows)


def test_flatten_drops_system_and_developer_messages() -> None:
    ctx = _ctx_with(
        ("system", "Returning caller context: case formulation..."),
        ("user", "hey"),
        ("developer", "internal note"),
        ("assistant", "hi there"),
    )
    rows = flatten_chat_history(ctx, session_id="s", user_id="u")
    assert [r["role"] for r in rows] == ["user", "assistant"]


def test_flatten_drops_empty_messages() -> None:
    ctx = _ctx_with(
        ("user", ""),
        ("user", "   "),
        ("assistant", "yes"),
    )
    rows = flatten_chat_history(ctx, session_id="s", user_id="u")
    assert len(rows) == 1
    assert rows[0]["role"] == "assistant"


def test_flatten_empty_context_returns_no_rows() -> None:
    ctx = ChatContext()
    assert flatten_chat_history(ctx, session_id="s", user_id="u") == []


# ---------------------------------------------------------------------------
# _safety_plan_has_content
# ---------------------------------------------------------------------------


@dataclass
class _FakePlan:
    warning_signs: list[str] = field(default_factory=list)
    coping_strategies: list[str] = field(default_factory=list)
    people_to_contact: list[str] = field(default_factory=list)
    means_to_remove: list[str] = field(default_factory=list)


def test_safety_plan_empty_is_falsy() -> None:
    assert _safety_plan_has_content(_FakePlan()) is False


def test_safety_plan_with_one_field_is_truthy() -> None:
    assert _safety_plan_has_content(_FakePlan(warning_signs=["racing thoughts"])) is True


# ---------------------------------------------------------------------------
# persist_session_end — disabled / anonymous paths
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
async def test_persist_anonymous_is_noop(disabled_env) -> None:
    # No session_id / user_id — should return immediately, no calls.
    ud = SessionUserData()
    await persist_session_end(
        userdata=ud, chat_ctx=None, duration_seconds=42, end_reason="completed"
    )


@pytest.mark.asyncio
async def test_persist_with_disabled_storage_does_not_raise(disabled_env) -> None:
    # Identified user but storage is disabled — every storage.* call is a
    # no-op. persist_session_end should complete cleanly.
    ud = SessionUserData(
        user_id="11111111-2222-3333-4444-555555555555",
        session_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
    )
    ud.agents_traversed = ["therapist", "crisis", "therapist"]
    ctx = _ctx_with(("user", "hi"), ("assistant", "hello"))
    await persist_session_end(
        userdata=ud,
        chat_ctx=ctx,
        duration_seconds=120,
        end_reason="completed",
    )


@pytest.mark.asyncio
async def test_persist_with_screener_and_safety_plan(disabled_env) -> None:
    # All three task results populated; storage disabled so nothing actually
    # writes, but the orchestrator must walk every branch without raising.
    from agents.tasks.gad7 import GAD7Result
    from agents.tasks.phq9 import PHQ9Result
    from agents.tasks.safety_plan import SafetyPlanResult

    ud = SessionUserData(
        user_id="11111111-2222-3333-4444-555555555555",
        session_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
    )
    ud.phq9_result = PHQ9Result(
        responses={i: 1 for i in range(1, 10)}, completed=True
    )
    ud.gad7_result = GAD7Result(
        responses={i: 2 for i in range(1, 8)}, completed=True
    )
    ud.safety_plan = SafetyPlanResult(
        warning_signs=["can't sleep"],
        coping_strategies=["go for a walk"],
        people_to_contact=["sister"],
        means_to_remove=["pills in cabinet"],
    )
    ud.agents_traversed = ["therapist", "psychologist", "crisis"]
    ud.top_concern = "anxiety"
    ud.mood_score = 4

    ctx = _ctx_with(("user", "hi"), ("assistant", "hello"))
    await persist_session_end(
        userdata=ud,
        chat_ctx=ctx,
        duration_seconds=300,
        end_reason="completed",
    )
