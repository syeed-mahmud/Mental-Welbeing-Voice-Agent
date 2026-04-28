"""Smoke tests for the FastAPI service in src/api.py.

These tests do NOT touch real LiveKit or Supabase services. They:
  - assert /healthz responds
  - assert /config.js renders the runtime config the frontend needs
  - assert /api/livekit-token rejects missing / malformed / wrong-signature
    JWTs with 401
  - assert /api/livekit-token issues a token with the correct identity and
    agent dispatch when given a valid JWT
"""

from __future__ import annotations

import importlib
import sys
import time
from pathlib import Path

import jwt
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def configured_env(monkeypatch):
    monkeypatch.setenv("LIVEKIT_URL", "wss://test.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "APIfakeKey1234")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "fakeSecret" + "x" * 32)
    monkeypatch.setenv("SUPABASE_URL", "https://fake.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "fake-anon-key")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "fake-jwt-secret-for-tests")
    monkeypatch.setenv("FRONTEND_DIR", "/nonexistent")  # disable static mount
    return monkeypatch


@pytest.fixture
def client(configured_env):
    from fastapi.testclient import TestClient  # noqa: PLC0415

    # Re-import so module-level env reads pick up the patched env.
    if "api" in sys.modules:
        del sys.modules["api"]
    api = importlib.import_module("api")
    return TestClient(api.app)


def _make_jwt(
    *,
    sub: str = "11111111-2222-3333-4444-555555555555",
    secret: str = "fake-jwt-secret-for-tests",
    aud: str = "authenticated",
    exp_offset: int = 3600,
) -> str:
    return jwt.encode(
        {"sub": sub, "aud": aud, "exp": int(time.time()) + exp_offset},
        secret,
        algorithm="HS256",
    )


# ---------------------------------------------------------------------------
# /healthz
# ---------------------------------------------------------------------------


def test_healthz(client) -> None:
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


# ---------------------------------------------------------------------------
# /config.js
# ---------------------------------------------------------------------------


def test_config_js_renders_public_config(client) -> None:
    r = client.get("/config.js")
    assert r.status_code == 200
    assert "javascript" in r.headers["content-type"]
    body = r.text
    # All public fields exposed.
    assert "supabaseUrl" in body
    assert "https://fake.supabase.co" in body
    assert "supabaseAnonKey" in body
    assert "fake-anon-key" in body
    assert "livekitUrl" in body
    assert "wss://test.livekit.cloud" in body
    assert "apiBaseUrl" in body
    assert "agentName" in body
    assert "voice-support" in body
    # SECRETS must never leak.
    assert "fake-jwt-secret-for-tests" not in body
    assert "fakeSecret" not in body


# ---------------------------------------------------------------------------
# /api/livekit-token — auth failures
# ---------------------------------------------------------------------------


def test_token_requires_authorization_header(client) -> None:
    r = client.post("/api/livekit-token")
    assert r.status_code == 401


def test_token_rejects_non_bearer_scheme(client) -> None:
    r = client.post(
        "/api/livekit-token", headers={"Authorization": "Basic abc"}
    )
    assert r.status_code == 401


def test_token_rejects_malformed_jwt(client) -> None:
    r = client.post(
        "/api/livekit-token",
        headers={"Authorization": "Bearer not-a-jwt"},
    )
    assert r.status_code == 401


def test_token_rejects_wrong_signature(client) -> None:
    bad = _make_jwt(secret="some-other-secret")
    r = client.post(
        "/api/livekit-token", headers={"Authorization": f"Bearer {bad}"}
    )
    assert r.status_code == 401


def test_token_rejects_expired_jwt(client) -> None:
    expired = _make_jwt(exp_offset=-60)
    r = client.post(
        "/api/livekit-token", headers={"Authorization": f"Bearer {expired}"}
    )
    assert r.status_code == 401


def test_token_rejects_wrong_audience(client) -> None:
    bad_aud = _make_jwt(aud="anonymous")
    r = client.post(
        "/api/livekit-token", headers={"Authorization": f"Bearer {bad_aud}"}
    )
    assert r.status_code == 401


# ---------------------------------------------------------------------------
# /api/livekit-token — happy path
# ---------------------------------------------------------------------------


def test_token_happy_path_returns_minted_token(client) -> None:
    user_id = "11111111-2222-3333-4444-555555555555"
    good = _make_jwt(sub=user_id)
    r = client.post(
        "/api/livekit-token", headers={"Authorization": f"Bearer {good}"}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["wsUrl"] == "wss://test.livekit.cloud"
    assert body["identity"] == user_id
    assert body["agentName"] == "voice-support"
    assert body["roomName"].startswith(f"voice-support-{user_id}-")
    assert body["token"]  # non-empty

    # The minted token decodes with the LiveKit API secret, has identity
    # = user_id, and contains an agent dispatch claim for voice-support.
    decoded = jwt.decode(
        body["token"],
        "fakeSecret" + "x" * 32,
        algorithms=["HS256"],
        options={"verify_aud": False},
    )
    assert decoded["sub"] == user_id
    # LiveKit puts the dispatch in roomConfig.agents.
    room_config = decoded.get("roomConfig") or {}
    agents = room_config.get("agents") or []
    assert any(a.get("agentName") == "voice-support" for a in agents)
    # Grants include room_join for the requested room.
    grants = decoded.get("video") or {}
    assert grants.get("roomJoin") is True
    assert grants.get("room") == body["roomName"]
