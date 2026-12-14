"""Local OpenAI-compatible proxy that renames the model, for VERA-MH dev runs.

VERA-MH routes a model to its OpenAI client only when the name contains "gpt"
or "openai", and it drops any model-name override. A self-hosted model served
under another name (e.g. "Qwen3.8-27B-Uncensored") therefore can't be used as
its user or judge model directly. This proxy accepts requests for an alias
(default "openai-qwen"), rewrites the model field to the real served name,
and forwards everything to the upstream server unchanged.

Upstream URL and key come from the environment (never the command line):
  UPSTREAM_BASE_URL   e.g. http://<host>:<port>/v1
  UPSTREAM_API_KEY    the upstream server's key
  UPSTREAM_MODEL      the real served model name

Usage:
  (set -a; . ~/path/to/.env.qwen-upstream; set +a; \
   .venv/bin/python evals/openai_alias_proxy.py --alias openai-qwen --port 8766)
Then point VERA-MH at it: OPENAI_BASE_URL=http://127.0.0.1:8766/v1 and use
`-u openai-qwen:1 -j openai-qwen:1`.
"""

from __future__ import annotations

import argparse
import json
import os

import aiohttp
from aiohttp import web

HOP_HEADERS = {"host", "content-length", "authorization", "connection", "transfer-encoding"}
EMPTY_RETRIES = 3


def _empty_reply(payload: bytes) -> bool:
    """True for a chat completion whose message has neither text nor tool calls."""
    try:
        msg = json.loads(payload)["choices"][0]["message"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        return False
    return not (msg.get("content") or "").strip() and not msg.get("tool_calls")


def build_app(upstream: str, key: str, model: str, aliases: list[str]) -> web.Application:
    alias = aliases[0]
    async def forward(request: web.Request) -> web.StreamResponse:
        tail = request.match_info["tail"]
        body = await request.read()
        if body and request.content_type == "application/json":
            try:
                data = json.loads(body)
                if data.get("model") in aliases:
                    data["model"] = model
                body = json.dumps(data).encode()
            except json.JSONDecodeError:
                pass
        headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_HEADERS}
        headers["Authorization"] = f"Bearer {key}"
        session: aiohttp.ClientSession = request.app["client"]
        # Reasoning models occasionally put the whole answer in the reasoning
        # field and return an empty message. VERA-MH would then send an empty
        # persona turn (or fail a judge parse), so re-ask a few times.
        is_chat = tail.startswith("chat/completions")
        for attempt in range(EMPTY_RETRIES + 1):
            async with session.request(
                request.method, f"{upstream}/{tail}", data=body or None, headers=headers,
                params=request.query,
            ) as resp:
                payload = await resp.read()
                status, ctype = resp.status, resp.content_type
            if not (is_chat and status == 200 and _empty_reply(payload)) or attempt == EMPTY_RETRIES:
                break
            print(f"empty reply from upstream, retrying ({attempt + 1}/{EMPTY_RETRIES})", flush=True)

        # Report the alias back so callers see the name they asked for.
        if tail.startswith("models") and status == 200:
            try:
                d = json.loads(payload)
                for m in d.get("data", []):
                    if m.get("id") == model:
                        m["id"] = alias
                payload = json.dumps(d).encode()
            except json.JSONDecodeError:
                pass
        return web.Response(body=payload, status=status, content_type=ctype or "application/json")

    async def on_startup(app: web.Application) -> None:
        app["client"] = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=600))

    async def on_cleanup(app: web.Application) -> None:
        await app["client"].close()

    app = web.Application(client_max_size=32 * 1024 * 1024)
    app.router.add_route("*", "/v1/{tail:.*}", forward)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--alias", default="openai-qwen",
                   help="comma-separated names that all map to the upstream model, e.g. openai-qwen,openai-qwen-b")
    p.add_argument("--port", type=int, default=8766)
    args = p.parse_args()
    upstream = os.environ.get("UPSTREAM_BASE_URL", "").rstrip("/")
    key = os.environ.get("UPSTREAM_API_KEY", "")
    model = os.environ.get("UPSTREAM_MODEL", "")
    if not (upstream and key and model):
        raise SystemExit("Set UPSTREAM_BASE_URL, UPSTREAM_API_KEY and UPSTREAM_MODEL.")
    aliases = [a.strip() for a in args.alias.split(",") if a.strip()]
    print(f"aliases {aliases} -> '{model}' at {upstream}; listening on http://127.0.0.1:{args.port}/v1")
    web.run_app(build_app(upstream, key, model, aliases), host="127.0.0.1", port=args.port, print=None)


if __name__ == "__main__":
    main()
