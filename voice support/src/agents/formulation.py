"""Session notes and the aggregate case formulation.

Two layers, deliberately independent:

1. Session note (`generate_session_note`): written from ONE session's
   transcript only. Stored in public.session_notes, one row per session.
   Never reads earlier notes, so it never carries content from any other
   session.

2. Aggregate formulation (`generate_aggregate_formulation`): written from
   the list of surviving session notes, statelessly. Stored in
   public.case_formulations and injected into the Therapist at the next
   call. Rebuilt from scratch whenever a note is added or a session is
   deleted, so deleting session k removes exactly its own content.

The old design chained formulations (F_n = LLM(F_n-1, transcript_n)),
which baked every past session into every later version and made
deletion impossible without replaying the whole chain. This layout keeps
deletion to one note delete plus one aggregate rebuild, independent of
how many sessions the caller has.

Scale: notes are short (3-5 sentences). Up to _AGG_CHUNK notes go into a
single aggregate call; beyond that they are summarized in chunks first
(map, concurrently), then the chunk summaries are combined (reduce).

The aggregate prompts and algorithm are mirrored in the Supabase Edge
Function supabase/functions/rebuild-formulation, which rebuilds right
after a session delete. tests/test_formulation.py fails if the prompt
copies drift apart.

Design choices
--------------
- We do NOT reuse the live AgentSession's LLM — that runtime is busy with
  the conversation. We make a fresh OpenAI-compatible chat call here.
- A separate set of FORMULATION_* env vars keeps the formulation provider
  independent of the conversation LLM.
- Everything is best-effort. If the API errors or the key is missing, we
  log and return None — persistence proceeds without writing.

Env vars
--------
- FORMULATION_API_KEY    (required to enable; falls back to OPENAI_API_KEY)
- FORMULATION_MODEL      (optional, default "google/gemma-4-31b-it")
- FORMULATION_BASE_URL   (optional, default OpenAI's default)
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agents.tasks.gad7 import GAD7Result
    from agents.tasks.phq9 import PHQ9Result

logger = logging.getLogger("voice-support.formulation")

# A floor, not a cost optimization: the formulation is persistent clinical
# context re-injected into every future session, so it should not come from
# the cheapest available model. Override via FORMULATION_MODEL (the example
# env points at claude-haiku-4.5 on OpenRouter).
DEFAULT_MODEL = "google/gemma-4-31b-it"

# Hard cap on how much conversation we feed the model. Tens of long turns
# is fine; thousands would blow the context. Truncate from the START so
# the most recent exchanges are preserved.
_MAX_MESSAGES = 80
_MAX_CHARS_PER_MESSAGE = 1200


# Up to this many notes go into one aggregate call. Past it, map-reduce.
_AGG_CHUNK = 60


SESSION_NOTE_SYSTEM = """\
You are a clinical note-writer for a mental wellbeing voice line. You read \
the transcript of ONE session and write a short note about THAT SESSION ONLY, \
so a returning counselor can recall what happened in it.

Write three to five sentences of plain prose covering, only where the \
conversation supports it:
1. What the caller brought to this session and how they were doing.
2. What was explored or worked on, and anything that helped.
3. Any risk or clinical concern raised in this session.
4. Where things were left — what the caller said they wanted next.

Write in third person ("they"). Be specific and human. Preserve the full \
names of any people the caller mentions (e.g. "their father Karim"). If \
something is unclear, leave it out — never invent details.

Do NOT include:
- Greetings, headers, or preamble.
- Markdown, bullet points, or section labels.
- Direct quotes from the caller. Paraphrase instead.
- A clinical diagnosis. Describe the pattern, do not label a disorder.
- Per-item screener answers. Speak in totals and severity bands only.

Output only the note text."""


AGGREGATE_SYSTEM = """\
You are a clinical case-note writer for a mental wellbeing voice line. You \
read a series of short per-session notes about one caller, oldest first, and \
produce a brief case formulation that a returning therapist could read in \
thirty seconds and walk into the next session already knowing this person.

Write the formulation as a single block of prose, four to eight sentences. \
Cover, in this order, only what the notes support:
1. Who they are (name if known, life context, relationships if mentioned).
2. The presenting pattern across sessions, not a list of session-by-session events.
3. Strengths and supports — what helps them, what they've learned.
4. Active risks or clinical concerns (anxiety, depression severity, suicidality if relevant).
5. Treatment direction — what they say they want, what's working, where things are heading.

Write in third person ("they"). Be specific and human. Preserve the full \
names of any people mentioned. Later notes reflect the caller's more recent \
state; weigh them accordingly. If something is unclear, leave it out — never \
invent details.

Do NOT include:
- Greetings, headers, or preamble like "Here is the formulation".
- Markdown, bullet points, or section labels.
- A clinical diagnosis. Describe the pattern, do not label a disorder.

Output only the formulation text."""


AGGREGATE_CHUNK_SYSTEM = """\
You read a series of short per-session notes about one caller, oldest first, \
and condense them into one paragraph of six to ten sentences that preserves \
every clinically relevant fact: who they are, named people, recurring \
themes, risks, what helped, and how things changed over these sessions. \
Third person, plain prose, no headers or bullets, no invented details. \
Output only the paragraph."""


def _api_key() -> str | None:
    return os.getenv("FORMULATION_API_KEY") or os.getenv("OPENAI_API_KEY")


def _use_inference() -> bool:
    """FORMULATION_PROVIDER=inference routes these calls through LiveKit
    Inference (LiveKit credentials and billing) instead of an
    OpenAI-compatible endpoint."""
    return os.getenv("FORMULATION_PROVIDER", "").strip().lower() == "inference"


def is_enabled() -> bool:
    """True when credentials for the configured provider are available.
    Cheap (no I/O)."""
    if _use_inference():
        return bool(os.getenv("LIVEKIT_API_KEY") and os.getenv("LIVEKIT_API_SECRET"))
    return bool(_api_key())


def _model() -> str:
    return os.getenv("FORMULATION_MODEL") or DEFAULT_MODEL


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _format_messages(messages: list[dict[str, Any]]) -> str:
    """Render persisted message rows as a transcript.

    Each row carries `role` and `content`. Rows are kept in order.
    The most recent _MAX_MESSAGES are kept if there are more than that.
    """
    if not messages:
        return "(no conversation in this session)"

    trimmed = messages[-_MAX_MESSAGES:] if len(messages) > _MAX_MESSAGES else messages
    lines: list[str] = []
    for m in trimmed:
        role = m.get("role", "unknown")
        content = _truncate((m.get("content") or "").strip(), _MAX_CHARS_PER_MESSAGE)
        if not content:
            continue
        speaker = "Caller" if role == "user" else "Counselor" if role == "assistant" else role
        lines.append(f"{speaker}: {content}")
    return "\n".join(lines) if lines else "(empty conversation)"


def _format_screeners(
    phq9: "PHQ9Result | None", gad7: "GAD7Result | None"
) -> str:
    parts: list[str] = []
    if phq9 is not None and getattr(phq9, "completed", False):
        item9 = phq9.responses.get(9, 0) if hasattr(phq9, "responses") else 0
        parts.append(
            f"PHQ-9 total: {phq9.total}, severity: {phq9.severity}, "
            f"item 9 (passive suicidal ideation): "
            f"{'positive' if item9 >= 1 else 'negative'}."
        )
    if gad7 is not None and getattr(gad7, "completed", False):
        parts.append(
            f"GAD-7 total: {gad7.total}, severity: {gad7.severity}."
        )
    return "\n".join(parts) if parts else "(no screeners completed this session)"


def _build_session_note_prompt(
    *,
    messages: list[dict[str, Any]],
    phq9: "PHQ9Result | None",
    gad7: "GAD7Result | None",
    agents_traversed: list[str] | None,
) -> str:
    """Build the user message for the per-session note. Pure — no I/O.
    Reads this session's transcript only; never any prior note."""
    journey = ", ".join(agents_traversed) if agents_traversed else "(none recorded)"
    return (
        "THIS SESSION'S CONVERSATION:\n"
        f"{_format_messages(messages)}\n\n"
        "SCREENER RESULTS THIS SESSION:\n"
        f"{_format_screeners(phq9, gad7)}\n\n"
        f"SPECIALISTS THE CALLER TRAVERSED THIS SESSION: {journey}\n\n"
        "Write the note for this session now. "
        "Output only the note text, no preamble."
    )


def _format_notes(notes: list[str]) -> str:
    lines: list[str] = []
    for i, n in enumerate(notes, 1):
        text = (n or "").strip()
        if text:
            lines.append(f"Session {i}: {text}")
    return "\n\n".join(lines) if lines else "(no notes)"


def _build_aggregate_prompt(notes: list[str]) -> str:
    """Build the user message for the aggregate formulation. Pure — no I/O.
    `notes` are per-session notes, oldest first."""
    return (
        f"PER-SESSION NOTES ({len(notes)} sessions, oldest first):\n\n"
        f"{_format_notes(notes)}\n\n"
        "Write the case formulation now. "
        "Output only the formulation text, no preamble."
    )


def merge_people(groups: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Union per-session people lists by case-insensitive name. Earlier
    entries win on relation; notes are concatenated when new. Pure."""
    merged: list[dict[str, Any]] = []
    by_name: dict[str, dict[str, Any]] = {}
    for group in groups:
        for person in group or []:
            name = (person.get("name") or "").strip()
            if not name:
                continue
            key = name.lower()
            if key not in by_name:
                entry = {
                    "name": name,
                    "relation": (person.get("relation") or "").strip(),
                    "notes": (person.get("notes") or "").strip(),
                }
                by_name[key] = entry
                merged.append(entry)
                continue
            existing = by_name[key]
            if not existing.get("relation") and person.get("relation"):
                existing["relation"] = person["relation"].strip()
            new_notes = (person.get("notes") or "").strip()
            if new_notes and new_notes not in existing.get("notes", ""):
                existing["notes"] = (existing.get("notes", "") + "; " + new_notes).strip("; ")
    return merged


async def _chat(
    system: str, user: str, *, temperature: float, max_tokens: int
) -> str | None:
    """One chat call. Returns stripped text or None. Never raises."""
    if _use_inference():
        return await _chat_inference(system, user, temperature=temperature, max_tokens=max_tokens)
    key = _api_key()
    if not key:
        return None
    try:
        from openai import AsyncOpenAI  # noqa: PLC0415
    except ImportError:
        logger.warning("openai package not installed; formulation disabled")
        return None
    kwargs: dict[str, Any] = {"api_key": key}
    if base_url := os.getenv("FORMULATION_BASE_URL"):
        kwargs["base_url"] = base_url
    try:
        client = AsyncOpenAI(**kwargs)
        resp = await client.chat.completions.create(
            model=_model(),
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        text = resp.choices[0].message.content
    except Exception as exc:  # noqa: BLE001
        logger.warning("formulation chat call failed: %s", exc)
        return None
    if not text or not text.strip():
        return None
    return text.strip()


async def _chat_inference(
    system: str, user: str, *, temperature: float, max_tokens: int
) -> str | None:
    """The same call through LiveKit Inference."""
    try:
        from livekit.agents import inference  # noqa: PLC0415
        from livekit.agents.llm import ChatContext  # noqa: PLC0415

        model = inference.LLM(
            model=_model(),
            extra_kwargs={"temperature": temperature, "max_completion_tokens": max_tokens},
        )
        ctx = ChatContext()
        ctx.add_message(role="system", content=system)
        ctx.add_message(role="user", content=user)
        text = ""
        async with model.chat(chat_ctx=ctx) as stream:
            async for chunk in stream:
                if chunk.delta and chunk.delta.content:
                    text += chunk.delta.content
    except Exception as exc:  # noqa: BLE001
        logger.warning("formulation inference call failed: %s", exc)
        return None
    return text.strip() or None


async def generate_session_note(
    *,
    messages: list[dict[str, Any]],
    phq9: "PHQ9Result | None" = None,
    gad7: "GAD7Result | None" = None,
    agents_traversed: list[str] | None = None,
) -> str | None:
    """Write the note for one session from its transcript only.

    Returns None when disabled, when there are no messages, or when the
    API call fails. Never raises."""
    if not messages or not is_enabled():
        return None
    return await _chat(
        SESSION_NOTE_SYSTEM,
        _build_session_note_prompt(
            messages=messages, phq9=phq9, gad7=gad7, agents_traversed=agents_traversed
        ),
        temperature=0.3,
        max_tokens=400,
    )


async def generate_aggregate_formulation(notes: list[str]) -> str | None:
    """Rebuild the case formulation from per-session notes, oldest first.

    Stateless: the result depends only on `notes`. Up to _AGG_CHUNK notes
    go in one call; more are condensed chunk by chunk first, then the
    chunk paragraphs are combined. Returns None when disabled, when there
    are no non-empty notes, or when any call fails. Never raises."""
    notes = [n for n in notes if n and n.strip()]
    if not notes or not is_enabled():
        return None

    level = notes
    # Map: condense until the list fits in one reduce call. Chunks are
    # independent, so they run concurrently; gather keeps their order.
    while len(level) > _AGG_CHUNK:
        chunks = [level[i : i + _AGG_CHUNK] for i in range(0, len(level), _AGG_CHUNK)]
        condensed = await asyncio.gather(
            *(
                _chat(
                    AGGREGATE_CHUNK_SYSTEM,
                    _build_aggregate_prompt(chunk),
                    temperature=0.2,
                    max_tokens=700,
                )
                for chunk in chunks
            )
        )
        if any(para is None for para in condensed):
            return None
        level = list(condensed)

    return await _chat(
        AGGREGATE_SYSTEM,
        _build_aggregate_prompt(level),
        temperature=0.3,
        max_tokens=600,
    )


_TOP_CONCERN_SYSTEM = (
    "You read a brief therapy session transcript and return exactly one line — "
    "a 4 to 8 word title describing what the session was mainly about. "
    "Examples: 'Work stress and self-worth', 'Anxiety about upcoming surgery', "
    "'Grief and isolation after loss', 'Sleep difficulties and low energy'. "
    "Rules: no punctuation except hyphens; no quotes; no preamble; title case; "
    "return only the title text, nothing else."
)


def _heuristic_top_concern(
    agents_traversed: list[str] | None,
    phq9: "PHQ9Result | None",
    gad7: "GAD7Result | None",
) -> str | None:
    """Short label from what happened, no LLM required."""
    if not agents_traversed:
        return None
    agent_set = set(agents_traversed)
    if "crisis" in agent_set:
        return "Crisis support"
    if "psychologist" in agent_set:
        parts: list[str] = []
        if phq9 is not None and getattr(phq9, "completed", False):
            parts.append(f"PHQ-9: {phq9.severity}")
        if gad7 is not None and getattr(gad7, "completed", False):
            parts.append(f"GAD-7: {gad7.severity}")
        return ("Screening — " + ", ".join(parts)) if parts else "Mental health screening"
    if "mindfulness" in agent_set:
        return "Mindfulness and grounding"
    return None


async def generate_top_concern(
    *,
    messages: list[dict[str, Any]],
    agents_traversed: list[str] | None = None,
    phq9: "PHQ9Result | None" = None,
    gad7: "GAD7Result | None" = None,
) -> str | None:
    """Return a 4-8 word session title for the profile page, or None.

    Uses the formulation LLM when configured; falls back to a heuristic
    derived from agents_traversed and screener results. Never raises."""
    if not is_enabled() or not messages:
        return _heuristic_top_concern(agents_traversed, phq9, gad7)

    try:
        from openai import AsyncOpenAI  # noqa: PLC0415
    except ImportError:
        return _heuristic_top_concern(agents_traversed, phq9, gad7)

    trimmed = messages[:20]
    lines: list[str] = []
    for m in trimmed:
        role = m.get("role", "unknown")
        content = _truncate((m.get("content") or "").strip(), 200)
        if not content:
            continue
        speaker = "Caller" if role == "user" else "Counselor"
        lines.append(f"{speaker}: {content}")
    transcript = "\n".join(lines)

    if not transcript:
        return _heuristic_top_concern(agents_traversed, phq9, gad7)

    kwargs: dict[str, Any] = {"api_key": _api_key()}
    if base_url := os.getenv("FORMULATION_BASE_URL"):
        kwargs["base_url"] = base_url

    try:
        client = AsyncOpenAI(**kwargs)
        resp = await client.chat.completions.create(
            model=_model(),
            messages=[
                {"role": "system", "content": _TOP_CONCERN_SYSTEM},
                {"role": "user", "content": f"Transcript:\n{transcript}"},
            ],
            temperature=0.2,
            max_tokens=20,
        )
        text = (resp.choices[0].message.content or "").strip()
        if text:
            return text[:60]
    except Exception as exc:  # noqa: BLE001
        logger.warning("generate_top_concern API call failed: %s", exc)

    return _heuristic_top_concern(agents_traversed, phq9, gad7)


_PERSONAL_FACTS_SYSTEM = """\
From the transcript below, extract every person the caller refers to by name.
Return a JSON array. Each object: {"name": string, "relation": string, "notes": string}.
Only include people the caller explicitly names. Return [] if none.
Output ONLY the raw JSON array — no markdown, no code fences, no commentary."""


def _parse_json_array(raw: str) -> "list[dict[str, Any]]":
    """Parse a JSON array from an LLM reply that may be wrapped in a markdown
    code fence or surrounded by prose. Raises if no valid array is found."""
    import json  # noqa: PLC0415
    s = raw.strip()
    # Strip a leading/trailing markdown code fence (```json ... ```).
    if s.startswith("```"):
        s = s.strip("`").strip()
        if s[:4].lower() == "json":
            s = s[4:].strip()
    # If prose surrounds it, slice the outermost [ ... ].
    if not s.startswith("["):
        start, end = s.find("["), s.rfind("]")
        if start != -1 and end > start:
            s = s[start:end + 1]
    parsed = json.loads(s)
    if not isinstance(parsed, list):
        raise ValueError("expected a JSON array")
    return parsed


async def extract_personal_facts(
    messages: "list[dict[str, Any]]",
    prior_known_people: "list[dict[str, Any]] | None" = None,
) -> "list[dict[str, Any]]":
    """Extract named people from this session and merge with previously known ones.

    Returns a deduplicated list ready to store in the DB. Never raises."""
    if not messages:
        return prior_known_people or []

    key = _api_key()
    if not key:
        return prior_known_people or []

    try:
        from openai import AsyncOpenAI  # noqa: PLC0415
    except ImportError:
        return prior_known_people or []

    trimmed = messages[-_MAX_MESSAGES:]
    lines: list[str] = []
    for m in trimmed:
        role = m.get("role", "unknown")
        content = _truncate((m.get("content") or "").strip(), _MAX_CHARS_PER_MESSAGE)
        if not content:
            continue
        speaker = "Caller" if role == "user" else "Counselor"
        lines.append(f"{speaker}: {content}")
    transcript = "\n".join(lines)
    if not transcript:
        return prior_known_people or []

    kwargs: dict[str, Any] = {"api_key": key}
    if base_url := os.getenv("FORMULATION_BASE_URL"):
        kwargs["base_url"] = base_url

    try:
        client = AsyncOpenAI(**kwargs)
        resp = await client.chat.completions.create(
            model=_model(),
            messages=[
                {"role": "system", "content": _PERSONAL_FACTS_SYSTEM},
                {"role": "user", "content": f"Transcript:\n{transcript}"},
            ],
            temperature=0.1,
            max_tokens=400,
        )
        raw = (resp.choices[0].message.content or "").strip()
        new_people: list[dict[str, Any]] = _parse_json_array(raw)
    except Exception as exc:  # noqa: BLE001
        logger.warning("extract_personal_facts failed: %s", exc)
        return prior_known_people or []

    # Merge: prior entries take precedence; new names not already known are appended.
    merged = list(prior_known_people or [])
    known_names = {p.get("name", "").lower() for p in merged}
    for person in new_people:
        name = (person.get("name") or "").strip()
        if name and name.lower() not in known_names:
            merged.append(person)
            known_names.add(name.lower())
        elif name and name.lower() in known_names:
            # Update notes on an existing entry if new info adds something
            for existing in merged:
                if existing.get("name", "").lower() == name.lower():
                    new_notes = (person.get("notes") or "").strip()
                    old_notes = (existing.get("notes") or "").strip()
                    if new_notes and new_notes not in old_notes:
                        existing["notes"] = (old_notes + "; " + new_notes).strip("; ")
                    break

    return merged
