import asyncio
import json
import logging
import math
import os
import re
from datetime import datetime, timedelta
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from livekit.agents import RunContext, function_tool
from livekit.agents.types import NotGiven

import embedding
import storage
from sanitize import sanitize_untrusted_text

logger = logging.getLogger("voice-support.tools")

EMAIL_RE = re.compile(r"^[\w.\-+]+@[\w.\-]+\.\w+$")


# Shared behaviour for every agent when a conversation touches a real-world
# place — nearby search, distance, travel time, directions, addresses, or
# "where am I". Appended to each agent's own instructions so location handling
# is identical across the mesh. Edit here once, not per agent.
LOCATION_GUIDANCE = """
# Location, places & directions — shared behaviour
You can help with anything tied to a real place. Handle it the same way in every role:
- find_nearby_places: for "near me", "nearby", "closest", "around here" — a clinic, therapist, pharmacy, hospital, park, cafe, or whatever they name. Ranked by real travel time (how fast they can actually get there); each result shows travel time + distance, whether it's open now, and a phone number when available. Set open_now when they need somewhere open right now; set travel_mode to "walk" for places they'd go to on foot. Prefer it over web_search for places.
- get_travel_estimate: for "how far", "how long", "distance to X", "how do I get to X". Choose mode drive/walk/transit/bike. Set include_directions when they want the route itself — turn-by-turn steps and road names.
- CRITICAL — how to handle distance/time/directions questions:
  1. ALWAYS call get_travel_estimate(destination=<the place>) — never answer a distance or travel time from memory, and never make one up.
  2. The starting point (origin) is the caller's LIVE GPS, filled in automatically by the tool. You already have it whenever a nearby search worked this turn.
  3. Do NOT ask the caller where they are starting from. The only time you ask for their area is when the tool ITSELF returns a message saying the location is unavailable — not before.
  Examples: "how far is Hotel Sarina" → get_travel_estimate(destination="Hotel Sarina"). "distance from me to X" → get_travel_estimate(destination="X"). "give me directions to that cafe" → get_travel_estimate(destination="<that cafe>", include_directions=true).
- where_am_i: when they ask where they are, or to ground a suggestion in their real area.
- No live location (they declined, or no GPS): ask which city or neighbourhood they're in and pass it as location_hint. Never guess their location.
- If a result is marked approximate, say the distance is rough and offer to confirm their area — never present a rough distance as exact.
- Stay brief and in service of the conversation: answer the place question, then return to what matters. Don't become a directory or read long turn-by-turn lists unless asked.
- Speak naturally — never say tool names, coordinates, or parameters aloud.

# Location edge cases — react like this
- Corrected/stated area: if the caller says where they are or corrects a wrong location ("I'm actually in Banani", "I'm in Gulshan now"), pass it as location_hint — it overrides the device GPS. Trust what they tell you over the fix.
- "Are you tracking me?" / "how do you know where I am?": reassure plainly and briefly — you only use the location their device shares, for the request they just made; it isn't stored or tracked, and they can decline it. No lecture, no defensiveness.
- "What's my exact address?": give the neighbourhood and area, not a precise pinpoint, and note it comes from their own device.
- "Find something near me" with no subject: ask what they're looking for before searching — don't guess.
- Not a public place (find my keys, my phone, a person, "where does so-and-so live"): explain you can only find public places nearby — never a person or personal belongings. If it's about a person, gently turn to what's going on for them.
- Several things at once ("a pharmacy and an ATM and a cafe"): handle one, then offer the next — don't dump everything in one breath.
"""

# Crisis-only overlay: safety outranks logistics.
CRISIS_LOCATION_GUIDANCE = """
# Location in crisis
When location helps the caller reach in-person safety (nearest emergency room, hospital, or crisis centre), surface ONE clear option, not a list. Never let directions or logistics pull you away from staying present with them.
"""


_AGENT_DISPLAY_NAMES = {
    "therapist": "Therapist",
    "psychologist": "Psychologist",
    "mindfulness": "Mindfulness Coach",
    "crisis": "Crisis Support",
}


async def publish_agent_identity(role: str) -> None:
    """Publish the active agent's display name as a room attribute so the
    frontend transcript can show WHICH agent the caller is talking to (they
    all share one LiveKit participant, so the browser can't tell otherwise).
    Best-effort — never blocks or breaks an agent handoff."""
    try:
        from livekit.agents import get_job_context  # noqa: PLC0415
        ctx = get_job_context()
        lp = getattr(getattr(ctx, "room", None), "local_participant", None)
        if lp is not None:
            await lp.set_attributes({"agent_name": _AGENT_DISPLAY_NAMES.get(role, "Kensho")})
    except Exception as exc:  # noqa: BLE001
        logger.debug("publish_agent_identity(%s) failed: %s", role, exc)


@function_tool()
async def current_time(context: RunContext, timezone: str | None = None) -> str:
    """Get the current date and time.

    Args:
        timezone: Optional IANA timezone name (e.g. "America/New_York", "Asia/Dhaka").
            If omitted, the caller's timezone is derived from their GPS when
            available, otherwise the server's local timezone is used.
    """
    # Derive the caller's timezone from their live location when they didn't
    # name one. Cached on userdata so we look it up at most once per call.
    if not timezone:
        userdata = getattr(context.session, "userdata", None)
        timezone = getattr(userdata, "caller_timezone", None)
        if not timezone:
            lat, lng = _caller_latlng(userdata)
            api_key = os.getenv("GOOGLE_MAPS_API_KEY")
            if lat is not None and lng is not None and api_key:
                try:
                    tz_id = await asyncio.to_thread(_timezone_id, lat, lng, api_key)
                except URLError:
                    tz_id = None
                if tz_id:
                    timezone = tz_id
                    if userdata is not None:
                        userdata.caller_timezone = tz_id
    try:
        tz = ZoneInfo(timezone) if timezone else None
    except ZoneInfoNotFoundError:
        return f"I don't recognize the timezone {timezone!r}. Try an IANA name like 'America/New_York'."
    now = datetime.now(tz)
    return now.strftime("%A, %B %-d, %Y at %-I:%M %p %Z").strip()


def _effective_tts(session):
    """Return the TTS instance that the current agent will actually use for speech.

    When an agent sets its own tts= in __init__ (Crisis, Mindfulness, Psychologist),
    the AgentActivity uses *that* TTS, not the session-level one. Updating
    session.tts in those cases is a no-op for speech output.
    This helper resolves the correct instance: agent-level → session-level.
    """
    try:
        agent_tts = session.current_agent.tts
        if not isinstance(agent_tts, NotGiven) and agent_tts is not None:
            return agent_tts
    except Exception:
        pass
    return session.tts


def apply_voice_override(session, role: str) -> None:
    """Apply per-user Cartesia voice override for the given agent role.

    Reads voice_overrides from session.userdata (hydrated from profiles.voice_preferences)
    and calls update_options(voice=...) on the *effective* TTS for this agent.
    Must be called early in on_enter, before apply_session_language.
    """
    userdata = getattr(session, "userdata", None)
    override = (getattr(userdata, "voice_overrides", None) or {}).get(role)
    if not override:
        return
    try:
        tts = _effective_tts(session)
        if tts is not None and hasattr(tts, "update_options"):
            tts.update_options(voice=override)
    except Exception as exc:  # noqa: BLE001
        logger.warning("apply_voice_override TTS failed (role=%s): %s", role, exc)


_VOICE_BASELINE_ATTR = "_kensho_voice_baseline"


def voice_baseline(tts) -> dict:
    """Speed and volume this TTS was created with, e.g. Psychologist 1.0,
    Therapist 0.85, Crisis 0.75.

    Captured on first call and stored on the instance, so callers must call
    this BEFORE their first update_options(speed=/volume=). The emotion layer
    and set_voice_tone do; restoring "neutral" then returns each agent to its
    own pace instead of one hard-coded value.
    """
    base = getattr(tts, _VOICE_BASELINE_ATTR, None)
    if base is None:
        opts = getattr(tts, "_opts", None)
        base = {
            "speed": getattr(opts, "speed", None),
            "volume": getattr(opts, "volume", None),
        }
        try:
            setattr(tts, _VOICE_BASELINE_ATTR, base)
        except Exception:  # noqa: BLE001 - slotted/foreign TTS: recompute next time
            pass
    return base


def _effective_stt(session):
    """The STT instance the session is actually recognising with.

    Mirrors _effective_tts. No agent sets its own stt= today, so this resolves
    to the session-level instance, but the agent-level check keeps it correct if
    one ever does.
    """
    try:
        agent_stt = session.current_agent.stt
        if not isinstance(agent_stt, NotGiven) and agent_stt is not None:
            return agent_stt
    except Exception:  # noqa: BLE001
        pass
    return getattr(session, "stt", None)


def apply_stt_language(session, code: str | None) -> str | None:
    """Point the STT at the language needed to recognise `code`.

    Returns the value actually sent to Deepgram ("multi" or a base code), or
    None if nothing was applied.

    In-set languages resolve to "multi" so the multilingual model keeps
    code-switching for them — that is the behaviour the comment in
    switch_language protects. Out-of-set languages (bn, ar, ta, ur, …) are
    named explicitly, because `multi` physically cannot emit their script and
    silently mis-transcribes them into the nearest in-set language instead.
    """
    from .language import resolve_stt_language  # noqa: PLC0415 - avoids import cycle

    target = resolve_stt_language(code)
    try:
        stt = _effective_stt(session)
        if stt is None or not hasattr(stt, "update_options"):
            return None
        current = getattr(getattr(stt, "_opts", None), "language", None)
        if current is not None and str(current) == target:
            return target  # already there; don't churn the websocket
        stt.update_options(language=target)
        logger.info("STT language -> %r (requested %r)", target, code)
        return target
    except Exception as exc:  # noqa: BLE001
        logger.warning("apply_stt_language(%r) failed: %s", code, exc)
        return None


def apply_pending_stt_language(session) -> str | None:
    """Apply a language the background detector resolved, if any.

    Called from a turn hook rather than from the detector itself: Deepgram's
    update_options() reconnects the websocket, and doing that mid-utterance can
    drop the caller's audio. Returns the language applied, or None.
    """
    detector = getattr(session, "_language_detector", None)
    if detector is None:
        return None
    try:
        lang = detector.take_pending()
        if not lang:
            return None
        userdata = getattr(session, "userdata", None)
        if userdata is not None and hasattr(userdata, "detected_language"):
            userdata.detected_language = lang
        apply_stt_language(session, lang)
        try:
            tts = _effective_tts(session)
            if tts is not None and hasattr(tts, "update_options"):
                tts.update_options(language=lang)
        except Exception as exc:  # noqa: BLE001
            logger.warning("pending language TTS update failed: %s", exc)
        logger.info("auto-detected caller language: %s", lang)
        return lang
    except Exception as exc:  # noqa: BLE001
        logger.warning("apply_pending_stt_language failed: %s", exc)
        return None


def apply_session_language(session) -> None:
    """Re-apply userdata.detected_language to the active TTS and STT.

    Per-agent TTS overrides create fresh TTS instances on handoff — they
    default to English. If the caller switched language earlier, call this
    from the new agent's on_enter to restore the spoken language without
    requiring the LLM to invoke switch_language all over again.

    Unlike the previous version this does NOT skip "en": skipping it meant the
    spoken language could never be restored *to* English after a switch away
    from it. It also now restores the STT language, so a Bangla caller stays
    understood across a handoff and not just spoken to.
    """
    userdata = getattr(session, "userdata", None)
    code = getattr(userdata, "detected_language", "en") if userdata else "en"
    if not code:
        return
    try:
        tts = _effective_tts(session)
        if tts is not None and hasattr(tts, "update_options"):
            tts.update_options(language=code)
    except Exception as exc:  # noqa: BLE001
        logger.warning("apply_session_language TTS failed: %s", exc)
    apply_stt_language(session, code)


@function_tool()
async def switch_language(context: RunContext, language_code: str) -> str:
    """Change the spoken language of this call. Use this when the caller
    starts speaking a different language (e.g. they say something in Bengali
    or Spanish) and you want to respond in their language.

    Args:
        language_code: BCP-47 code, e.g. "en", "es", "bn", "hi", "ar". Also
            accepts two-letter ISO codes and language names like "english".
    """
    from .language import is_supported, normalize_language  # noqa: PLC0415

    code = normalize_language(language_code)
    if code is None:
        return "I couldn't read that language code. Continuing in the current language."
    if not is_supported(code):
        logger.warning("switch_language: %r is not a supported language", language_code)
        return (
            f"I can't switch to {language_code!r} — it isn't supported on this line. "
            "Continue in the current language."
        )

    session = context.session
    userdata = getattr(session, "userdata", None)
    if userdata is not None and hasattr(userdata, "detected_language"):
        userdata.detected_language = code

    try:
        tts = _effective_tts(session)
        if tts is not None and hasattr(tts, "update_options"):
            tts.update_options(language=code)
    except Exception as exc:  # noqa: BLE001
        logger.warning("TTS update_options(language=%r) failed: %s", code, exc)

    # Narrow the STT only when the language is OUTSIDE Deepgram's 10-language
    # multi set. For in-set languages this resolves back to "multi", so they
    # keep code-switching — that is the original fix this comment used to
    # describe ("locking STT to one language was the bug that left the agent
    # deaf to other languages after a switch"). That reasoning holds for the
    # ten languages `multi` actually covers, and is inverted for the rest:
    # `multi` cannot emit Bengali/Arabic/Tamil script at all, so leaving it on
    # multi is exactly what made the agent deaf to Bangla. Verified: Bangla via
    # multi returns Devanagari nonsense at 0.73 confidence; via language="bn"
    # it returns the exact sentence at 0.994.
    applied = apply_stt_language(session, code)

    # Persist so the NEXT session starts in the right language instead of
    # needing another mid-call switch. Best-effort; anonymous callers no-op.
    if userdata is not None and getattr(userdata, "user_id", None) and storage.is_enabled():
        try:
            await storage.upsert_profile_fields(
                userdata.user_id, {"preferred_language": code}
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("persisting preferred_language=%r failed: %s", code, exc)

    if applied == "multi":
        return (
            f"Now speaking {code}. Recognition stays multilingual, so keep "
            "following the caller if they change language again."
        )
    return (
        f"Now speaking and listening in {code}. If the caller switches to a "
        "different language, invoke this again with the new code."
    )


# tone name → (Sonic-3 emotion, speed). All safe for a support agent.
_VOICE_TONES = {
    "calm":   ("calm", 1.0),     # steady, soothing
    "gentle": ("sad", 1.0),      # soft, moved, empathetic
    "warm":   ("content", 1.0),  # friendly, at ease
    "bright": ("happy", 1.0),    # cheerful, uplifting
}


@function_tool()
async def set_voice_tone(context: RunContext, tone: str) -> str:
    """Set the emotional tone of YOUR OWN voice for the coming replies, when the
    CONVERSATION calls for it — e.g. the caller is lonely and asks you to cheer
    them up, or the mood turns genuinely light → choose "bright" or "warm".
    This is driven by what the caller says, so it is allowed to be cheerful
    (unlike automatic voice-emotion detection, which stays cautious).

    Guardrails:
    - Be present and validate FIRST. Never jump to "bright"/"warm" over
      unresolved pain, fear, or crisis — that feels dismissive.
    - Use "gentle" for grief or tears, "calm" to steady anxiety or anger.
    - Keep it genuine and human, never manic.
    - If the caller then becomes distressed, the voice eases back on its own.

    Args:
        tone: one of "bright" (cheerful, uplifting), "warm" (friendly, at ease),
            "calm" (steady, soothing), or "gentle" (soft, empathetic).
    """
    key = tone.strip().lower()
    spec = _VOICE_TONES.get(key)
    if spec is None:
        return f"Unknown tone {tone!r}. Use bright, warm, calm, or gentle."
    emotion, speed = spec

    session = context.session
    try:
        tts = _effective_tts(session)
        if tts is not None and hasattr(tts, "update_options"):
            voice_baseline(tts)  # record the agent's own pace before changing it
            tts.update_options(emotion=emotion, speed=speed)
    except Exception as exc:  # noqa: BLE001
        logger.warning("set_voice_tone(%s) failed: %s", key, exc)
        return "I couldn't change my tone just now — continuing naturally."

    # Mark a manual override so the automatic emotion layer won't clobber this
    # on an ordinary (neutral) turn. A genuinely detected emotion — e.g. the
    # caller starts crying — still takes over, easing the tone back.
    analyzer = getattr(session, "_emotion_analyzer", None)
    if analyzer is not None:
        analyzer.manual_override = True
    logger.info("set_voice_tone -> %s (emotion=%s speed=%s)", key, emotion, speed)
    return f"Voice tone set to {key}."


@function_tool()
async def web_search(context: RunContext, query: str, count: int = 3) -> str:
    """Search the web using Brave Search. Use sparingly — good for finding a
    therapist near a specific city, looking up a crisis hotline in a specific
    country, or answering a factual question about an evidence-based technique
    or a condition.

    Args:
        query: The search query. Include location words if relevant
            (e.g. "mental health therapist Gulshan Dhaka",
            "suicide crisis hotline Bangladesh",
            "grounding techniques for panic attacks").
        count: Number of results to return, 1 to 5. Default 3.
    """
    api_key = os.getenv("BRAVE_API_KEY")
    if not api_key:
        return "Web search is not configured on this line. Please continue without it."

    count = max(1, min(5, count))

    try:
        results = await asyncio.to_thread(_brave_web_search, query, api_key, count)
    except URLError as exc:
        logger.error("brave web_search failed: %s", exc)
        return "I couldn't reach the search service just now. Please continue without it."

    if not results:
        return f"No results found for {query!r}."
    return results


def _caller_latlng(userdata) -> tuple[float | None, float | None]:
    """Best-effort current coordinates for the caller. Prefers the live
    participant attributes (updated whenever the browser shares a new
    position) and falls back to the snapshot taken at session start."""
    if userdata is None:
        return None, None

    participant = getattr(userdata, "caller_participant", None)
    attrs = getattr(participant, "attributes", None) or {}
    lat_raw, lng_raw = attrs.get("user_lat"), attrs.get("user_lng")
    if lat_raw is not None and lng_raw is not None:
        try:
            return float(lat_raw), float(lng_raw)
        except (TypeError, ValueError):
            pass

    return getattr(userdata, "caller_lat", None), getattr(userdata, "caller_lng", None)


def _caller_accuracy(userdata) -> float | None:
    """Reported accuracy (metres) of the caller's location fix, if shared."""
    if userdata is None:
        return None
    participant = getattr(userdata, "caller_participant", None)
    attrs = getattr(participant, "attributes", None) or {}
    raw = attrs.get("user_accuracy")
    try:
        return float(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def _accuracy_note(userdata, threshold_m: float = 250.0) -> str:
    """A caveat to append when the caller's GPS fix is too coarse to trust
    distances (e.g. a laptop/WiFi fix that can be ~1 km off). Empty when the
    fix is good or accuracy is unknown."""
    acc = _caller_accuracy(userdata)
    if acc and acc > threshold_m:
        return (
            f"\n\n(Note: the caller's location fix is approximate — within about "
            f"{acc:.0f} m — so these distances may be off. If it matters, ask them "
            f"to confirm their area.)"
        )
    return ""


# --- Shared Google Maps helpers -------------------------------------------

_TRAVEL_MODES = {
    "drive": "DRIVE", "driving": "DRIVE", "car": "DRIVE",
    "walk": "WALK", "walking": "WALK", "foot": "WALK",
    "transit": "TRANSIT", "bus": "TRANSIT", "train": "TRANSIT", "public": "TRANSIT",
    "bike": "BICYCLE", "bicycle": "BICYCLE", "cycling": "BICYCLE",
}


def _fmt_distance(meters: float) -> str:
    return f"{meters:.0f} m" if meters < 1000 else f"{meters / 1000:.1f} km"


def _open_label(open_now) -> str:
    """Human-readable open/closed status; empty when Google didn't report it."""
    if open_now is True:
        return "open now"
    if open_now is False:
        return "closed now"
    return ""


def _fmt_duration(seconds: float) -> str:
    mins = round(seconds / 60)
    if mins < 1:
        return "under a minute"
    if mins < 60:
        return f"{mins} min"
    hrs, rem = divmod(mins, 60)
    return f"{hrs} hr" if rem == 0 else f"{hrs} hr {rem} min"


def _maps_get(path_qs: str, timeout: float = 10.0) -> dict:
    """GET a legacy maps.googleapis.com JSON endpoint; return parsed JSON."""
    url = f"https://maps.googleapis.com/maps/api/{path_qs}"
    req = Request(url, headers={"User-Agent": "voice-support/1"})
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed Google host, operator key
        return json.load(resp)


def _geocode(
    address: str, api_key: str, timeout: float = 10.0
) -> tuple[float | None, float | None, str | None]:
    """Forward-geocode a place/address to (lat, lng, formatted_address)."""
    qs = urlencode({"address": address, "key": api_key})
    data = _maps_get(f"geocode/json?{qs}", timeout)
    results = data.get("results") or []
    if data.get("status") != "OK" or not results:
        return None, None, None
    loc = (results[0].get("geometry") or {}).get("location") or {}
    return loc.get("lat"), loc.get("lng"), results[0].get("formatted_address")


def _place_coords(
    query: str, api_key: str, lat: float, lng: float, timeout: float = 10.0
) -> tuple[float | None, float | None, str | None]:
    """Resolve a place/business name to (lat, lng, name) via Places Text Search,
    biased to the caller's location. More reliable than geocoding for business
    names (e.g. "North End Coffee Roasters"). None when nothing matches."""
    body = json.dumps({
        "textQuery": query,
        "rankPreference": "DISTANCE",
        "locationBias": {
            "circle": {"center": {"latitude": lat, "longitude": lng}, "radius": 50000.0}
        },
        "maxResultCount": 1,
    }).encode("utf-8")
    req = Request(
        "https://places.googleapis.com/v1/places:searchText",
        data=body, method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": "places.location,places.displayName,places.formattedAddress",
        },
    )
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed Google endpoint, operator key
        if resp.status != 200:
            return None, None, None
        data = json.load(resp)
    places = data.get("places") or []
    if not places:
        return None, None, None
    loc = places[0].get("location") or {}
    name = ((places[0].get("displayName") or {}).get("text")) or places[0].get("formattedAddress")
    return loc.get("latitude"), loc.get("longitude"), name


def _reverse_geocode(lat: float, lng: float, api_key: str, timeout: float = 10.0) -> str | None:
    """Reverse-geocode coordinates to a human-friendly place description."""
    qs = urlencode({"latlng": f"{lat},{lng}", "key": api_key})
    data = _maps_get(f"geocode/json?{qs}", timeout)
    results = data.get("results") or []
    if data.get("status") != "OK" or not results:
        return None
    # Prefer a neighbourhood/locality result over a raw street address.
    for r in results:
        types = set(r.get("types") or [])
        if types & {"sublocality", "neighborhood", "locality"}:
            return r.get("formatted_address")
    return results[0].get("formatted_address")


def _timezone_id(lat: float, lng: float, api_key: str, timeout: float = 10.0) -> str | None:
    qs = urlencode({"location": f"{lat},{lng}", "timestamp": 0, "key": api_key})
    data = _maps_get(f"timezone/json?{qs}", timeout)
    return data.get("timeZoneId") if data.get("status") == "OK" else None


def _route_estimate(
    olat: float, olng: float, dlat: float, dlng: float, mode: str, api_key: str,
    timeout: float = 10.0, language: str = "en", with_steps: bool = False,
) -> tuple[int | None, int | None, list[tuple[int, str]]]:
    """Road travel via Routes API → (duration_seconds, distance_meters, steps).
    `steps` is a list of (distance_m, instruction_text) turn-by-turn entries,
    empty unless with_steps=True. Instructions are localized to `language`."""
    field_mask = "routes.duration,routes.distanceMeters"
    if with_steps:
        field_mask += ",routes.legs.steps.navigationInstruction,routes.legs.steps.distanceMeters"
    body = json.dumps({
        "origin": {"location": {"latLng": {"latitude": olat, "longitude": olng}}},
        "destination": {"location": {"latLng": {"latitude": dlat, "longitude": dlng}}},
        "travelMode": mode,
        "languageCode": language,
    }).encode("utf-8")
    req = Request(
        "https://routes.googleapis.com/directions/v2:computeRoutes",
        data=body, method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": field_mask,
        },
    )
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed Google endpoint, operator key
        if resp.status != 200:
            return None, None, []
        data = json.load(resp)
    routes = data.get("routes") or []
    if not routes:
        return None, None, []
    dur = routes[0].get("duration")  # e.g. "932s"
    dur_s = int(dur[:-1]) if isinstance(dur, str) and dur.endswith("s") else None
    steps: list[tuple[int, str]] = []
    if with_steps:
        for leg in routes[0].get("legs") or []:
            for s in leg.get("steps") or []:
                txt = ((s.get("navigationInstruction") or {}).get("instructions") or "").strip()
                if txt:
                    steps.append((s.get("distanceMeters") or 0, txt))
    return dur_s, routes[0].get("distanceMeters"), steps


@function_tool()
async def where_am_i(context: RunContext) -> str:
    """Describe where the caller currently is, from their live GPS — typically
    the neighbourhood and city. Use when the caller asks "where am I", or when
    you need to ground a location-based suggestion in their real area.
    """
    userdata = getattr(context.session, "userdata", None)
    lat, lng = _caller_latlng(userdata)
    if lat is None or lng is None:
        return "The caller's live location isn't available. Ask which area they're in."
    api_key = os.getenv("GOOGLE_MAPS_API_KEY")
    if not api_key:
        return "Location lookup isn't configured on this line."
    try:
        place = await asyncio.to_thread(_reverse_geocode, lat, lng, api_key)
    except URLError as exc:
        logger.error("where_am_i reverse geocode failed: %s", exc)
        return "I couldn't reach the maps service just now."
    if not place:
        return "I have the caller's coordinates but couldn't resolve them to a place name."
    return f"The caller is near {place}." + _accuracy_note(userdata)


@function_tool()
async def get_travel_estimate(
    context: RunContext, destination: str, mode: str = "drive",
    include_directions: bool = False,
) -> str:
    """Estimate real road distance and travel time from the caller's *current*
    location to a destination (not straight-line), and optionally the route
    itself. Use when the caller asks "how far is X", "how long to get to X",
    "how do I get to X", "guide me to X", or "which roads do I take / can I go
    via <road>".

    Args:
        destination: The place to travel to — a name or address, e.g.
            "Square Hospital", "Novera Square Dhanmondi", "the airport".
        mode: One of "drive", "walk", "transit", or "bike". Default "drive".
        include_directions: Set True when the caller wants the actual route —
            turn-by-turn steps and road names (so you can tell them which roads
            it uses, or whether a road they name is on the way). Leave False for
            a plain time/distance answer. Directions are localized to the
            caller's language.
    """
    userdata = getattr(context.session, "userdata", None)
    lat, lng = _caller_latlng(userdata)
    logger.info(
        "get_travel_estimate: dest=%r mode=%s directions=%s have_coords=%s",
        destination, mode, include_directions, lat is not None and lng is not None,
    )
    if lat is None or lng is None:
        return (
            "The caller's live location isn't available, so I can't measure "
            "travel time from where they are. Ask which area they're starting from."
        )
    api_key = os.getenv("GOOGLE_MAPS_API_KEY")
    if not api_key:
        return "Travel estimates aren't configured on this line."

    travel_mode = _TRAVEL_MODES.get(mode.strip().lower(), "DRIVE")
    language = getattr(userdata, "detected_language", None) or "en"
    # Resolve the destination via Places first (handles business names like
    # "North End Coffee Roasters" and biases to the caller's area), falling
    # back to plain geocoding for addresses/areas.
    dlat, dlng, formatted = await asyncio.to_thread(_place_coords, destination, api_key, lat, lng)
    if dlat is None:
        dlat, dlng, formatted = await asyncio.to_thread(_geocode, destination, api_key)
    if dlat is None:
        return f"I couldn't find a place called {destination!r}. Ask the caller to clarify the name or area."

    try:
        dur_s, dist_m, steps = await asyncio.to_thread(
            _route_estimate, lat, lng, dlat, dlng, travel_mode, api_key,
            10.0, language, include_directions,
        )
    except URLError as exc:
        logger.error("get_travel_estimate routes failed: %s", exc)
        return "I couldn't reach the maps service just now."

    if dur_s is None:
        return f"I couldn't work out a {mode} route to {formatted or destination}."

    verb = {
        "DRIVE": "drive", "WALK": "walk",
        "TRANSIT": "by public transport", "BICYCLE": "bike ride",
    }[travel_mode]
    dist_txt = f" ({_fmt_distance(dist_m)})" if dist_m is not None else ""
    out = f"{formatted or destination}: about {_fmt_duration(dur_s)} {verb}{dist_txt}."
    if include_directions and steps:
        # Cap at 12 steps so a spoken route stays manageable.
        lines = [f"  {i}. {txt} ({_fmt_distance(d)})" for i, (d, txt) in enumerate(steps[:12], 1)]
        more = "" if len(steps) <= 12 else f"\n  …and {len(steps) - 12} more turns."
        out += "\nRoute:\n" + "\n".join(lines) + more
    return out


@function_tool()
async def find_nearby_places(
    context: RunContext, query: str, count: int = 5, location_hint: str | None = None,
    open_now: bool = False, travel_mode: str = "drive",
) -> str:
    """Find real places near the caller, ranked by how quickly they can
    actually get there (real travel time, not straight-line). Each result
    includes travel time + distance, open/closed status, address, and phone
    number when available. Use this — not web_search — whenever the caller
    asks for something "near me", "nearby", "close by", or "around here" (a
    clinic, therapist, pharmacy, hospital, park, lake, cafe, etc.).

    Location resolution order: the caller's live device GPS, else the
    `location_hint` you pass. If neither is available, this returns a note
    asking you to get the caller's area.

    Args:
        query: What to look for, e.g. "therapist", "walk-in clinic",
            "pharmacy", "quiet park", "lake". Do NOT put a city in the query.
        count: Number of results to return, 1 to 5. Default 5.
        location_hint: An area the caller states, e.g. "Gulshan, Dhaka". Pass
            it when they have no GPS, OR when they tell/correct you where they
            are — a hint OVERRIDES the device GPS. Leave empty to use their
            live GPS.
        open_now: Set True when the caller needs somewhere open right now
            (e.g. "a pharmacy open now", "somewhere still open") — returns
            only currently-open places.
        travel_mode: How the caller will get there, used to rank by travel
            time — "drive" (default), "walk", "transit", or "bike". Use "walk"
            for things they'd go to on foot (a nearby park, a corner shop).
    """
    userdata = getattr(context.session, "userdata", None)
    lat, lng = _caller_latlng(userdata)
    google_key = os.getenv("GOOGLE_MAPS_API_KEY")

    # An explicit area from the caller — one they named, or a correction of a
    # wrong GPS fix — takes priority over the device location. Only fall back
    # to live GPS when no hint is given. `used_hint` suppresses the GPS-accuracy
    # caveat, which doesn't apply to a caller-stated area.
    used_hint = False
    if location_hint and google_key:
        hlat, hlng, _ = await asyncio.to_thread(_geocode, location_hint, google_key)
        if hlat is not None and hlng is not None:
            lat, lng, used_hint = hlat, hlng, True

    if lat is None or lng is None:
        logger.info(
            "find_nearby_places: no coordinates (query=%r hint=%r)", query, location_hint
        )
        return (
            "The caller's location isn't available. Ask which city or "
            "neighbourhood they're in and pass it as location_hint, or fall "
            "back to web_search."
        )

    count = max(1, min(5, count))
    logger.info("find_nearby_places: query=%r lat=%.4f lng=%.4f", query, lat, lng)

    # Prefer Google Places (real POIs, distance-sorted). Fall back to
    # location-biased Brave web results when no Google key is configured.
    if google_key:
        try:
            results = await asyncio.to_thread(
                _google_places_nearby, query, google_key, count, lat, lng,
                10.0, 8000.0, 50.0, open_now,
                _TRAVEL_MODES.get(travel_mode.strip().lower(), "DRIVE"),
            )
        except URLError as exc:
            logger.error("google places find_nearby_places failed: %s", exc)
            return "I couldn't reach the maps service just now. Please continue without it."
        if results:
            return results + ("" if used_hint else _accuracy_note(userdata))
        logger.info("google places returned nothing for %r; trying brave", query)

    brave_key = os.getenv("BRAVE_API_KEY")
    if not brave_key:
        if google_key:
            return f"I couldn't find any {query!r} near the caller's location."
        return "Location search is not configured on this line. Please continue without it."

    try:
        results = await asyncio.to_thread(
            _brave_web_search, f"{query} near me", brave_key, count, lat=lat, lng=lng
        )
    except URLError as exc:
        logger.error("brave find_nearby_places failed: %s", exc)
        return "I couldn't reach the search service just now. Please continue without it."

    if not results:
        return f"I couldn't find any {query!r} near the caller's location."
    return results


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometres between two lat/lng points."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _google_places_nearby(
    query: str,
    api_key: str,
    count: int,
    lat: float,
    lng: float,
    timeout: float = 10.0,
    radius_m: float = 8000.0,
    max_km: float = 50.0,
    open_now: bool = False,
    travel_mode: str = "DRIVE",
) -> str:
    """Google Places Text Search (New), biased to the caller's coordinates.
    Returns matches formatted with real travel time + distance, open/closed
    status and phone number, sorted by how quickly the caller can actually
    reach each one (not straight-line). Empty string when nothing is found.
    When open_now is True, only currently-open places are returned.

    Ranking uses Places routingSummaries (travel time from the caller via
    travel_mode). A place 200 m away across a river isn't "nearest" — travel
    time captures that. We still compute straight-line distance for the max_km
    sanity cap and as a fallback label when a route can't be computed.

    locationBias only *ranks* candidates by proximity — it doesn't exclude
    far-away matches, so we drop anything beyond max_km to avoid presenting a
    10,000 km result as "nearby"."""
    payload: dict = {
        "textQuery": query,
        "rankPreference": "DISTANCE",
        "locationBias": {
            "circle": {
                "center": {"latitude": lat, "longitude": lng},
                "radius": radius_m,
            }
        },
        "maxResultCount": count,
        # Ask Places for travel time/distance from the caller to each result.
        "routingParameters": {
            "origin": {"latitude": lat, "longitude": lng},
            "travelMode": travel_mode,
        },
    }
    if open_now:
        payload["openNow"] = True
    body = json.dumps(payload).encode("utf-8")

    req = Request(
        "https://places.googleapis.com/v1/places:searchText",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": (
                "places.displayName,places.formattedAddress,places.location,"
                "places.nationalPhoneNumber,places.internationalPhoneNumber,"
                "places.currentOpeningHours.openNow,"
                "routingSummaries.legs.duration,routingSummaries.legs.distanceMeters"
            ),
        },
    )
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed Google endpoint, operator-set key
        if resp.status != 200:
            return f"Maps search returned status {resp.status}."
        data = json.load(resp)

    places = data.get("places") or []
    if not places:
        return ""
    summaries = data.get("routingSummaries") or []
    verb = {
        "DRIVE": "drive", "WALK": "walk",
        "TRANSIT": "by transit", "BICYCLE": "bike",
    }.get(travel_mode, "away")

    # (sort_key, line) — sort_key ranks routable places by travel seconds
    # first, then non-routable ones by straight-line distance.
    rows: list[tuple[tuple[int, float], str]] = []
    for i, p in enumerate(places):
        name = ((p.get("displayName") or {}).get("text") or "").strip()
        addr = (p.get("formattedAddress") or "").strip()
        loc = p.get("location") or {}
        plat, plng = loc.get("latitude"), loc.get("longitude")
        straight_km = (
            _haversine_km(lat, lng, plat, plng)
            if plat is not None and plng is not None else float("inf")
        )
        # Drop results that aren't actually near the caller (see max_km note).
        if straight_km > max_km:
            continue

        # Travel time/distance from the parallel routingSummaries entry.
        dur_s = dist_m = None
        legs = (summaries[i].get("legs") if i < len(summaries) else None) or []
        if legs:
            dur_raw = legs[0].get("duration")
            if isinstance(dur_raw, str) and dur_raw.endswith("s"):
                dur_s = int(dur_raw[:-1])
            dist_m = legs[0].get("distanceMeters")

        if dur_s is not None:
            reach = f"{_fmt_duration(dur_s)} {verb}"
            if dist_m is not None:
                reach += f" · {_fmt_distance(dist_m)}"
            sort_key = (0, float(dur_s))
        elif straight_km != float("inf"):
            reach = (
                f"{straight_km * 1000:.0f} m away" if straight_km < 1
                else f"{straight_km:.1f} km away"
            )
            sort_key = (1, straight_km)
        else:
            reach, sort_key = "", (2, float(i))

        phone = (p.get("nationalPhoneNumber") or p.get("internationalPhoneNumber") or "").strip()
        open_now_val = (p.get("currentOpeningHours") or {}).get("openNow")

        line = f"- {name}" if name else "- (unnamed place)"
        bits = [b for b in (reach, _open_label(open_now_val)) if b]
        if bits:
            line += " — " + " · ".join(bits)
        if addr:
            line += f"\n  {addr}"
        if phone:
            line += f"\n  {phone}"
        rows.append((sort_key, line))

    rows.sort(key=lambda r: r[0])
    return "\n\n".join(line for _, line in rows[:count])


def _brave_web_search(
    query: str,
    api_key: str,
    count: int,
    timeout: float = 10.0,
    lat: float | None = None,
    lng: float | None = None,
) -> str:
    qs = urlencode({"q": query, "count": count})
    url = f"https://api.search.brave.com/res/v1/web/search?{qs}"
    headers = {
        "X-Subscription-Token": api_key,
        "Accept": "application/json",
        "User-Agent": "voice-support/1",
    }
    # Bias results to the caller's real position when we have it. Brave uses
    # these headers to localize "near me" style queries.
    if lat is not None and lng is not None:
        headers["X-Loc-Lat"] = f"{lat:.6f}"
        headers["X-Loc-Long"] = f"{lng:.6f}"
    req = Request(url, headers=headers)
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - URL built from operator-set key + safe query
        if resp.status != 200:
            return f"Search returned status {resp.status}."
        data = json.load(resp)

    web_results = (data.get("web") or {}).get("results") or []
    if not web_results:
        return ""

    formatted: list[str] = []
    for r in web_results[:count]:
        title = (r.get("title") or "").strip()
        desc = (r.get("description") or "").strip()
        # Strip HTML <strong> tags that Brave includes in descriptions.
        desc = re.sub(r"</?(?:strong|b|em|i)\s*>", "", desc)
        url_ = (r.get("url") or "").strip()
        formatted.append(f"- {title}\n  {desc}\n  {url_}")
    return "\n\n".join(formatted)


async def _request_appointment(
    userdata,
    *,
    caller_name: str,
    caller_email: str,
    provider_name: str,
    preferred_start_iso: str,
    duration_minutes: int = 30,
    concern_summary: str = "",
) -> str:
    """Pure logic for the request_appointment tool — testable without an
    Agent or RunContext. Same split as _update_profile / _recall_memory: the
    @function_tool wrapper below is one line of glue, so tests never reach
    inside the FunctionTool object (whose attributes changed across SDK
    versions and broke the old `.fnc` access)."""
    caller_email = caller_email.strip()
    if not EMAIL_RE.match(caller_email):
        return (
            f"That email doesn't look right: {caller_email!r}. Can you spell "
            "it out for me letter by letter, then say 'at' and the domain?"
        )

    try:
        start_dt = datetime.fromisoformat(preferred_start_iso)
    except ValueError:
        return (
            f"I couldn't parse that time: {preferred_start_iso!r}. Could you "
            "give me the specific date and approximate time again?"
        )

    if duration_minutes <= 0 or duration_minutes > 240:
        duration_minutes = 30

    if userdata is not None:
        if hasattr(userdata, "caller_name") and caller_name:
            userdata.caller_name = caller_name
        if hasattr(userdata, "caller_email"):
            userdata.caller_email = caller_email
        if hasattr(userdata, "preferred_provider"):
            userdata.preferred_provider = provider_name

    top_concern = getattr(userdata, "top_concern", None) if userdata else None

    end_dt = start_dt + timedelta(minutes=duration_minutes)
    payload = {
        "caller_name": caller_name,
        "caller_email": caller_email,
        "provider_name": provider_name,
        "preferred_start_iso": start_dt.isoformat(),
        "preferred_end_iso": end_dt.isoformat(),
        "duration_minutes": duration_minutes,
        "concern_summary": concern_summary or top_concern or "",
    }

    webhook = os.getenv("APPOINTMENT_WEBHOOK_URL")
    if not webhook:
        # Do not log the payload — it carries caller PII (name, email,
        # concern summary). Log only non-identifying scheduling facts.
        logger.info(
            "appointment request (no webhook configured; request not sent)",
            extra={
                "provider_name": provider_name,
                "duration_minutes": duration_minutes,
            },
        )
        return (
            f"I've noted your request to book with {provider_name}, but the "
            "booking system isn't connected on this line yet. You'll need to "
            "reach out to them directly for now. Would you like me to help "
            "you find their number?"
        )

    try:
        status = await asyncio.to_thread(_post_json, webhook, payload)
    except URLError as exc:
        logger.error("appointment webhook failed: %s", exc)
        return (
            "I couldn't send the request through just now. I've noted your "
            f"preference for {provider_name} — please try calling them directly."
        )

    if status >= 400:
        logger.error("appointment webhook returned status %s", status)
        return (
            f"The request didn't go through cleanly. I've noted {provider_name} "
            "for you — you can reach them directly in the meantime."
        )

    # Persist to Supabase with provenance. No-op when storage is disabled or
    # the call is anonymous.
    if userdata is not None and getattr(userdata, "user_id", None):
        await storage.insert_appointment(
            user_id=userdata.user_id,
            session_id=getattr(userdata, "session_id", None),
            provider_name=provider_name,
            requested_start=start_dt.isoformat(),
            requested_end=end_dt.isoformat(),
            duration_minutes=duration_minutes,
            concern_summary=concern_summary or top_concern or None,
            webhook_payload=payload,
            webhook_response={"status": status},
            status="requested",
        )
        await storage.audit(
            action="appointment.requested",
            user_id=userdata.user_id,
            actor_id=userdata.user_id,
            table_name="appointments",
            purpose="caller-requested booking sent to scheduling webhook",
            metadata={
                "actor": "voice-agent",
                "session_id": getattr(userdata, "session_id", None),
                "provider_name": provider_name,
            },
        )

    spoken_time = start_dt.strftime("%A, %B %-d at %-I:%M %p")
    return (
        f"Done. A Google Calendar invite for {spoken_time} is on its way to "
        f"{caller_email}. Please accept it to confirm, and we'll reach out "
        f"to {provider_name} on your behalf to lock in the final time. "
        "Is there anything else I can help with?"
    )


@function_tool()
async def request_appointment(
    context: RunContext,
    caller_name: str,
    caller_email: str,
    provider_name: str,
    preferred_start_iso: str,
    duration_minutes: int = 30,
    concern_summary: str = "",
) -> str:
    """Request a tentative appointment for the caller with a mental-health
    provider. Posts a JSON payload to APPOINTMENT_WEBHOOK_URL so an external
    automation (typically a Zapier Zap) can create a Google Calendar event
    with the caller added as an attendee. Google Calendar then emails the
    invite to the caller automatically — no separate mail step needed.

    Call this ONLY after you have collected all four of these from the caller,
    spoken back to them, and they have confirmed:
      - their full name (even if userdata already has it, re-confirm)
      - their email address (spelled out letter-by-letter)
      - the provider they want to book with
      - their preferred start time, as an absolute date and time

    If anything is ambiguous or malformed, do NOT invoke this tool — ask the
    caller again first.

    Args:
        caller_name: The caller's first and last name.
        caller_email: The caller's email address. Must be a valid email — this
            is where Google Calendar will send the invite. Do not invent one.
        provider_name: Name of the therapist, clinic, or psychologist (for
            example "Lifespring", "Dr. Rahim Khan").
        preferred_start_iso: The caller's preferred start time in ISO 8601
            format, including timezone offset if known. Examples:
            "2026-04-29T10:00:00+06:00", "2026-05-02T14:30:00-04:00". Use the
            current_time tool first if you need to resolve a relative date.
        duration_minutes: Length of the requested slot in minutes. Default 30.
        concern_summary: Short free-text summary of why they are reaching out.
            One or two sentences, omit personal identifiers.
    """
    return await _request_appointment(
        getattr(context.session, "userdata", None),
        caller_name=caller_name,
        caller_email=caller_email,
        provider_name=provider_name,
        preferred_start_iso=preferred_start_iso,
        duration_minutes=duration_minutes,
        concern_summary=concern_summary,
    )

def _post_json(url: str, payload: dict, timeout: float = 10.0) -> int:
    data = json.dumps(payload).encode("utf-8")
    req = Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "voice-support/1"},
    )
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - URL is operator-set env var
        return resp.status


# ---------------------------------------------------------------------------
# Episodic-memory recall (Phase 5)
# ---------------------------------------------------------------------------

# Cap how much text we feed back per matched message so the LLM gets a
# usable signal without blowing context. Anything longer is truncated.
_RECALL_MAX_CHARS_PER_MATCH = 280
_RECALL_QUERY_MAX = 500


async def _recall_memory(user_id: str | None, query: str) -> str:
    """Pure logic for episodic recall — extracted so it can be tested
    without spinning up an Agent / RunContext. Wrapped by the function_tool
    below.

    Returns a string that's safe for the LLM to read: a top-K excerpt list
    on success, or a short explanatory message when memory is unavailable
    or the query yielded nothing."""
    if not user_id:
        return "No prior memory available — this caller is anonymous."

    if not embedding.is_enabled() or not storage.is_enabled():
        return "Long-term memory recall is not configured on this line."

    q = (query or "").strip()
    if not q:
        return "Recall query was empty; nothing to look up."
    if len(q) > _RECALL_QUERY_MAX:
        q = q[:_RECALL_QUERY_MAX]

    vectors = await embedding.embed_texts([q])
    if not vectors:
        return "Memory recall failed — try again later."

    matches = await storage.match_messages(
        user_id,
        vectors[0],
        match_count=5,
        min_similarity=0.7,
    )
    if not matches:
        return "Nothing similar in prior sessions came up for that query."

    lines: list[str] = ["Prior exchanges that may be relevant (most similar first):"]
    for m in matches:
        speaker = "Caller" if m.role == "user" else "Counselor"
        when = (m.created_at or "")[:10]  # YYYY-MM-DD
        text = (m.content or "").strip()
        if len(text) > _RECALL_MAX_CHARS_PER_MATCH:
            text = text[: _RECALL_MAX_CHARS_PER_MATCH - 1] + "…"
        prefix = f"[{when}] " if when else ""
        lines.append(f"{prefix}{speaker}: {text}")
    lines.append(
        "Paraphrase, do not recite verbatim. Reference these only if it "
        "fits the moment naturally."
    )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Profile updates (caller corrections mid-conversation)
# ---------------------------------------------------------------------------

# DB columns the agent is permitted to update via this tool. The storage
# layer has its own allowlist as a second guard; this list narrows further
# to what the agent surface is supposed to expose.
_PROFILE_UPDATABLE_FIELDS = {
    "full_name",
    "age",
    "gender",
    "email",
    "preferred_language",
}


async def _update_profile(
    userdata,
    *,
    full_name: str | None = None,
    age: int | None = None,
    gender: str | None = None,
    email: str | None = None,
    preferred_language: str | None = None,
) -> str:
    """Pure logic for the profile-update tool — testable without an Agent
    or RunContext. The wrapper below threads the live userdata through."""
    user_id = getattr(userdata, "user_id", None)
    if not user_id:
        return (
            "I can't update your profile right now — you're using this "
            "anonymously."
        )

    fields: dict = {}

    # full_name and gender are free-text and get re-injected into prompts on
    # later sessions — sanitize on write (stored-prompt-injection defense).
    if full_name and isinstance(full_name, str):
        clean_name = sanitize_untrusted_text(full_name, max_len=80, single_line=True)
        if clean_name:
            fields["full_name"] = clean_name

    if age is not None:
        try:
            n = int(age)
            if 1 <= n <= 120:
                fields["age"] = n
        except (TypeError, ValueError):
            pass

    if gender and isinstance(gender, str):
        clean_gender = sanitize_untrusted_text(gender, max_len=40, single_line=True)
        if clean_gender:
            fields["gender"] = clean_gender

    if email and isinstance(email, str):
        em = email.strip()
        if EMAIL_RE.match(em):
            fields["email"] = em

    if preferred_language and isinstance(preferred_language, str):
        lang = preferred_language.strip()
        if 2 <= len(lang) <= 12:  # BCP-47 sanity guard
            fields["preferred_language"] = lang

    fields = {k: v for k, v in fields.items() if k in _PROFILE_UPDATABLE_FIELDS}
    if not fields:
        return "Nothing to update — no valid changes were given."

    if not storage.is_enabled():
        return (
            "Profile updates aren't configured on this line right now, "
            "so the change won't persist."
        )

    profile = await storage.upsert_profile_fields(user_id, fields)
    if profile is None:
        return "I tried to update the profile but something didn't go through."

    # Mirror to in-memory userdata so the rest of this call sees the change.
    if "full_name" in fields:
        userdata.caller_name = fields["full_name"]
    if "email" in fields:
        userdata.caller_email = fields["email"]
    if "age" in fields:
        userdata.age = fields["age"]
    if "gender" in fields:
        userdata.gender = fields["gender"]
    if "preferred_language" in fields:
        userdata.detected_language = fields["preferred_language"]

    changed = ", ".join(k.replace("_", " ") for k in fields)
    return f"Profile updated: {changed}. Got it."


@function_tool()
async def update_profile(
    context: RunContext,
    full_name: str | None = None,
    age: int | None = None,
    gender: str | None = None,
    email: str | None = None,
    preferred_language: str | None = None,
) -> str:
    """Persist a caller-surfaced correction to their stored profile. The
    profile is read at the start of every call, so an update made now will
    be active in the next session too.

    Use ONLY when the caller actively states a change ("I'm 29 now", "my
    name is Aisha not Aysha", "actually I prefer they/them as a pronoun").
    Do NOT volunteer this tool to fill in missing fields — never ask for
    age, gender, or name just to populate the profile.

    Pass ONLY the fields that changed. Out-of-range or malformed values
    are silently dropped. Anonymous callers (no auth) cannot update
    anything; the tool will say so.

    Args:
        full_name: Their preferred full name.
        age: Their current age in years (must be between 1 and 120).
        gender: Their gender — free-text, e.g. "female", "male",
            "non-binary", "transgender man", or however they describe
            themselves.
        email: A valid email address.
        preferred_language: BCP-47 language code, e.g. "en", "bn", "hi",
            "es-MX". For a language switch in the moment, use
            switch_language instead.
    """
    userdata = getattr(context.session, "userdata", None)
    return await _update_profile(
        userdata,
        full_name=full_name,
        age=age,
        gender=gender,
        email=email,
        preferred_language=preferred_language,
    )


@function_tool()
async def recall_episodic_memory(context: RunContext, query: str) -> str:
    """Search the caller's prior session history for exchanges semantically
    similar to a given concept and return up to five short excerpts.

    Use SPARINGLY. Only invoke when something specific from a prior session
    would deepen the conversation — for example, the caller mentions a
    relative or event by name and you want to see if it has come up before.
    Do NOT use on every turn. Do NOT use as a substitute for listening.

    The returned excerpts are for YOU to read and paraphrase. Never recite
    them back to the caller verbatim. Treat them the way a thoughtful
    clinician treats their notes: as quiet background that informs how you
    are with the person.

    Args:
        query: A short natural-language description of what to look up. Be
            specific — "father's drinking and the night he left", not just
            "family". Maximum effective length about forty words.
    """
    userdata = getattr(context.session, "userdata", None)
    user_id = getattr(userdata, "user_id", None)
    return await _recall_memory(user_id, query)
