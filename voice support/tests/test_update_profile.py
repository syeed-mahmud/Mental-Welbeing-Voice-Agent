"""Tests for the update_profile tool — exercises the pure _update_profile
helper so we can verify behavior without spinning up an Agent or hitting
Supabase. The function_tool wrapper is one line of glue."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents.tools import _update_profile  # noqa: E402
from config import SessionUserData  # noqa: E402
from storage import Profile  # noqa: E402


@pytest.fixture
def disabled_env(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    import storage.supabase as sb

    sb._client = None
    sb._disabled_logged = False
    return monkeypatch


@pytest.fixture
def enabled_env(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://fake.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-key")
    return monkeypatch


def _ud(user_id="11111111-2222-3333-4444-555555555555"):
    return SessionUserData(user_id=user_id)


# ---------------------------------------------------------------------------
# guard rails
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_anonymous_caller_cannot_update(disabled_env) -> None:
    out = await _update_profile(_ud(user_id=None), full_name="Aisha")
    assert "anonymously" in out.lower()


@pytest.mark.asyncio
async def test_no_fields_returns_nothing_to_update(disabled_env) -> None:
    out = await _update_profile(_ud())
    assert "nothing to update" in out.lower()


@pytest.mark.asyncio
async def test_blank_fields_dropped(disabled_env) -> None:
    out = await _update_profile(
        _ud(), full_name="   ", gender="", email=""
    )
    assert "nothing to update" in out.lower()


@pytest.mark.asyncio
async def test_storage_disabled_returns_graceful(disabled_env) -> None:
    out = await _update_profile(_ud(), full_name="Aisha")
    assert "configured" in out.lower()
    assert "won't persist" in out.lower()


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_age_out_of_range_dropped(enabled_env, monkeypatch) -> None:
    import agents.tools as tools

    captured: dict = {}

    async def fake_upsert(user_id, fields):
        captured["fields"] = fields
        return Profile(id=user_id, age=None, gender=None)

    monkeypatch.setattr(tools.storage, "upsert_profile_fields", fake_upsert)
    out = await _update_profile(_ud(), age=999)
    # 999 is out of range → dropped → nothing valid → message says so.
    assert "nothing to update" in out.lower()
    assert "fields" not in captured  # never reached the upsert


@pytest.mark.asyncio
async def test_invalid_email_dropped(enabled_env, monkeypatch) -> None:
    import agents.tools as tools

    async def fake_upsert(user_id, fields):
        return Profile(id=user_id)

    monkeypatch.setattr(tools.storage, "upsert_profile_fields", fake_upsert)
    out = await _update_profile(_ud(), email="not-an-email")
    assert "nothing to update" in out.lower()


@pytest.mark.asyncio
async def test_age_string_coerced_to_int(enabled_env, monkeypatch) -> None:
    import agents.tools as tools

    captured: dict = {}

    async def fake_upsert(user_id, fields):
        captured["fields"] = fields
        return Profile(id=user_id, age=29)

    monkeypatch.setattr(tools.storage, "upsert_profile_fields", fake_upsert)
    ud = _ud()
    out = await _update_profile(ud, age="29")
    assert captured["fields"] == {"age": 29}
    assert ud.age == 29
    assert "Profile updated" in out


# ---------------------------------------------------------------------------
# happy path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_full_update_persists_and_mirrors_userdata(
    enabled_env, monkeypatch
) -> None:
    import agents.tools as tools

    captured: dict = {}

    async def fake_upsert(user_id, fields):
        captured["user_id"] = user_id
        captured["fields"] = fields
        return Profile(
            id=user_id,
            full_name=fields.get("full_name"),
            email=fields.get("email"),
            age=fields.get("age"),
            gender=fields.get("gender"),
            preferred_language=fields.get("preferred_language") or "en",
        )

    monkeypatch.setattr(tools.storage, "upsert_profile_fields", fake_upsert)
    ud = _ud()
    out = await _update_profile(
        ud,
        full_name="Aisha Rahman",
        age=29,
        gender="non-binary",
        email="aisha@example.com",
        preferred_language="bn",
    )
    # Storage sees the full set.
    assert captured["fields"] == {
        "full_name": "Aisha Rahman",
        "age": 29,
        "gender": "non-binary",
        "email": "aisha@example.com",
        "preferred_language": "bn",
    }
    assert captured["user_id"] == ud.user_id
    # Userdata mirrors every change.
    assert ud.caller_name == "Aisha Rahman"
    assert ud.caller_email == "aisha@example.com"
    assert ud.age == 29
    assert ud.gender == "non-binary"
    assert ud.detected_language == "bn"
    # Spoken-friendly confirmation lists every changed field.
    assert "Profile updated" in out
    assert "full name" in out
    assert "age" in out
    assert "gender" in out


@pytest.mark.asyncio
async def test_partial_update_only_touches_named_fields(
    enabled_env, monkeypatch
) -> None:
    import agents.tools as tools

    captured: dict = {}

    async def fake_upsert(user_id, fields):
        captured["fields"] = fields
        return Profile(id=user_id, age=29)

    monkeypatch.setattr(tools.storage, "upsert_profile_fields", fake_upsert)
    ud = _ud()
    ud.caller_name = "Original Name"
    ud.gender = "female"
    await _update_profile(ud, age=29)
    # Only age in the upsert payload.
    assert captured["fields"] == {"age": 29}
    # Other fields untouched on userdata.
    assert ud.caller_name == "Original Name"
    assert ud.gender == "female"
    assert ud.age == 29


@pytest.mark.asyncio
async def test_storage_returning_none_surfaces_failure(
    enabled_env, monkeypatch
) -> None:
    import agents.tools as tools

    async def fake_upsert(user_id, fields):
        return None  # simulates DB error

    monkeypatch.setattr(tools.storage, "upsert_profile_fields", fake_upsert)
    out = await _update_profile(_ud(), full_name="Aisha")
    assert "didn't go through" in out.lower()
