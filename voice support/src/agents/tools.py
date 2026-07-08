import asyncio
import json
import logging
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


@function_tool()
async def current_time(context: RunContext, timezone: str | None = None) -> str:
    """Get the current date and time.

    Args:
        timezone: Optional IANA timezone name (e.g. "America/New_York", "Asia/Dhaka").
            If omitted, uses the server's local timezone.
    """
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


def apply_session_language(session) -> None:
    """Re-apply userdata.detected_language to the active TTS/STT.

    Per-agent TTS overrides create fresh TTS instances on handoff — they
    default to English. If the caller switched language earlier, call this
    from the new agent's on_enter to restore the spoken language without
    requiring the LLM to invoke switch_language all over again.
    """
    userdata = getattr(session, "userdata", None)
    code = getattr(userdata, "detected_language", "en") if userdata else "en"
    if not code or code == "en":
        return
    try:
        tts = _effective_tts(session)
        if tts is not None and hasattr(tts, "update_options"):
            tts.update_options(language=code)
    except Exception as exc:  # noqa: BLE001
        logger.warning("apply_session_language TTS failed: %s", exc)
    try:
        if session.stt is not None and hasattr(session.stt, "update_options"):
            session.stt.update_options(language=code)
    except Exception as exc:  # noqa: BLE001
        logger.warning("apply_session_language STT failed: %s", exc)


@function_tool()
async def switch_language(context: RunContext, language_code: str) -> str:
    """Change the spoken language of this call. Use this when the caller
    starts speaking a different language (e.g. they say something in Bengali
    or Spanish) and you want to respond in their language.

    Args:
        language_code: BCP-47 code, e.g. "en", "es", "bn", "hi", "ar". Also
            accepts two-letter ISO codes and language names like "english".
    """
    code = language_code.strip().lower()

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

    try:
        if session.stt is not None and hasattr(session.stt, "update_options"):
            session.stt.update_options(language=code)
    except Exception as exc:  # noqa: BLE001
        logger.warning("STT update_options(language=%r) failed: %s", code, exc)

    return f"Language switched to {code}. Reply in {code} from now on."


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


@function_tool()
async def find_nearby_places(context: RunContext, query: str, count: int = 5) -> str:
    """Find real places near the caller's *current* physical location using
    their live device GPS (shared from their browser). Use this — not
    web_search — whenever the caller asks for something "near me", "nearby",
    "close by", or "around here" (a clinic, therapist, pharmacy, hospital,
    park, lake, cafe, etc.).

    If the caller's location is not available (they declined the browser
    permission, or are on a device without GPS), this returns a note telling
    you to ask which city or area they are in and then use web_search with
    that place name.

    Args:
        query: What to look for, e.g. "therapist", "walk-in clinic",
            "pharmacy open now", "quiet park", "lake". Do NOT put a city in
            the query — the caller's coordinates are attached automatically.
        count: Number of results to return, 1 to 5. Default 5.
    """
    userdata = getattr(context.session, "userdata", None)
    lat, lng = _caller_latlng(userdata)
    if lat is None or lng is None:
        return (
            "The caller's live location isn't available (they may not have "
            "granted location access). Ask which city or neighbourhood they're "
            "in, then call web_search with that place name in the query."
        )

    api_key = os.getenv("BRAVE_API_KEY")
    if not api_key:
        return "Location search is not configured on this line. Please continue without it."

    count = max(1, min(5, count))
    localized = f"{query} near me"

    try:
        results = await asyncio.to_thread(
            _brave_web_search, localized, api_key, count, lat=lat, lng=lng
        )
    except URLError as exc:
        logger.error("brave find_nearby_places failed: %s", exc)
        return "I couldn't reach the search service just now. Please continue without it."

    if not results:
        return f"I couldn't find any {query!r} near the caller's location."
    return results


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

    userdata = getattr(context.session, "userdata", None)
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
