"""Tests for recall_episodic_memory — exercises the pure _recall_memory
helper so we can verify behavior without spinning up an Agent + RunContext.
The function_tool wrapper is one line of glue and not separately tested."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents.tools import _recall_memory  # noqa: E402
from storage import Message  # noqa: E402


@pytest.fixture
def disabled_env(monkeypatch):
    """Both storage and embedding disabled — the most common dev/test
    state. Resets module-level lazy clients so prior tests don't leak."""
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.delenv("EMBEDDING_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    import embedding as emb
    import storage.supabase as sb

    sb._client = None
    sb._disabled_logged = False
    emb._client = None
    emb._disabled_logged = False
    return monkeypatch


@pytest.fixture
def enabled_env(monkeypatch):
    """Pretend storage + embedding are configured. We never actually hit a
    network — match_messages and embed_texts are monkeypatched per test."""
    monkeypatch.setenv("SUPABASE_URL", "https://fake.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-key")
    monkeypatch.setenv("EMBEDDING_API_KEY", "sk-fake")
    return monkeypatch


# ---------------------------------------------------------------------------
# guard rails
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_anonymous_caller_returns_no_memory_message(disabled_env) -> None:
    out = await _recall_memory(user_id=None, query="anything")
    assert "anonymous" in out.lower()


@pytest.mark.asyncio
async def test_disabled_storage_returns_not_configured(disabled_env, monkeypatch) -> None:
    # User is identified but storage is off.
    out = await _recall_memory(
        user_id="11111111-2222-3333-4444-555555555555", query="anything"
    )
    assert "not configured" in out.lower()


@pytest.mark.asyncio
async def test_empty_query_returns_empty_query_message(enabled_env) -> None:
    out = await _recall_memory(
        user_id="11111111-2222-3333-4444-555555555555", query="   "
    )
    assert "empty" in out.lower()


@pytest.mark.asyncio
async def test_embedding_failure_returns_failure_message(
    enabled_env, monkeypatch
) -> None:
    import agents.tools as tools

    async def fake_embed(texts):
        return None  # simulates embedding API error

    async def fake_match(*args, **kwargs):
        return []

    monkeypatch.setattr(tools.embedding, "embed_texts", fake_embed)
    monkeypatch.setattr(tools.storage, "match_messages", fake_match)

    out = await _recall_memory(
        user_id="11111111-2222-3333-4444-555555555555", query="father's illness"
    )
    assert "failed" in out.lower()


@pytest.mark.asyncio
async def test_no_matches_returns_nothing_similar(enabled_env, monkeypatch) -> None:
    import agents.tools as tools

    async def fake_embed(texts):
        return [[0.0] * 1536]

    async def fake_match(*args, **kwargs):
        return []

    monkeypatch.setattr(tools.embedding, "embed_texts", fake_embed)
    monkeypatch.setattr(tools.storage, "match_messages", fake_match)

    out = await _recall_memory(
        user_id="11111111-2222-3333-4444-555555555555", query="anything"
    )
    assert "nothing similar" in out.lower()


# ---------------------------------------------------------------------------
# happy path — formatted output
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_returns_formatted_excerpts_on_success(
    enabled_env, monkeypatch
) -> None:
    import agents.tools as tools

    async def fake_embed(texts):
        return [[0.0] * 1536]

    async def fake_match(user_id, query_embedding, *, match_count=5, min_similarity=0.7):
        return [
            Message(
                id="m1",
                session_id="s1",
                user_id=user_id,
                role="user",
                content="My father drank, and one night he just left",
                similarity=0.91,
                created_at="2026-03-15T18:42:00Z",
            ),
            Message(
                id="m2",
                session_id="s1",
                user_id=user_id,
                role="assistant",
                content="That sounds like a moment that has stayed with you",
                similarity=0.84,
                created_at="2026-03-15T18:43:10Z",
            ),
        ]

    monkeypatch.setattr(tools.embedding, "embed_texts", fake_embed)
    monkeypatch.setattr(tools.storage, "match_messages", fake_match)

    out = await _recall_memory(
        user_id="11111111-2222-3333-4444-555555555555",
        query="father's drinking and the night he left",
    )

    assert "Prior exchanges" in out
    assert "Caller: My father drank" in out
    assert "Counselor: That sounds like a moment" in out
    assert "[2026-03-15]" in out
    # Anti-fishing reminder is appended.
    assert "Paraphrase" in out


@pytest.mark.asyncio
async def test_long_excerpts_are_truncated(enabled_env, monkeypatch) -> None:
    import agents.tools as tools

    long_text = "x" * 1000

    async def fake_embed(texts):
        return [[0.0] * 1536]

    async def fake_match(user_id, query_embedding, *, match_count=5, min_similarity=0.7):
        return [
            Message(
                id="m1",
                session_id="s1",
                user_id=user_id,
                role="user",
                content=long_text,
                similarity=0.9,
                created_at="2026-03-15T18:42:00Z",
            )
        ]

    monkeypatch.setattr(tools.embedding, "embed_texts", fake_embed)
    monkeypatch.setattr(tools.storage, "match_messages", fake_match)

    out = await _recall_memory(
        user_id="11111111-2222-3333-4444-555555555555",
        query="anything",
    )
    # Original wasn't preserved; ellipsis appears.
    assert long_text not in out
    assert "…" in out
