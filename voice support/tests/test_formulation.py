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
# generate_case_formulation — disabled / empty-input paths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_generate_returns_none_when_disabled(disabled_env) -> None:
    result = await formulation.generate_case_formulation(
        prior_formulation=None,
        messages=[{"role": "user", "content": "hi"}],
    )
    assert result is None


@pytest.mark.asyncio
async def test_generate_returns_none_with_no_inputs(disabled_env) -> None:
    # No prior formulation AND no messages — nothing meaningful to write.
    result = await formulation.generate_case_formulation(
        prior_formulation=None, messages=[]
    )
    assert result is None


@pytest.mark.asyncio
async def test_generate_returns_none_with_blank_prior_only(disabled_env) -> None:
    result = await formulation.generate_case_formulation(
        prior_formulation="   \n   ", messages=[]
    )
    assert result is None


# ---------------------------------------------------------------------------
# _build_formulation_prompt — pure function
# ---------------------------------------------------------------------------


def test_prompt_includes_prior_formulation_when_given() -> None:
    prompt = formulation._build_formulation_prompt(
        prior_formulation="Returning caller. Anxiety from work since Q3 2025.",
        messages=[],
        phq9=None,
        gad7=None,
        agents_traversed=None,
    )
    assert "PRIOR FORMULATION" in prompt
    assert "Anxiety from work since Q3 2025" in prompt


def test_prompt_marks_first_session_when_prior_missing() -> None:
    prompt = formulation._build_formulation_prompt(
        prior_formulation=None,
        messages=[{"role": "user", "content": "hi"}],
        phq9=None,
        gad7=None,
        agents_traversed=["therapist"],
    )
    assert "first session being formulated" in prompt


def test_prompt_renders_conversation_with_speaker_labels() -> None:
    prompt = formulation._build_formulation_prompt(
        prior_formulation=None,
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


def test_prompt_includes_completed_screeners() -> None:
    phq9 = PHQ9Result(responses={i: 2 for i in range(1, 10)}, completed=True)
    gad7 = GAD7Result(responses={i: 1 for i in range(1, 8)}, completed=True)
    prompt = formulation._build_formulation_prompt(
        prior_formulation=None,
        messages=[{"role": "user", "content": "hi"}],
        phq9=phq9,
        gad7=gad7,
        agents_traversed=None,
    )
    assert "PHQ-9 total: 18" in prompt
    assert "GAD-7 total: 7" in prompt
    # Severity labels are present.
    assert phq9.severity in prompt
    assert gad7.severity in prompt


def test_prompt_skips_incomplete_screeners() -> None:
    phq9 = PHQ9Result(responses={1: 1, 2: 1}, completed=False)
    prompt = formulation._build_formulation_prompt(
        prior_formulation=None,
        messages=[{"role": "user", "content": "hi"}],
        phq9=phq9,
        gad7=None,
        agents_traversed=None,
    )
    assert "PHQ-9" not in prompt
    assert "no screeners completed" in prompt


def test_prompt_includes_agents_traversed() -> None:
    prompt = formulation._build_formulation_prompt(
        prior_formulation=None,
        messages=[{"role": "user", "content": "hi"}],
        phq9=None,
        gad7=None,
        agents_traversed=["therapist", "crisis", "therapist"],
    )
    assert "therapist, crisis, therapist" in prompt


def test_prompt_truncates_long_messages() -> None:
    long_text = "x" * 5000
    prompt = formulation._build_formulation_prompt(
        prior_formulation=None,
        messages=[{"role": "user", "content": long_text}],
        phq9=None,
        gad7=None,
        agents_traversed=None,
    )
    # Single message is capped at _MAX_CHARS_PER_MESSAGE; an ellipsis appears.
    assert "…" in prompt
    assert long_text not in prompt


# ── _parse_json_array — tolerate fenced / prose-wrapped LLM replies ──────────

@pytest.mark.parametrize("raw,expected", [
    ('[{"name":"Rahim","relation":"brother","notes":""}]', [{"name": "Rahim", "relation": "brother", "notes": ""}]),
    ('```json\n[{"name":"Rahim"}]\n```', [{"name": "Rahim"}]),          # fenced with lang
    ('```\n[{"name":"Lamia"}]\n```', [{"name": "Lamia"}]),              # fenced, no lang
    ('Here are the people:\n[{"name":"Sara"}]', [{"name": "Sara"}]),   # prose prefix
    ('[]', []),                                                          # empty array
])
def test_parse_json_array_tolerant(raw, expected) -> None:
    assert formulation._parse_json_array(raw) == expected


@pytest.mark.parametrize("bad", ["", "null", "not json", "{}"])
def test_parse_json_array_rejects_non_arrays(bad) -> None:
    with pytest.raises(Exception):
        formulation._parse_json_array(bad)
