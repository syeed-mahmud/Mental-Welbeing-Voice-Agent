"""Tests for src/agents/formulation.py — disabled-mode behavior + the
prompt builder. Real LLM calls would need a live API key and are out of
scope here."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents import formulation  # noqa: E402
from agents.tasks.gad7 import GAD7Result  # noqa: E402
from agents.tasks.phq9 import PHQ9Result  # noqa: E402


@pytest.fixture
def disabled_env(monkeypatch):
    monkeypatch.delenv("FORMULATION_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("FORMULATION_BASE_URL", raising=False)
    monkeypatch.delenv("FORMULATION_MODEL", raising=False)
    monkeypatch.delenv("FORMULATION_PROVIDER", raising=False)
    return monkeypatch


# ---------------------------------------------------------------------------
# is_enabled
# ---------------------------------------------------------------------------


def test_is_enabled_false_without_keys(disabled_env) -> None:
    assert formulation.is_enabled() is False


def test_is_enabled_with_formulation_key(monkeypatch) -> None:
    monkeypatch.setenv("FORMULATION_API_KEY", "sk-test")
    assert formulation.is_enabled() is True


def test_is_enabled_falls_back_to_openai_key(monkeypatch) -> None:
    monkeypatch.delenv("FORMULATION_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert formulation.is_enabled() is True


# ---------------------------------------------------------------------------
# generate_session_note / generate_aggregate_formulation — disabled paths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_session_note_returns_none_when_disabled(disabled_env) -> None:
    result = await formulation.generate_session_note(
        messages=[{"role": "user", "content": "hi"}],
    )
    assert result is None


@pytest.mark.asyncio
async def test_session_note_returns_none_with_no_messages(monkeypatch) -> None:
    monkeypatch.setenv("FORMULATION_API_KEY", "sk-test")
    assert await formulation.generate_session_note(messages=[]) is None


@pytest.mark.asyncio
async def test_aggregate_returns_none_when_disabled(disabled_env) -> None:
    assert await formulation.generate_aggregate_formulation(["a note"]) is None


@pytest.mark.asyncio
async def test_aggregate_returns_none_with_no_notes(monkeypatch) -> None:
    monkeypatch.setenv("FORMULATION_API_KEY", "sk-test")
    assert await formulation.generate_aggregate_formulation([]) is None
    assert await formulation.generate_aggregate_formulation(["", "   "]) is None


@pytest.mark.asyncio
async def test_aggregate_map_reduces_when_notes_exceed_chunk(monkeypatch) -> None:
    """More than _AGG_CHUNK notes → each chunk condensed first, then one
    final call over the condensed paragraphs. Verified by counting calls
    and checking the final call never sees raw notes."""
    monkeypatch.setenv("FORMULATION_API_KEY", "sk-test")
    monkeypatch.setattr(formulation, "_AGG_CHUNK", 3)
    calls: list[tuple[str, str]] = []

    async def fake_chat(system, user, **_):
        calls.append((system, user))
        if system is formulation.AGGREGATE_CHUNK_SYSTEM:
            return f"condensed({user.count('Session ')})"
        return "FINAL"

    monkeypatch.setattr(formulation, "_chat", fake_chat)
    notes = [f"note {i}" for i in range(7)]  # 7 notes, chunk 3 → 3 chunks → 1 reduce
    assert await formulation.generate_aggregate_formulation(notes) == "FINAL"
    systems = [c[0] for c in calls]
    assert systems.count(formulation.AGGREGATE_CHUNK_SYSTEM) == 3
    assert systems[-1] is formulation.AGGREGATE_SYSTEM
    final_user = calls[-1][1]
    assert "note 0" not in final_user
    assert "condensed(3)" in final_user and "condensed(1)" in final_user


@pytest.mark.asyncio
async def test_aggregate_single_call_under_chunk(monkeypatch) -> None:
    monkeypatch.setenv("FORMULATION_API_KEY", "sk-test")
    calls: list[str] = []

    async def fake_chat(system, user, **_):
        calls.append(system)
        return "F"

    monkeypatch.setattr(formulation, "_chat", fake_chat)
    assert await formulation.generate_aggregate_formulation(["a", "b"]) == "F"
    assert calls == [formulation.AGGREGATE_SYSTEM]


# ---------------------------------------------------------------------------
# _build_session_note_prompt — pure function; must never see prior notes
# ---------------------------------------------------------------------------


def test_note_prompt_renders_conversation_with_speaker_labels() -> None:
    prompt = formulation._build_session_note_prompt(
        messages=[
            {"role": "user", "content": "I've been anxious"},
            {"role": "assistant", "content": "Tell me more about that"},
        ],
        phq9=None,
        gad7=None,
        agents_traversed=None,
    )
    assert "Caller: I've been anxious" in prompt
    assert "Counselor: Tell me more about that" in prompt
    # Per-session note must be built from this session alone.
    assert "PRIOR FORMULATION" not in prompt


def test_note_prompt_includes_completed_screeners() -> None:
    phq9 = PHQ9Result(responses={i: 2 for i in range(1, 10)}, completed=True)
    gad7 = GAD7Result(responses={i: 1 for i in range(1, 8)}, completed=True)
    prompt = formulation._build_session_note_prompt(
        messages=[{"role": "user", "content": "hi"}],
        phq9=phq9,
        gad7=gad7,
        agents_traversed=["therapist", "psychologist"],
    )
    assert "PHQ-9 total: 18" in prompt
    assert "GAD-7 total: 7" in prompt
    assert phq9.severity in prompt
    assert gad7.severity in prompt
    assert "therapist, psychologist" in prompt


def test_note_prompt_skips_incomplete_screeners() -> None:
    phq9 = PHQ9Result(responses={1: 2}, completed=False)
    prompt = formulation._build_session_note_prompt(
        messages=[{"role": "user", "content": "hi"}],
        phq9=phq9,
        gad7=None,
        agents_traversed=None,
    )
    assert "PHQ-9" not in prompt
    assert "no screeners completed" in prompt


def test_note_prompt_truncates_long_messages() -> None:
    long_text = "x" * 5000
    prompt = formulation._build_session_note_prompt(
        messages=[{"role": "user", "content": long_text}],
        phq9=None,
        gad7=None,
        agents_traversed=None,
    )
    assert "…" in prompt
    assert long_text not in prompt


# ---------------------------------------------------------------------------
# _build_aggregate_prompt / merge_people — pure
# ---------------------------------------------------------------------------


def test_aggregate_prompt_numbers_notes_oldest_first() -> None:
    prompt = formulation._build_aggregate_prompt(["first call", "second call"])
    assert prompt.index("Session 1: first call") < prompt.index("Session 2: second call")
    assert "2 sessions" in prompt


def test_merge_people_unions_by_name_case_insensitive() -> None:
    merged = formulation.merge_people([
        [{"name": "Karim", "relation": "father", "notes": "drinks"}],
        [{"name": "karim", "relation": "", "notes": "left last year"},
         {"name": "Rina", "relation": "partner", "notes": ""}],
        [{"name": "", "relation": "x"}],
    ])
    assert [p["name"] for p in merged] == ["Karim", "Rina"]
    assert merged[0]["relation"] == "father"
    assert merged[0]["notes"] == "drinks; left last year"


# ---------------------------------------------------------------------------
# Edge Function prompt copy must match this module
# ---------------------------------------------------------------------------


def test_edge_function_prompts_in_sync() -> None:
    import importlib.util  # noqa: PLC0415

    gen_path = Path(__file__).resolve().parent.parent / "scripts" / "gen_edge_prompts.py"
    spec = importlib.util.spec_from_file_location("gen_edge_prompts", gen_path)
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    assert gen.TARGET.exists(), "run scripts/gen_edge_prompts.py"
    assert gen.TARGET.read_text(encoding="utf-8") == gen.render(), (
        "Edge Function prompts are stale: run scripts/gen_edge_prompts.py"
    )
