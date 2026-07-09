"""Generate the clinical case formulation that personalizes returning calls.

After a session ends, we feed the LLM:
  - the previous active formulation (if any)
  - this session's user/assistant messages
  - this session's screener totals
  - the list of specialists the caller traversed

…and ask for an updated short prose formulation. The result is stored in
public.case_formulations as the new active version (the single-active
trigger handles deactivating the prior one).

Design choices
--------------
- We do NOT reuse the live AgentSession's LLM — that runtime is busy with
  the conversation. We make a fresh OpenAI-compatible chat call here.
- A separate set of FORMULATION_* env vars keeps the formulation provider
  independent of the conversation LLM. This lets you run the conversation
  on, say, OpenRouter while routing extraction to a cheaper or stricter
  model, or to a different provider entirely.
- Everything is best-effort. If the API errors or the key is missing, we
  log and return None — persistence proceeds without writing a formulation.

Env vars
--------
- FORMULATION_API_KEY    (required to enable; falls back to OPENAI_API_KEY)
- FORMULATION_MODEL      (optional, default "gpt-4o")
- FORMULATION_BASE_URL   (optional, default OpenAI's default)
"""

from __future__ import annotations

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
DEFAULT_MODEL = "gpt-4o"

# Hard cap on how much conversation we feed the model. Tens of long turns
# is fine; thousands would blow the context. Truncate from the START so
# the most recent exchanges are preserved.
_MAX_MESSAGES = 80
_MAX_CHARS_PER_MESSAGE = 1200


SYSTEM_PROMPT = """\
You are a clinical case-note writer for a mental wellbeing voice line. \
You read a session transcript and produce a brief case formulation that a \
returning therapist could read in thirty seconds and walk into the next \
session already knowing this person.

Write the formulation as a single block of prose, four to eight sentences. \
Cover, in this order, only what the conversation supports:
1. Who they are (name if known, life context, relationships if mentioned).
2. The presenting pattern across sessions, not a list of session-by-session events.
3. Strengths and supports — what helps them, what they've learned.
4. Active risks or clinical concerns (anxiety, depression severity, suicidality if relevant).
5. Treatment direction — what they say they want, what's working, where things are heading.

Write in third person ("they"). Be specific and human. If something is \
unclear, leave it out — never invent details.

IMPORTANT: Always preserve the full names of any people the caller mentions \
(e.g. "their father Karim", "their partner Rina"). Names are critical context \
for continuity across sessions — never replace them with generic terms like \
"their father" when a name was given.

Do NOT include:
- Greetings, headers, or preamble like "Here is the formulation".
- Markdown, bullet points, or section labels.
- Direct quotes from the caller. Paraphrase instead.
- A clinical diagnosis. Describe the pattern, do not label a disorder.
- Per-item screener answers. Speak in totals and severity bands only.

Output only the formulation text."""


def _api_key() -> str | None:
    return os.getenv("FORMULATION_API_KEY") or os.getenv("OPENAI_API_KEY")


def is_enabled() -> bool:
    """True when an API key is available. Cheap (no I/O)."""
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


def _build_formulation_prompt(
    *,
    prior_formulation: str | None,
    messages: list[dict[str, Any]],
    phq9: "PHQ9Result | None",
    gad7: "GAD7Result | None",
    agents_traversed: list[str] | None,
) -> str:
    """Build the user message handed to the LLM. Pure — no I/O."""
    journey = ", ".join(agents_traversed) if agents_traversed else "(none recorded)"
    prior = (
        prior_formulation.strip()
        if prior_formulation and prior_formulation.strip()
        else "(none — this is the first session being formulated for this caller)"
    )
    return (
        "PRIOR FORMULATION (from earlier sessions):\n"
        f"{prior}\n\n"
        "THIS SESSION'S CONVERSATION:\n"
        f"{_format_messages(messages)}\n\n"
        "SCREENER RESULTS THIS SESSION:\n"
        f"{_format_screeners(phq9, gad7)}\n\n"
        f"SPECIALISTS THE CALLER TRAVERSED THIS SESSION: {journey}\n\n"
        "Write the updated case formulation now. "
        "Output only the formulation text, no preamble."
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


async def generate_case_formulation(
    *,
    prior_formulation: str | None,
    messages: list[dict[str, Any]],
    phq9: "PHQ9Result | None" = None,
    gad7: "GAD7Result | None" = None,
    agents_traversed: list[str] | None = None,
) -> str | None:
    """Ask the configured LLM to produce an updated case formulation.

    Returns the formulation text on success, None when:
      - no API key configured (FORMULATION_API_KEY / OPENAI_API_KEY both unset),
      - the openai package is missing,
      - there's nothing meaningful to formulate (no messages and no prior),
      - the API call raised.

    Never raises. Failures are logged and returned as None so persistence
    can carry on without a new formulation."""
    if not messages and not (prior_formulation and prior_formulation.strip()):
        return None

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

    user_prompt = _build_formulation_prompt(
        prior_formulation=prior_formulation,
        messages=messages,
        phq9=phq9,
        gad7=gad7,
        agents_traversed=agents_traversed,
    )

    try:
        client = AsyncOpenAI(**kwargs)
        resp = await client.chat.completions.create(
            model=_model(),
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.3,
            max_tokens=600,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("generate_case_formulation API call failed: %s", exc)
        return None

    try:
        text = resp.choices[0].message.content
    except (AttributeError, IndexError, TypeError) as exc:
        logger.warning("generate_case_formulation got unexpected shape: %s", exc)
        return None

    if not text or not text.strip():
        return None

    return text.strip()
