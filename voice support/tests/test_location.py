"""Location-tool tests — exercise the geolocation helpers and find_nearby_places
without touching the network. Google Places HTTP is monkeypatched, so these are
deterministic and free:
  1) pure helpers: haversine, distance/duration formatting, open-label,
  2) accuracy caveat thresholds,
  3) coordinate-resolution precedence (live attrs > snapshot > none),
  4) Places parsing — nearest-first sort, distance cap, phone + open status,
  5) find_nearby_places fallback when there's no location and no hint.
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents import tools as tools_module  # noqa: E402
from config import SessionUserData  # noqa: E402


def _fake_run_context(userdata: SessionUserData) -> SimpleNamespace:
    return SimpleNamespace(session=SimpleNamespace(userdata=userdata))


class _FakeResp:
    """Minimal stand-in for urlopen's context-manager response."""

    def __init__(self, payload: dict, status: int = 200) -> None:
        self._b = json.dumps(payload).encode()
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, *_):
        return self._b


# ── pure helpers ───────────────────────────────────────────────────────────

def test_haversine_known_distance() -> None:
    # 0.01 degree of latitude is ~1.11 km anywhere.
    d = tools_module._haversine_km(23.75, 90.39, 23.76, 90.39)
    assert abs(d - 1.112) < 0.01


def test_fmt_distance() -> None:
    assert tools_module._fmt_distance(150) == "150 m"
    assert tools_module._fmt_distance(5300) == "5.3 km"


def test_fmt_duration() -> None:
    assert tools_module._fmt_duration(30) == "under a minute"
    assert tools_module._fmt_duration(480) == "8 min"
    assert tools_module._fmt_duration(3900) == "1 hr 5 min"
    assert tools_module._fmt_duration(3600) == "1 hr"


def test_open_label() -> None:
    assert tools_module._open_label(True) == "open now"
    assert tools_module._open_label(False) == "closed now"
    assert tools_module._open_label(None) == ""


# ── accuracy caveat ──────────────────────────────────────────────────────────

def _ud_with_attrs(**attrs) -> SessionUserData:
    ud = SessionUserData()
    ud.caller_participant = SimpleNamespace(attributes=attrs)
    return ud


def test_accuracy_note_flags_coarse_fix() -> None:
    note = tools_module._accuracy_note(_ud_with_attrs(user_accuracy="900"))
    assert "approximate" in note and "900" in note


def test_accuracy_note_silent_on_good_fix() -> None:
    assert tools_module._accuracy_note(_ud_with_attrs(user_accuracy="30")) == ""


def test_accuracy_note_silent_when_unknown() -> None:
    assert tools_module._accuracy_note(_ud_with_attrs()) == ""
    assert tools_module._accuracy_note(None) == ""


# ── coordinate resolution precedence ─────────────────────────────────────────

def test_caller_latlng_prefers_live_attrs() -> None:
    ud = _ud_with_attrs(user_lat="9.9", user_lng="8.8")
    ud.caller_lat, ud.caller_lng = 1.0, 2.0
    assert tools_module._caller_latlng(ud) == (9.9, 8.8)


def test_caller_latlng_falls_back_to_snapshot_on_bad_attrs() -> None:
    ud = _ud_with_attrs(user_lat="bad", user_lng="x")
    ud.caller_lat, ud.caller_lng = 1.0, 2.0
    assert tools_module._caller_latlng(ud) == (1.0, 2.0)


def test_caller_latlng_none_when_nothing() -> None:
    assert tools_module._caller_latlng(SessionUserData()) == (None, None)
    assert tools_module._caller_latlng(None) == (None, None)


# ── Places parsing (mocked HTTP) ─────────────────────────────────────────────

_PLACES_PAYLOAD = {
    "places": [
        {  # farther, listed first by the API — we must re-sort by distance
            "displayName": {"text": "Far Pharmacy"},
            "formattedAddress": "Far Rd",
            "location": {"latitude": 23.80, "longitude": 90.40},
            "nationalPhoneNumber": "01700-000000",
            "currentOpeningHours": {"openNow": False},
        },
        {  # nearest
            "displayName": {"text": "Near Pharmacy"},
            "formattedAddress": "Near Rd",
            "location": {"latitude": 23.751, "longitude": 90.391},
            "nationalPhoneNumber": "01800-111111",
            "currentOpeningHours": {"openNow": True},
        },
        {  # >50 km away — must be dropped by the distance cap
            "displayName": {"text": "Distant Pharmacy"},
            "formattedAddress": "Another City",
            "location": {"latitude": 24.30, "longitude": 91.00},
        },
    ]
}


def test_google_places_sorts_formats_and_caps(monkeypatch) -> None:
    monkeypatch.setattr(tools_module, "urlopen", lambda req, timeout=10.0: _FakeResp(_PLACES_PAYLOAD))
    out = tools_module._google_places_nearby("pharmacy", "KEY", 5, 23.75, 90.39)

    # Nearest first
    assert out.index("Near Pharmacy") < out.index("Far Pharmacy")
    # Distance cap drops the far-away city
    assert "Distant Pharmacy" not in out
    # Phone + open/closed status surfaced
    assert "01800-111111" in out
    assert "open now" in out and "closed now" in out


def test_google_places_empty_returns_blank(monkeypatch) -> None:
    monkeypatch.setattr(tools_module, "urlopen", lambda req, timeout=10.0: _FakeResp({"places": []}))
    assert tools_module._google_places_nearby("pharmacy", "KEY", 3, 23.75, 90.39) == ""


_PLACES_WITH_ROUTING = {
    "places": [
        {  # closer in straight line, but a longer drive
            "displayName": {"text": "Slower Clinic"},
            "formattedAddress": "A Rd",
            "location": {"latitude": 23.751, "longitude": 90.391},
        },
        {  # farther in straight line, but a shorter drive
            "displayName": {"text": "Faster Clinic"},
            "formattedAddress": "B Rd",
            "location": {"latitude": 23.752, "longitude": 90.392},
        },
    ],
    "routingSummaries": [
        {"legs": [{"duration": "600s", "distanceMeters": 3000}]},
        {"legs": [{"duration": "120s", "distanceMeters": 800}]},
    ],
}


def test_google_places_ranks_by_travel_time(monkeypatch) -> None:
    monkeypatch.setattr(tools_module, "urlopen", lambda req, timeout=10.0: _FakeResp(_PLACES_WITH_ROUTING))
    out = tools_module._google_places_nearby("clinic", "KEY", 5, 23.75, 90.39)
    # Sorted by travel time, not straight-line distance.
    assert out.index("Faster Clinic") < out.index("Slower Clinic")
    assert "2 min drive" in out and "10 min drive" in out


def test_google_places_sends_routing_origin_and_mode(monkeypatch) -> None:
    captured = {}

    def _capture(req, timeout=10.0):
        captured["body"] = json.loads(req.data.decode())
        return _FakeResp(_PLACES_WITH_ROUTING)

    monkeypatch.setattr(tools_module, "urlopen", _capture)
    tools_module._google_places_nearby("clinic", "KEY", 5, 23.75, 90.39, travel_mode="WALK")
    rp = captured["body"]["routingParameters"]
    assert rp["travelMode"] == "WALK"
    assert rp["origin"] == {"latitude": 23.75, "longitude": 90.39}


def test_google_places_open_now_sends_filter(monkeypatch) -> None:
    captured = {}

    def _capture(req, timeout=10.0):
        captured["body"] = json.loads(req.data.decode())
        return _FakeResp(_PLACES_PAYLOAD)

    monkeypatch.setattr(tools_module, "urlopen", _capture)
    tools_module._google_places_nearby("pharmacy", "KEY", 3, 23.75, 90.39, open_now=True)
    assert captured["body"].get("openNow") is True


# ── find_nearby_places fallback (no network) ─────────────────────────────────

@pytest.mark.asyncio
async def test_find_nearby_without_location_asks_for_area(monkeypatch) -> None:
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    ctx = _fake_run_context(SessionUserData())  # no coords, no participant
    out = await tools_module.find_nearby_places(ctx, "pharmacy")
    assert "location isn't available" in out or "location_hint" in out


@pytest.mark.asyncio
async def test_travel_estimate_resolves_business_via_places(monkeypatch) -> None:
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "KEY")
    ud = _ud_with_attrs(user_lat="23.79", user_lng="90.41")
    calls = {"place": 0, "geocode": 0}

    def _fake_place(q, key, lat, lng, timeout=10.0):
        calls["place"] += 1
        return (1.0, 2.0, "North End Coffee")

    def _fake_geocode(q, key, timeout=10.0):
        calls["geocode"] += 1
        return (None, None, None)

    monkeypatch.setattr(tools_module, "_place_coords", _fake_place)
    monkeypatch.setattr(tools_module, "_geocode", _fake_geocode)
    monkeypatch.setattr(tools_module, "_route_estimate", lambda *a, **k: (120, 800, []))

    out = await tools_module.get_travel_estimate(_fake_run_context(ud), "North End Coffee Roasters")
    # Places resolver used; geocode not even needed.
    assert calls["place"] == 1 and calls["geocode"] == 0
    assert "North End Coffee" in out and "2 min drive" in out


@pytest.mark.asyncio
async def test_find_nearby_hint_overrides_gps_and_suppresses_caveat(monkeypatch) -> None:
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "KEY")
    # A (poor) GPS fix is present, but the caller states a different area.
    ud = _ud_with_attrs(user_lat="23.79", user_lng="90.41", user_accuracy="900")

    monkeypatch.setattr(tools_module, "_geocode", lambda addr, key, timeout=10.0: (1.0, 2.0, "Banani"))
    captured = {}

    def _fake_places(query, key, count, lat, lng, *a, **k):
        captured["latlng"] = (lat, lng)
        return "- Some Place — 1 min drive"

    monkeypatch.setattr(tools_module, "_google_places_nearby", _fake_places)
    out = await tools_module.find_nearby_places(
        _fake_run_context(ud), "coffee", location_hint="Banani, Dhaka"
    )
    # Used the hint's coordinates, not the GPS fix.
    assert captured["latlng"] == (1.0, 2.0)
    # The GPS-accuracy caveat must NOT appear for a caller-stated area.
    assert "approximate" not in out
