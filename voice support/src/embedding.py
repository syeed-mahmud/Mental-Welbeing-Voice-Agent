"""OpenAI embeddings for episodic memory.

Why a separate module from `storage/` and `livekit.plugins.openai`
-----------------------------------------------------------------
Storage is for Supabase IO. The LLM plugin is for chat completions, which
in this project go through OpenRouter (configured in config/models.py). The
OpenRouter endpoint historically does not support the embeddings API, so
embeddings call the OpenAI API directly.

This module is intentionally narrow: one async function `embed_texts` that
returns a list of vectors or `None`. Failures are silent (logged), so
session persistence never breaks if the embedding provider is unreachable.

Env vars
--------
- EMBEDDING_API_KEY     (optional, falls back to OPENAI_API_KEY)
- EMBEDDING_MODEL       (optional, default "text-embedding-3-small" — 1536 dims,
                         which is what messages.embedding is sized for)
- EMBEDDING_BASE_URL    (optional, default OpenAI's default)

If neither EMBEDDING_API_KEY nor OPENAI_API_KEY is set the module is
**disabled** — embed_texts returns None and persistence proceeds without
populating the vector column. A future backfill job can pick up the
unembedded rows.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

logger = logging.getLogger("voice-support.embedding")

# 1536-dim text-embedding-3-small matches the vector(1536) column in the
# messages table. If you change this, run a migration to resize the column.
DEFAULT_MODEL = "text-embedding-3-small"

# Embeddings API caps a single request at 2048 inputs and ~8000 tokens per
# input. For sessions with thousands of messages we batch; in practice a
# session has tens.
_BATCH_SIZE = 256

_client: Any = None
_client_lock = asyncio.Lock()
_disabled_logged = False


def _api_key() -> str | None:
    return os.getenv("EMBEDDING_API_KEY") or os.getenv("OPENAI_API_KEY")


def is_enabled() -> bool:
    """True when an API key is available. Cheap (no I/O)."""
    return bool(_api_key())


def _model() -> str:
    return os.getenv("EMBEDDING_MODEL") or DEFAULT_MODEL


async def _get_client() -> Any | None:
    global _client, _disabled_logged

    if _client is not None:
        return _client

    key = _api_key()
    if not key:
        if not _disabled_logged:
            logger.info(
                "embedding disabled — neither EMBEDDING_API_KEY nor "
                "OPENAI_API_KEY is set; messages will be persisted without "
                "vectors"
            )
            _disabled_logged = True
        return None

    async with _client_lock:
        if _client is not None:
            return _client
        try:
            from openai import AsyncOpenAI  # noqa: PLC0415
        except ImportError:
            logger.warning("openai package not installed; embedding disabled")
            return None

        kwargs: dict[str, Any] = {"api_key": key}
        if base_url := os.getenv("EMBEDDING_BASE_URL"):
            kwargs["base_url"] = base_url
        try:
            _client = AsyncOpenAI(**kwargs)
        except Exception as exc:  # noqa: BLE001
            logger.error("AsyncOpenAI client init failed: %s", exc)
            return None

    return _client


async def embed_texts(texts: list[str]) -> list[list[float]] | None:
    """Embed a list of strings. Returns one vector per input, in order.

    Returns None when:
      - embedding is disabled (no API key, openai package missing, or init
        failed), or
      - the API call itself raised — in which case the failure has already
        been logged and the caller should leave the rows un-embedded.

    Empty inputs (after stripping) are still embedded — the API accepts
    them and returns a zero-ish vector. We don't filter so the index of
    each returned vector aligns with its input position.
    """
    if not texts:
        return []

    client = await _get_client()
    if client is None:
        return None

    model = _model()
    out: list[list[float]] = []

    try:
        for start in range(0, len(texts), _BATCH_SIZE):
            batch = texts[start : start + _BATCH_SIZE]
            resp = await client.embeddings.create(model=model, input=batch)
            # Response data is in input order; trust position, not item.index.
            for item in resp.data:
                out.append(list(item.embedding))
    except Exception as exc:  # noqa: BLE001
        logger.warning("embed_texts(%d items) failed: %s", len(texts), exc)
        return None

    if len(out) != len(texts):
        logger.warning(
            "embed_texts: got %d vectors for %d inputs — dropping batch",
            len(out),
            len(texts),
        )
        return None

    return out
