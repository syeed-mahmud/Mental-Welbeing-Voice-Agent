"""build_llm() provider selection. Offline: constructs clients, makes no calls."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest  # noqa: E402
from livekit.plugins import openai  # noqa: E402

from config.models import DEFAULT_LITELLM_BASE_URL, DEFAULT_LLM_LITELLM, build_llm  # noqa: E402


@pytest.fixture
def litellm_env(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "litellm")
    monkeypatch.setenv("LITELLM_API_KEY", "sk-test")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LITELLM_BASE_URL", raising=False)
    return monkeypatch


def test_litellm_defaults(litellm_env):
    llm = build_llm()
    assert isinstance(llm, openai.LLM)
    assert llm.model == DEFAULT_LLM_LITELLM
    assert str(llm._client.base_url).rstrip("/") == DEFAULT_LITELLM_BASE_URL


def test_litellm_custom_model_and_url(litellm_env):
    litellm_env.setenv("LLM_MODEL", "kensho-chat-fallback")
    litellm_env.setenv("LITELLM_BASE_URL", "https://gateway.example.com/")
    llm = build_llm()
    assert llm.model == "kensho-chat-fallback"
    assert str(llm._client.base_url).rstrip("/") == "https://gateway.example.com"


def test_litellm_requires_api_key(litellm_env):
    litellm_env.delenv("LITELLM_API_KEY")
    with pytest.raises(KeyError):
        build_llm()


def test_unknown_provider_lists_litellm(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "nope")
    with pytest.raises(ValueError, match="litellm"):
        build_llm()
