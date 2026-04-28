"""Scheduling tool tests — behavior of request_appointment without having to
spin up a full agent session. Stubs RunContext enough to exercise:
  1) no-webhook polite fallback,
  2) invalid email rejection,
  3) invalid ISO datetime rejection,
  4) happy path with a monkeypatched HTTP post — verifies the payload shape
     and that userdata is updated."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents import tools as tools_module  # noqa: E402
from config import SessionUserData  # noqa: E402


def _fake_run_context(userdata: SessionUserData) -> SimpleNamespace:
    session = SimpleNamespace(userdata=userdata)
    return SimpleNamespace(session=session)


@pytest.mark.asyncio
async def test_request_appointment_rejects_invalid_email(monkeypatch) -> None:
    monkeypatch.setenv("APPOINTMENT_WEBHOOK_URL", "https://example.test/")
    called = {"post": False}

    def fake_post(url, payload, timeout=10.0):  # noqa: ARG001
        called["post"] = True
        return 200

    monkeypatch.setattr(tools_module, "_post_json", fake_post)

    userdata = SessionUserData()
    ctx = _fake_run_context(userdata)

    raw = tools_module.request_appointment.fnc
    message = await raw(
        ctx,
        caller_name="Amir",
        caller_email="not-an-email",
        provider_name="Lifespring",
        preferred_start_iso="2026-04-29T10:00:00+06:00",
    )

    assert "doesn't look right" in message.lower() or "spell it" in message.lower()
    assert called["post"] is False  # never reached the webhook
    assert userdata.caller_email is None  # invalid, so not stored


@pytest.mark.asyncio
async def test_request_appointment_rejects_unparseable_start(monkeypatch) -> None:
    monkeypatch.setenv("APPOINTMENT_WEBHOOK_URL", "https://example.test/")
    called = {"post": False}

    def fake_post(url, payload, timeout=10.0):  # noqa: ARG001
        called["post"] = True
        return 200

    monkeypatch.setattr(tools_module, "_post_json", fake_post)

    userdata = SessionUserData()
    ctx = _fake_run_context(userdata)

    raw = tools_module.request_appointment.fnc
    message = await raw(
        ctx,
        caller_name="Amir",
        caller_email="amir@example.com",
        provider_name="Lifespring",
        preferred_start_iso="next-tuesday-morning",  # junk
    )

    assert "couldn't parse" in message.lower() or "specific date" in message.lower()
    assert called["post"] is False


@pytest.mark.asyncio
async def test_request_appointment_no_webhook_returns_polite_fallback(monkeypatch) -> None:
    monkeypatch.delenv("APPOINTMENT_WEBHOOK_URL", raising=False)

    userdata = SessionUserData(top_concern="anxiety")
    ctx = _fake_run_context(userdata)

    raw = tools_module.request_appointment.fnc
    message = await raw(
        ctx,
        caller_name="Amir",
        caller_email="amir@example.com",
        provider_name="Lifespring",
        preferred_start_iso="2026-04-29T10:00:00+06:00",
        duration_minutes=30,
    )

    assert "Lifespring" in message
    assert "directly" in message.lower()
    # Validated inputs are still stored, even without a webhook.
    assert userdata.caller_name == "Amir"
    assert userdata.caller_email == "amir@example.com"
    assert userdata.preferred_provider == "Lifespring"


@pytest.mark.asyncio
async def test_request_appointment_posts_expected_payload(monkeypatch) -> None:
    monkeypatch.setenv("APPOINTMENT_WEBHOOK_URL", "https://example.test/appointments")

    posted: dict = {}

    def fake_post(url, payload, timeout=10.0):  # noqa: ARG001
        posted["url"] = url
        posted["payload"] = payload
        return 200

    monkeypatch.setattr(tools_module, "_post_json", fake_post)

    userdata = SessionUserData(top_concern="anxiety")
    ctx = _fake_run_context(userdata)

    raw = tools_module.request_appointment.fnc
    message = await raw(
        ctx,
        caller_name="Amir Rahman",
        caller_email="amir@example.com",
        provider_name="Lifespring",
        preferred_start_iso="2026-04-29T10:00:00+06:00",
        duration_minutes=45,
        concern_summary="ongoing work stress",
    )

    assert posted["url"] == "https://example.test/appointments"
    p = posted["payload"]
    assert p["caller_name"] == "Amir Rahman"
    assert p["caller_email"] == "amir@example.com"
    assert p["provider_name"] == "Lifespring"
    assert p["preferred_start_iso"].startswith("2026-04-29T10:00:00")
    # 10:00 + 45 min = 10:45
    assert p["preferred_end_iso"].startswith("2026-04-29T10:45:00")
    assert p["duration_minutes"] == 45
    assert p["concern_summary"] == "ongoing work stress"

    # Response should confirm to the caller with the email and a human time.
    assert "amir@example.com" in message
    assert "Google Calendar" in message

    # Userdata is populated for downstream agents and the session report.
    assert userdata.caller_name == "Amir Rahman"
    assert userdata.caller_email == "amir@example.com"
    assert userdata.preferred_provider == "Lifespring"
