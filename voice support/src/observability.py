"""Latency observability for the voice pipeline.

Logs real per-turn end-to-end latency (time from the caller finishing
speaking to the agent starting its reply) plus the LLM/TTS breakdown, and a
per-session summary at shutdown. Pure logging — no behavior change.

Gated by the LATENCY_METRICS env var (default on; set to "0" to silence).
This is the canonical source for "current pipeline latency": ChatMessage
.metrics.e2e_latency, surfaced by the SDK for every assistant turn.
"""

from __future__ import annotations

import logging
import os
import statistics

from livekit.agents import AgentSession, ConversationItemAddedEvent, JobContext
from livekit.agents.llm import ChatMessage

logger = logging.getLogger("voice-support.latency")

_ENABLED = os.getenv("LATENCY_METRICS", "1").strip().lower() in ("1", "true", "yes")


def attach_latency_metrics(session: AgentSession, ctx: JobContext) -> None:
    """Wire per-turn latency logging + a shutdown summary onto a session.

    No-op when LATENCY_METRICS is disabled. Safe on every code path —
    only reads metrics the SDK already computes and emits log lines."""
    if not _ENABLED:
        return

    samples: list[float] = []

    @session.on("conversation_item_added")
    def _on_item(ev: ConversationItemAddedEvent) -> None:
        item = ev.item
        if not isinstance(item, ChatMessage):
            return
        m = item.metrics or {}
        if item.role == "user":
            # STT side of the turn: final transcript delay and end-of-turn
            # (VAD + turn detector) delay, both measured from end of speech.
            if m.get("end_of_turn_delay") is not None:
                logger.info(
                    "user turn timing",
                    extra={
                        "stt_final_ms": round((m.get("transcription_delay") or 0) * 1000),
                        "end_of_turn_ms": round(m["end_of_turn_delay"] * 1000),
                        # Time in on_user_turn_completed, mostly the crisis
                        # safety check (agents/safety_check.py).
                        "turn_hook_ms": round((m.get("on_user_turn_completed_delay") or 0) * 1000),
                    },
                )
            return
        if item.role != "assistant":
            return
        e2e = m.get("e2e_latency")
        if e2e is None:
            return
        samples.append(e2e)
        logger.info(
            "turn latency",
            extra={
                "e2e_latency_ms": round(e2e * 1000),
                "llm_ttft_ms": round((m.get("llm_node_ttft") or 0) * 1000),
                "tts_ttfb_ms": round((m.get("tts_node_ttfb") or 0) * 1000),
            },
        )

    async def _summary() -> None:
        if not samples:
            logger.info("session latency summary: no assistant turns measured")
            return
        s = sorted(samples)
        pct = lambda q: s[min(len(s) - 1, int(q * len(s)))]  # noqa: E731
        logger.info(
            "session latency summary",
            extra={
                "turns": len(s),
                "e2e_p50_ms": round(pct(0.50) * 1000),
                "e2e_p95_ms": round(pct(0.95) * 1000),
                "e2e_max_ms": round(s[-1] * 1000),
                "e2e_mean_ms": round(statistics.mean(s) * 1000),
            },
        )

    ctx.add_shutdown_callback(_summary)
