"""The shared conversational-style block reaches every agent.

Static only: checks each agent module wires CONVERSATION_GUIDANCE into the
instructions it passes to Agent.__init__, and that the block keeps the rules
written from the Bangla call review (see src/agents/conversation.py).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))

from agents.conversation import CONVERSATION_GUIDANCE  # noqa: E402

AGENT_FILES = ["therapist", "psychologist", "mindfulness", "crisis"]


@pytest.mark.parametrize("role", AGENT_FILES)
def test_agent_appends_conversation_guidance(role):
    source = (SRC / "agents" / f"{role}.py").read_text(encoding="utf-8")
    assert "from .conversation import CONVERSATION_GUIDANCE" in source
    assert "+ CONVERSATION_GUIDANCE" in source


@pytest.mark.parametrize(
    "phrase",
    [
        "Not every turn needs a question",
        "Answer direct questions",
        "তুমি",
        "Do not claim abilities you lack",
        "assume it was misheard",
        # Risk disclosures must never be waved away as transcription errors.
        "never dismissed as mishearing",
    ],
)
def test_guidance_keeps_core_rules(phrase):
    assert phrase in CONVERSATION_GUIDANCE


def test_guidance_has_no_phone_number():
    import re

    assert not re.search(r"\+?\d[\d\s\-]{8,}\d", CONVERSATION_GUIDANCE)
