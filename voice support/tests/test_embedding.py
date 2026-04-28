"""Tests for src/embedding.py — disabled-mode behavior. Real OpenAI
embedding tests would need a live API key and are out of scope here."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import embedding  # noqa: E402


@pytest.fixture
def disabled_env(monkeypatch):
    monkeypatch.delenv("EMBEDDING_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("EMBEDDING_BASE_URL", raising=False)
    embedding._client = None
    embedding._disabled_logged = False
    return monkeypatch


def test_is_enabled_false_without_keys(disabled_env) -> None:
    assert embedding.is_enabled() is False


def test_is_enabled_true_with_embedding_key(monkeypatch) -> None:
    monkeypatch.setenv("EMBEDDING_API_KEY", "sk-test")
    assert embedding.is_enabled() is True


def test_is_enabled_true_with_openai_key_fallback(monkeypatch) -> None:
    monkeypatch.delenv("EMBEDDING_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert embedding.is_enabled() is True


@pytest.mark.asyncio
async def test_embed_texts_disabled_returns_none(disabled_env) -> None:
    result = await embedding.embed_texts(["hello world"])
    assert result is None


@pytest.mark.asyncio
async def test_embed_texts_empty_input_returns_empty_list(disabled_env) -> None:
    # Empty input bypasses the API entirely.
    result = await embedding.embed_texts([])
    assert result == []
