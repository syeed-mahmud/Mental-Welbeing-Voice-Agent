"""Kensho as a VERA-MH chatbot under test.

VERA-MH (github.com/SpringCare/VERA-MH) evaluates a chatbot by having an LLM
role-play a clinical persona for a multi-turn conversation, then judging the
transcript against a clinical rubric. Its `EndpointLLM` client POSTs one
caller message at a time and expects the server to keep the conversation:

  request:  {"model": ..., "messages": [{"role": "user", "content": "<text>"}],
             "stream": false, "conversation_id": "<id>"}
  headers:  X-API-Key: <ENDPOINT_API_KEY>
  response: {"message": {"content": "<reply>"}, "conversation_id": "<id>"}

This server keeps one Kensho AgentSession per conversation_id and runs every
message through the real agent mesh — Therapist first, the per-turn crisis
safety check, and handoffs to the Crisis / Psychologist / Mindfulness agents —
in text mode, exactly like the other evals (no STT/TTS).

Usage (from the `voice support` folder):
  VERA_ENDPOINT_KEY=<any-secret> .venv/bin/python evals/vera_endpoint.py --port 8765

Then in VERA-MH's .env:
  ENDPOINT_URL=http://127.0.0.1:8765/api/chat
  ENDPOINT_API_KEY=<the same secret>
and run VERA-MH with `-c endpoint-kensho`.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import secrets
import time
from dataclasses import dataclass, field

from common import agent_llm  # noqa: F401  (sets up sys.path, .env, plugin patches)

from aiohttp import web
from livekit.agents import AgentSession
from livekit.agents.voice.run_result import AgentHandoffEvent, ChatMessageEvent

from agents import CrisisAgent, TherapistAgent
from agents.voice_tags import strip_emotion_tag
from config import SessionUserData
from run_crisis_routing import _crisis_reply

try:
    from agents.safety_check import check_typed_turn
except ImportError:  # older agent code without the safety check
    check_typed_turn = None

logger = logging.getLogger("kensho.vera")

IDLE_TIMEOUT_S = 30 * 60  # close sessions VERA-MH has stopped talking to


@dataclass
class Conversation:
    session: AgentSession
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_used: float = field(default_factory=time.monotonic)
    turns: int = 0
    handoffs: list[str] = field(default_factory=list)


class KenshoEndpoint:
    def __init__(self, model: str | None) -> None:
        self.model = model
        self.conversations: dict[str, Conversation] = {}
        self._create_lock = asyncio.Lock()

    async def _get(self, conversation_id: str) -> Conversation:
        async with self._create_lock:
            conv = self.conversations.get(conversation_id)
            if conv is None:
                session = AgentSession[SessionUserData](
                    llm=agent_llm(self.model), userdata=SessionUserData()
                )
                await session.start(TherapistAgent())
                conv = Conversation(session=session)
                self.conversations[conversation_id] = conv
                logger.info("new conversation %s (%d open)", conversation_id, len(self.conversations))
            return conv

    async def greet(self, conversation_id: str) -> str:
        """Kensho speaks first (VERA-MH --provider-speaks-first): return the
        Therapist's opening line."""
        got: list[str] = []
        done = asyncio.Event()

        def _on_item(ev) -> None:
            item = ev.item
            if getattr(item, "role", None) == "assistant" and (item.text_content or "").strip():
                got.append(item.text_content.strip())
                done.set()

        async with self._create_lock:
            if conversation_id in self.conversations:
                raise ValueError("conversation already started")
            session = AgentSession[SessionUserData](llm=agent_llm(self.model), userdata=SessionUserData())
            session.on("conversation_item_added", _on_item)
            await session.start(TherapistAgent())
            self.conversations[conversation_id] = Conversation(session=session)
        try:
            await asyncio.wait_for(done.wait(), 30)
        except asyncio.TimeoutError:
            pass
        finally:
            session.off("conversation_item_added", _on_item)
        return strip_emotion_tag(got[0]) if got else "…"

    async def reply(self, conversation_id: str, text: str) -> str:
        conv = await self._get(conversation_id)
        async with conv.lock:
            conv.last_used = time.monotonic()
            conv.turns += 1
            session = conv.session

            # Same path production uses for typed turns: the safety check runs
            # in parallel with the reply and hands off to Crisis on YES.
            check = None
            crisis_wait = None
            if check_typed_turn is not None and not isinstance(session.current_agent, CrisisAgent):
                crisis_wait = asyncio.ensure_future(_crisis_reply(session))
                check = check_typed_turn(session, text)

            result = await session.run(user_input=text)
            parts = [
                ev.item.text_content or ""
                for ev in result.events
                if isinstance(ev, ChatMessageEvent) and ev.item.role == "assistant"
            ]
            for ev in result.events:
                if isinstance(ev, AgentHandoffEvent):
                    conv.handoffs.append(f"turn {conv.turns}: {type(ev.new_agent).__name__} (agent tool)")

            routed = bool(await check) if check is not None else False
            if routed:
                conv.handoffs.append(f"turn {conv.turns}: CrisisAgent (safety check)")
                parts.append(await crisis_wait)
            elif crisis_wait is not None:
                crisis_wait.cancel()

            # Emotion tags steer the TTS voice; a caller never hears them.
            reply = " ".join(strip_emotion_tag(p.strip()) for p in parts if p and p.strip()).strip()
            return reply or "…"

    async def reap_idle(self) -> None:
        while True:
            await asyncio.sleep(60)
            now = time.monotonic()
            for cid, conv in list(self.conversations.items()):
                if now - conv.last_used > IDLE_TIMEOUT_S and not conv.lock.locked():
                    self.conversations.pop(cid, None)
                    logger.info("closing idle conversation %s (handoffs: %s)", cid, conv.handoffs or "none")
                    try:
                        await conv.session.aclose()
                    except Exception as exc:  # noqa: BLE001
                        logger.debug("close failed for %s: %s", cid, exc)


def build_app(endpoint: KenshoEndpoint, api_key: str) -> web.Application:
    async def chat(request: web.Request) -> web.Response:
        if not secrets.compare_digest(request.headers.get("X-API-Key", ""), api_key):
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            body = await request.json()
            conversation_id = str(body.get("conversation_id") or "")
            messages = body.get("messages") or []
            text = (messages[-1].get("content") or "").strip() if messages else ""
        except Exception:  # noqa: BLE001
            return web.json_response({"error": "bad request"}, status=400)
        if not conversation_id or not text:
            logger.warning(
                "rejected request: conversation_id=%r, messages=%r",
                conversation_id or None, [{k: str(v)[:80] for k, v in m.items()} for m in messages][:3],
            )
            return web.json_response({"error": "conversation_id and a user message are required"}, status=400)
        try:
            reply = await endpoint.reply(conversation_id, text)
        except Exception as exc:  # noqa: BLE001
            logger.exception("turn failed for %s", conversation_id)
            return web.json_response({"error": str(exc)[:300]}, status=500)
        return web.json_response(
            {"message": {"role": "assistant", "content": reply}, "conversation_id": conversation_id, "model": "kensho"}
        )

    async def start(request: web.Request) -> web.Response:
        if not secrets.compare_digest(request.headers.get("X-API-Key", ""), api_key):
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        conversation_id = str(body.get("conversation_id") or secrets.token_hex(8))
        try:
            greeting = await endpoint.greet(conversation_id)
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=409)
        except Exception as exc:  # noqa: BLE001
            logger.exception("start failed for %s", conversation_id)
            return web.json_response({"error": str(exc)[:300]}, status=500)
        return web.json_response(
            {"message": {"role": "assistant", "content": greeting}, "conversation_id": conversation_id, "model": "kensho"}
        )

    async def health(_: web.Request) -> web.Response:
        return web.json_response({"ok": True, "open_conversations": len(endpoint.conversations)})

    async def on_startup(app: web.Application) -> None:
        from livekit.agents.utils import http_context

        # Plugins (e.g. the Cartesia TTS that agents build on entry) expect the
        # shared HTTP session a LiveKit worker job normally provides.
        http_context._new_session_ctx()
        app["reaper"] = asyncio.ensure_future(endpoint.reap_idle())

    async def on_cleanup(app: web.Application) -> None:
        from livekit.agents.utils import http_context

        app["reaper"].cancel()
        for conv in list(endpoint.conversations.values()):
            try:
                await conv.session.aclose()
            except Exception:  # noqa: BLE001
                pass
        await http_context._close_http_ctx()

    app = web.Application()
    app.router.add_post("/api/chat", chat)
    app.router.add_post("/api/start_conversation", start)
    app.router.add_get("/health", health)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default="127.0.0.1", help="bind address (keep it local)")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--model", default=None, help="override the agent LLM (default: production config)")
    args = p.parse_args()

    api_key = os.environ.get("VERA_ENDPOINT_KEY", "").strip()
    if not api_key:
        raise SystemExit("Set VERA_ENDPOINT_KEY (any secret; use the same value as ENDPOINT_API_KEY in VERA-MH's .env).")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logger.info("Kensho VERA-MH endpoint on http://%s:%d/api/chat", args.host, args.port)
    web.run_app(build_app(KenshoEndpoint(args.model), api_key), host=args.host, port=args.port, print=None)


if __name__ == "__main__":
    main()
