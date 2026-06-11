"""FastAPI service that complements the LiveKit agent worker.

Three responsibilities:
  1. Mint LiveKit access tokens for authenticated callers, with explicit
     agent dispatch so this project's voice-support agent attaches.
  2. Surface a runtime config endpoint the static frontend can read on load
     (Supabase URL + anon key, LiveKit wss URL).
  3. Optionally serve the static frontend so dev needs only one URL.

Why a separate process from the agent
-------------------------------------
The agent worker (`python -m src.agent dev`) connects OUT to LiveKit Cloud
and handles voice sessions. It does NOT mint tokens or serve HTTP. Token
minting needs the LiveKit API secret in a process the public can reach;
keeping it here lets us authorize requests with the user's Supabase JWT
before issuing a LiveKit token. In production the agent worker and this
API can scale independently.

Auth model
----------
Frontend signs in with Supabase Auth (anon key, public). The Supabase
session gives the frontend a JWT signed with the project's JWT secret.
On `POST /api/livekit-token`, the frontend sends `Authorization: Bearer
<jwt>`. We verify the signature with `SUPABASE_JWT_SECRET`, extract
`sub` (the user's UUID), and mint a LiveKit token where
`identity = sub`. The agent's `identify_caller` (Phase 2b) reads
`participant.identity` and matches it against the `profiles` row.

Required env
------------
- LIVEKIT_URL                wss://your-project.livekit.cloud
- LIVEKIT_API_KEY            from LiveKit Cloud → API Keys
- LIVEKIT_API_SECRET         (paired with the key)
- SUPABASE_URL               https://xxxx.supabase.co
- SUPABASE_ANON_KEY          public anon key (Project Settings → API)
- SUPABASE_JWT_SECRET        JWT signing secret (Project Settings → API → JWT)

Optional env
------------
- FRONTEND_DIR               absolute path to static files (default: ../frontend)
- API_PORT                   uvicorn port (default 8000)
- API_CORS_ORIGINS           comma-separated origins (unset = fail closed, no
                              cross-origin requests; set "*" for local dev only)
- AGENT_NAME                 LiveKit agent_name to dispatch (default "voice-support")
"""

from __future__ import annotations

import logging
import os
import secrets
import sys
from pathlib import Path
from typing import Annotated, Any

# Ensure this file's parent (src/) is on sys.path so plain `from config import …`
# works whether the app is launched with `uvicorn src.api:app` (CWD = repo
# root), `uvicorn api:app` (CWD = src/), or by import.
_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

import jwt  # noqa: E402
from fastapi import Depends, FastAPI, Header, HTTPException, status  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse, PlainTextResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from livekit import api as lk  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from config import load_environment  # noqa: E402

load_environment()

logger = logging.getLogger("voice-support.api")

DEFAULT_AGENT_NAME = os.getenv("AGENT_NAME", "voice-support")


# ---------------------------------------------------------------------------
# JWT verification
# ---------------------------------------------------------------------------


def _verify_supabase_jwt(token: str) -> dict[str, Any]:
    """Validate a Supabase-issued JWT. Returns the decoded claims.

    Raises HTTPException(401) on any failure: missing secret, bad signature,
    expired, wrong issuer, etc. The error body is intentionally generic so
    we don't leak details about why a token is rejected."""
    secret = os.getenv("SUPABASE_JWT_SECRET")
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="auth not configured",
        )
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience="authenticated",
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid token"
        )
    if not claims.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid token"
        )
    return claims


def get_caller(
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
        )
    token = authorization.split(" ", 1)[1].strip()
    return _verify_supabase_jwt(token)


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(title="Voice Support API", version="1.0")

# CORS fails closed: with API_CORS_ORIGINS unset, no cross-origin browser
# requests are allowed. Set it to a comma-separated origin list for the web
# frontend (e.g. "https://app.example.com"), or explicitly to "*" for local
# development only.
origins_env = os.getenv("API_CORS_ORIGINS", "").strip()
allow_origins = [o.strip() for o in origins_env.split(",") if o.strip()]
if not allow_origins:
    logger.warning(
        "API_CORS_ORIGINS is not set — cross-origin browser requests are "
        "disabled. Set explicit origins to allow the web frontend."
    )
app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=False,  # we use bearer tokens, not cookies
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


# ---------------------------------------------------------------------------
# /config.js — runtime config the static frontend reads on load
# ---------------------------------------------------------------------------


@app.get("/config.js", response_class=PlainTextResponse)
async def runtime_config() -> Response:
    """Returns the public config the frontend needs to talk to Supabase
    and LiveKit. NEVER include secret keys here — only public ones."""
    # apiBaseUrl is empty when the FastAPI service serves the frontend
    # itself (local dev) — fetch calls then resolve relatively. Set
    # API_BASE_URL when frontend lives on a different origin (e.g. Vercel).
    body = (
        "// Auto-generated runtime config. Do not edit.\n"
        "window.KENSHO_CONFIG = {\n"
        f"  supabaseUrl: {os.getenv('SUPABASE_URL', '')!r},\n"
        f"  supabaseAnonKey: {os.getenv('SUPABASE_ANON_KEY', '')!r},\n"
        f"  livekitUrl: {os.getenv('LIVEKIT_URL', '')!r},\n"
        f"  apiBaseUrl: {os.getenv('API_BASE_URL', '')!r},\n"
        f"  agentName: {DEFAULT_AGENT_NAME!r},\n"
        "};\n"
    )
    return Response(
        content=body,
        media_type="application/javascript; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


# ---------------------------------------------------------------------------
# /api/livekit-token — authenticated, mints a LiveKit access token
# ---------------------------------------------------------------------------


class TokenResponse(BaseModel):
    wsUrl: str
    token: str
    identity: str
    roomName: str
    agentName: str


@app.post("/api/livekit-token", response_model=TokenResponse)
async def livekit_token(
    caller: Annotated[dict[str, Any], Depends(get_caller)],
) -> TokenResponse:
    """Mint a LiveKit JWT for the authenticated caller. The token:
      - has identity = the caller's Supabase user.id (so the agent can
        identify them via Phase 2b's identify_caller).
      - dispatches the voice-support agent into a fresh room on join.
    """
    user_id = caller["sub"]

    api_key = os.getenv("LIVEKIT_API_KEY")
    api_secret = os.getenv("LIVEKIT_API_SECRET")
    ws_url = os.getenv("LIVEKIT_URL")
    if not (api_key and api_secret and ws_url):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="livekit not configured",
        )

    # Unique room per call; identity is the user_id so identify_caller
    # picks them up immediately.
    room_name = f"voice-support-{user_id}-{secrets.token_hex(4)}"

    token = (
        lk.AccessToken(api_key, api_secret)
        .with_identity(user_id)
        .with_grants(lk.VideoGrants(room_join=True, room=room_name))
        .with_room_config(
            lk.RoomConfiguration(
                agents=[lk.RoomAgentDispatch(agent_name=DEFAULT_AGENT_NAME)],
            )
        )
        .to_jwt()
    )

    logger.info(
        "issued livekit token",
        extra={"user_id": user_id, "room_name": room_name},
    )
    return TokenResponse(
        wsUrl=ws_url,
        token=token,
        identity=user_id,
        roomName=room_name,
        agentName=DEFAULT_AGENT_NAME,
    )


# ---------------------------------------------------------------------------
# /healthz — for uptime checks
# ---------------------------------------------------------------------------


@app.get("/healthz")
async def healthz() -> JSONResponse:
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------------------
# Static frontend — mounted last so it doesn't shadow API routes
# ---------------------------------------------------------------------------


def _frontend_dir() -> Path | None:
    raw = os.getenv("FRONTEND_DIR")
    if raw:
        return Path(raw).expanduser().resolve()
    # Default: sibling 'frontend' directory next to the project root.
    here = Path(__file__).resolve().parent.parent  # voice support/
    candidate = here.parent / "frontend"           # Voice/frontend
    return candidate if candidate.exists() else None


_frontend_path = _frontend_dir()
if _frontend_path is not None and _frontend_path.exists():
    # html=True makes the mount serve index.html for "/" automatically.
    # Mounted last so it doesn't shadow the API routes above.
    app.mount(
        "/",
        StaticFiles(directory=str(_frontend_path), html=True),
        name="frontend",
    )
    logger.info("serving frontend from %s", _frontend_path)
else:
    logger.info(
        "FRONTEND_DIR not set or missing — API will run without static serving"
    )
