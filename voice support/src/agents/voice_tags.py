"""LLM-chosen voice emotion, delivered as a leading tag on each spoken reply.

Cartesia's sonic-3 `generation_config.emotion` accepts 59 emotion strings.
Verified against the live API: the field is a single **string** (a JSON array
is rejected with 400), casing is ignored, and — critically — **the value is
NOT validated**. `"banana"` returns 200 and silently does nothing. So the
only thing standing between the conversation model and an agent that sounds
sarcastic at a suicidal caller is this module.

Design
------
The LLM prefixes each reply with one tag:

    [sympathetic] That sounds exhausting.

`VoiceTagMixin.tts_node` parses that prefix, applies the emotion to the
agent's effective TTS, and forwards the remaining text. Two invariants:

1. **Stripping is unconditional; applying is not.** Any leading bracketed
   token is removed from both the audio path (`tts_node`) and the transcript
   path (`transcription_node`) whether or not it is a real emotion — a
   hallucinated `[gently]` must never be read aloud. The emotion is only
   applied when the tag is on the calling agent's allowlist.
2. **The allowlist is per role and lives here, not in a prompt.** Same
   reasoning as `psychologist.should_escalate_to_crisis`: voice register in
   a crisis call must not depend on the conversation model's judgment.
   `emotion_tag_prompt()` *generates* the prompt text from the allowlist, so
   the prompt and the enforcement cannot drift apart.

Ordering matters. `SynthesizeStream.__init__` does `replace(tts._opts)` — it
snapshots the options — and the default `tts_node` opens that stream before
it reads the first text chunk. So the tag has to be parsed and applied
*before* delegating upstream, or the emotion would land one reply late.

Set VOICE_EMOTION_TAGS=0 to stop applying emotions (stripping continues, so
tags can never leak into speech even with the feature off).
"""

from __future__ import annotations

import inspect
import logging
import os
import re
from typing import TYPE_CHECKING, Any, AsyncIterable

if TYPE_CHECKING:
    from livekit.agents import ModelSettings

logger = logging.getLogger("voice-support.voice_tags")

# Every value sonic-3 accepts, lowercased. Source: the Cartesia API reference
# (mirrored by livekit.plugins.cartesia.models.TTSVoiceEmotion, 59 entries).
CARTESIA_EMOTIONS: frozenset[str] = frozenset({
    "happy", "excited", "enthusiastic", "elated", "euphoric", "triumphant",
    "amazed", "surprised", "flirtatious", "joking/comedic", "curious",
    "content", "peaceful", "serene", "calm", "grateful", "affectionate",
    "trust", "sympathetic", "anticipation", "mysterious", "angry", "mad",
    "outraged", "frustrated", "agitated", "threatened", "disgusted",
    "contempt", "envious", "sarcastic", "ironic", "sad", "dejected",
    "melancholic", "disappointed", "hurt", "guilty", "bored", "tired",
    "rejected", "nostalgic", "wistful", "apologetic", "hesitant", "insecure",
    "confused", "resigned", "anxious", "panicked", "alarmed", "scared",
    "neutral", "proud", "confident", "distant", "skeptical", "contemplative",
    "determined",
})

# --- Register groups -------------------------------------------------------
# Grouped by how the AGENT should sound, never by how the caller feels. The
# groups double as the prompt's own section headings.

_STEADY = ("neutral", "calm", "peaceful", "serene", "content")
_EMPATHIC = ("sympathetic", "affectionate", "grateful", "apologetic")
_MOVED = ("sad", "melancholic", "wistful", "nostalgic")
_REFLECTIVE = ("curious", "contemplative", "hesitant")
_UPLIFT = ("happy", "enthusiastic", "excited", "proud", "confident",
           "determined", "trust")

_GROUP_GUIDANCE: dict[tuple[str, ...], str] = {
    _STEADY: "steady presence — your default register",
    _EMPATHIC: "when you are meeting their pain directly",
    _MOVED: "when you are genuinely moved, or sitting with loss",
    _REFLECTIVE: "when you are wondering aloud or thinking with them",
    _UPLIFT: "only over something genuinely good that they named first",
}

# Anything omitted from a role's set is unreachable for that role. The 34
# tags in no set at all — angry, sarcastic, flirtatious, panicked, scared,
# joking/comedic, euphoric, contempt, … — are unreachable everywhere by
# construction. That is the point: they are all things sonic-3 will happily
# render and a support line must never sound like.
ROLE_EMOTIONS: dict[str, frozenset[str]] = {
    # Widest range: the therapist carries the whole arc of a session.
    "therapist": frozenset(_STEADY + _EMPATHIC + _MOVED + _REFLECTIVE + _UPLIFT),
    # A settling practice. No uplift (breaks the pacing), no grief register.
    "mindfulness": frozenset(_STEADY + ("sympathetic", "affectionate", "grateful",
                                        "contemplative", "curious")),
    # Running an instrument: clinically neutral, warm, no big swings.
    "psychologist": frozenset(_STEADY + ("sympathetic", "apologetic", "grateful")
                              + _REFLECTIVE + ("confident", "determined")),
    # Deliberately the narrowest. The crisis voice is the caller's anchor;
    # it may soften toward them but must never destabilize or brighten.
    "crisis": frozenset(("neutral", "calm", "peaceful", "serene", "content",
                         "sympathetic")),
}

# Per-role fallback, matching the emotion each agent is constructed with.
ROLE_BASELINE: dict[str, str] = {
    "therapist": "content",
    "crisis": "calm",
    "mindfulness": "calm",
    "psychologist": "content",
}

# Asymmetric safety, same rule as agents/emotion/policy.py::_allow_positive.
# If the voice-emotion model currently hears distress, an uplifting tag from
# the LLM is dropped. A wrong "gentle" is harmless; sounding cheerful at
# someone who is crying is not.
_UPLIFT_SET = frozenset(_UPLIFT)
_DISTRESS_FAMILIES = frozenset({"comfort", "grounding", "reassure"})

# A leading `[token]`. Deliberately permissive about what is inside the
# brackets so that a hallucinated tag is still stripped from speech; the
# allowlist check below decides whether it is also *applied*.
_LEADING_TAG_RE = re.compile(r"^\s*\[\s*([^\[\]\n]{1,32}?)\s*\]\s*")

# Longest prefix we will buffer while waiting to see a closing bracket.
_MAX_TAG_CHARS = 40


def _enabled() -> bool:
    return os.getenv("VOICE_EMOTION_TAGS", "1").strip().lower() in ("1", "true", "yes")


def normalize_tag(raw: str) -> str:
    return " ".join(raw.strip().lower().split())


def split_leading_tag(text: str) -> tuple[str | None, str]:
    """Split a leading `[tag]` off `text`.

    Returns (normalized_tag_or_None, remaining_text). The tag is returned
    even when it is not a valid emotion — callers strip unconditionally and
    validate separately.
    """
    m = _LEADING_TAG_RE.match(text)
    if not m:
        return None, text
    return normalize_tag(m.group(1)), text[m.end():]


def strip_emotion_tag(text: str) -> str:
    """Remove a leading emotion tag from stored/summarized text.

    Conservative on purpose: only strips when the bracketed token really is
    one of the 59 Cartesia emotions, so genuine bracketed prose is untouched.
    Used on the persistence path so tags never reach the messages table, the
    case-formulation writer, or episodic recall.
    """
    if not text:
        return text
    tag, rest = split_leading_tag(text)
    if tag is not None and tag in CARTESIA_EMOTIONS:
        return rest
    return text


def resolve_emotion(role: str, tag: str | None) -> str | None:
    """The emotion to apply for `tag` on `role`, or None to change nothing.

    None means "leave the current TTS emotion alone" — used when the tag is
    absent, unknown, or not permitted for this role.
    """
    if tag is None:
        return None
    if tag not in ROLE_EMOTIONS.get(role, frozenset()):
        logger.info(
            "voice tag %r not permitted for role %s — ignored", tag, role
        )
        return None
    return tag


class VoiceTagMixin:
    """Mix into an Agent *before* the base class (and before EmotionAwareMixin).

    Requires a `voice_role` attribute naming the role key in ROLE_EMOTIONS.
    Fail-open throughout: any error leaves the reply speaking normally in the
    agent's baseline voice.
    """

    voice_role: str = "therapist"

    # ----- emotion application ---------------------------------------------
    def _apply_voice_tag(self, tag: str | None) -> None:
        if not _enabled():
            return
        role = getattr(self, "voice_role", "therapist")
        emotion = resolve_emotion(role, tag)

        analyzer = getattr(self.session, "_emotion_analyzer", None)
        detected_family = "neutral"
        if analyzer is not None and not getattr(analyzer, "tripped", False):
            try:
                detected_family = analyzer.current_style().family
            except Exception:  # noqa: BLE001
                detected_family = "neutral"

        if emotion is not None and emotion in _UPLIFT_SET and detected_family in _DISTRESS_FAMILIES:
            logger.info(
                "dropping uplifting voice tag %r — voice model hears %s",
                emotion, detected_family,
            )
            return  # leave the detection layer's choice in place

        if emotion is None:
            # No usable tag. Restore the role baseline so a previous reply's
            # tag cannot linger — but only when the detection layer is not
            # itself driving the voice, which owns the untagged case.
            if detected_family != "neutral":
                return
            emotion = ROLE_BASELINE.get(role, "content")

        try:
            from .tools import _effective_tts  # noqa: PLC0415 - avoids import cycle

            tts = _effective_tts(self.session)
            upd = getattr(tts, "update_options", None)
            if callable(upd):
                upd(emotion=emotion)
        except Exception as exc:  # noqa: BLE001
            logger.debug("voice tag apply failed (%r): %s", tag, exc)

    # ----- audio path -------------------------------------------------------
    async def tts_node(  # type: ignore[override]
        self, text: AsyncIterable[str], model_settings: "ModelSettings"
    ):
        it = text.__aiter__()
        buf = ""
        tag: str | None = None

        # Buffer only as far as needed to decide whether a tag is present.
        # This must finish BEFORE super().tts_node opens the Cartesia stream,
        # because that stream snapshots the TTS options on construction.
        while True:
            try:
                buf += await it.__anext__()
            except StopAsyncIteration:
                break
            head = buf.lstrip()
            if not head:
                continue                       # whitespace only so far
            if not head.startswith("["):
                break                          # definitely untagged
            if "]" in head:
                tag, buf = split_leading_tag(buf)
                break
            if len(head) > _MAX_TAG_CHARS:
                break                          # unclosed '[' — treat as prose

        self._apply_voice_tag(tag)

        async def _remaining():
            if buf:
                yield buf
            async for chunk in it:
                yield chunk

        inner = super().tts_node(_remaining(), model_settings)  # type: ignore[misc]
        if inspect.isawaitable(inner):
            inner = await inner
        if inner is None:
            return
        async for frame in inner:
            yield frame

    # ----- transcript path --------------------------------------------------
    async def transcription_node(  # type: ignore[override]
        self, text: AsyncIterable[Any], model_settings: "ModelSettings"
    ):
        """Strip the leading tag from the transcript stream.

        Buffers — never drops — while the head of the stream is undecided. The
        previous version discarded a delta that opened a tag without closing it
        (e.g. "[s"), then let the next delta ("ympathetic] Thank you…") through
        untouched, so half a tag reached the frontend transcript, the chat
        history, and the messages table — and strip_emotion_tag() could not
        catch it because it was no longer a well-formed tag. Same buffering
        rule as tts_node above. The first emitted segment may lose TimedString
        timing; word timestamps are disabled in this project anyway.
        """
        buf = ""
        decided = False
        async for delta in text:
            if decided:
                yield delta
                continue
            if not delta:
                continue
            buf += str(delta)
            head = buf.lstrip()
            if not head:
                continue                       # whitespace only so far
            if not head.startswith("["):
                decided = True                 # untagged — flush as-is
                yield buf
                buf = ""
                continue
            if "]" in head:
                _, rest = split_leading_tag(buf)
                decided = True
                buf = ""
                if rest:
                    yield rest
                continue
            if len(head) > _MAX_TAG_CHARS:
                decided = True                 # unclosed '[' — treat as prose
                yield buf
                buf = ""
        if not decided and buf:
            yield buf                          # stream ended mid-buffer


# ---------------------------------------------------------------------------
# Prompt generation — single source of truth with the allowlist above
# ---------------------------------------------------------------------------

def emotion_tag_prompt(role: str) -> str:
    """Build the instruction block for `role` from that role's allowlist.

    Generated rather than hand-written so a change to ROLE_EMOTIONS can never
    leave the prompt advertising a tag the code will reject."""
    allowed = ROLE_EMOTIONS.get(role, frozenset())
    baseline = ROLE_BASELINE.get(role, "content")

    lines: list[str] = []
    for group, why in _GROUP_GUIDANCE.items():
        available = [t for t in group if t in allowed]
        if available:
            lines.append(f"- {', '.join(available)} — {why}")

    return f"""

# Voice emotion tag — required, and the one exception to the plain-text rule
Begin EVERY spoken reply with exactly one emotion tag in square brackets, then a space, then your words:

  [{baseline}] I hear how heavy that's been.
  [sympathetic] That sounds exhausting.

The system removes the tag before a single word is spoken and before any transcript reaches the caller. It is never read aloud, never shown, never stored. It only sets the emotional colour of your voice for that one reply. The "plain text only" and "never reveal parameters or internals" rules above still stand in full — the tag is not formatting and not a leaked internal, it is simply how your voice is set.

How to use it
- Exactly one tag, as the very first thing in the reply, lowercase. Never a second tag, never mid-sentence, never at the end.
- The tag is ALWAYS written in English, spelled exactly as listed below, even when you are speaking to the caller in another language. Never translate the tag, never transliterate it, never write it in the caller's script. The words you speak change language; the tag never does.
- Choose it for how YOU should sound, not for how the caller feels. If they are panicking you sound calm, never panicked. If they are enraged you stay even.
- Let the tag match your words. Never pair a bright tag with hard news, and never brighten over pain the caller has not resolved themselves.
- Change it only when the register genuinely shifts. Re-tagging the same way for several replies in a row is correct and normal.
- Use only the tags listed below. Anything else — invented, or borrowed from another role — is discarded and your voice stays as it was, so never guess.
- When unsure, use [{baseline}].
- If you also have the set_voice_tone tool, that is a different thing: it changes your overall pace for a stretch of conversation. This tag colours a single reply. Prefer the tag; reach for set_voice_tone only for a sustained change of pace.

Your available tags
{chr(10).join(lines)}
"""
