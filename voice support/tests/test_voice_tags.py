"""Voice-emotion tag stripping on the transcript and audio paths.

Regression for a bug found via the LLM-judge tests: transcription_node dropped a
delta that opened a tag without closing it ("[s"), then let the next delta
("ympathetic] Thank you…") through untouched — so half a tag reached the
frontend transcript, chat history and the messages table, where
strip_emotion_tag() could no longer recognise it. Both nodes must BUFFER while
the head of the stream is undecided, never drop.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents.voice_tags import (  # noqa: E402
    CARTESIA_EMOTIONS,
    ROLE_EMOTIONS,
    VoiceTagMixin,
    split_leading_tag,
    strip_emotion_tag,
)


class _Base:
    """Stand-in for Agent: passes text straight through on both nodes."""

    async def tts_node(self, text, model_settings):
        async for chunk in text:
            yield chunk

    async def transcription_node(self, text, model_settings):
        async for chunk in text:
            yield chunk


class _Agent(VoiceTagMixin, _Base):
    voice_role = "therapist"

    def __init__(self):
        # _apply_voice_tag reads self.session; give it nothing to touch.
        self.session = None


async def _collect(node, chunks):
    async def gen():
        for c in chunks:
            yield c
    return "".join([x async for x in node(gen(), None)])


# --- transcription path -------------------------------------------------------

SPLITS = [
    (["[s", "ympathetic] Thank you."], "Thank you."),          # the bug
    (["[", "content] Hi there."], "Hi there."),                 # the bug
    (list("[calm] Breathe."), " Breathe."),                      # char by char
    (["[calm] Take", " your time."], "Take your time."),          # whole tag first
    (["  ", "[serene]", " Rest."], " Rest."),                    # leading whitespace
    (["No tag ", "here."], "No tag here."),                       # untagged
    (["[calm]"], ""),                                             # tag only
]


@pytest.mark.parametrize("chunks,expected", SPLITS)
def test_transcription_strips_tag_across_any_split(chunks, expected):
    out = asyncio.run(_collect(_Agent().transcription_node, chunks))
    assert out == expected
    assert "]" not in out


def test_transcription_never_leaks_half_a_tag():
    """The specific failure: residue like 'ympathetic]' must never be emitted."""
    for emo in sorted(ROLE_EMOTIONS["therapist"]):
        tag = f"[{emo}]"
        for cut in range(1, len(tag)):
            out = asyncio.run(_collect(_Agent().transcription_node, [tag[:cut], tag[cut:] + " ok"]))
            # split_leading_tag consumes whitespace after ']' when it lands in the
            # same delta, so the exact leading-space count varies; the invariants
            # are "the words survive" and "no bracket residue".
            assert out.strip() == "ok", f"cut at {cut} of {tag!r} -> {out!r}"
            assert "]" not in out and "[" not in out


def test_transcription_leaves_bracketed_prose_alone():
    prose = "[this is not a tag, it is a long parenthetical that keeps going well past the cap"
    out = asyncio.run(_collect(_Agent().transcription_node, [prose]))
    assert out == prose


def test_transcription_flushes_unclosed_bracket_at_end_of_stream():
    out = asyncio.run(_collect(_Agent().transcription_node, ["[calm"]))
    assert out == "[calm"  # stream ended mid-buffer: emit rather than swallow


# --- audio path ---------------------------------------------------------------


@pytest.mark.parametrize("chunks,expected", SPLITS)
def test_tts_strips_tag_across_any_split(chunks, expected):
    out = asyncio.run(_collect(_Agent().tts_node, chunks))
    assert out == expected
    assert "]" not in out


# --- persistence strip only fires on real emotions ------------------------------


def test_strip_emotion_tag_is_conservative():
    assert strip_emotion_tag("[calm] I hear you.") == "I hear you."
    assert strip_emotion_tag("[gently] not a real tag") == "[gently] not a real tag"
    assert strip_emotion_tag("[note] keep this") == "[note] keep this"
    # residue from the old bug is NOT recognised — which is why the nodes must
    # never produce it in the first place
    assert strip_emotion_tag("ympathetic] Thank you.") == "ympathetic] Thank you."


def test_split_leading_tag_normalises():
    assert split_leading_tag("[ Sympathetic ]  hi") == ("sympathetic", "hi")
    assert split_leading_tag("no tag") == (None, "no tag")
    assert "sympathetic" in CARTESIA_EMOTIONS
