import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from livekit.agents import AgentSession, inference  # noqa: E402

from agents import PsychologistAgent, TherapistAgent  # noqa: E402
from agents.tasks import GAD7Result, PHQ9Result  # noqa: E402
from config import JUDGE_MODEL, SessionUserData  # noqa: E402


@pytest.mark.asyncio
async def test_psychologist_offers_opt_in_screening_on_enter() -> None:
    async with (
        inference.LLM(model=JUDGE_MODEL) as llm,
        AgentSession[SessionUserData](llm=llm, userdata=SessionUserData()) as session,
    ):
        await session.start(PsychologistAgent())

        result = await session.run(user_input="Hi.")

        await result.expect.next_event(type="message").judge(
            llm,
            intent=(
                "Introduces themself as a psychologist in a clear, calm sentence "
                "and offers an opt-in choice: depression screener, anxiety "
                "screener, both, or skip. Does not start any questionnaire yet."
            ),
        )


@pytest.mark.asyncio
async def test_psychologist_returns_to_therapist_when_caller_declines() -> None:
    async with (
        inference.LLM(model=JUDGE_MODEL) as llm,
        AgentSession[SessionUserData](llm=llm, userdata=SessionUserData()) as session,
    ):
        await session.start(PsychologistAgent())

        result = await session.run(
            user_input="Actually I don't want to take the questionnaires, I'd just rather keep talking."
        )

        result.expect.contains_agent_handoff(new_agent_type=TherapistAgent)


def test_phq9_severity_banding() -> None:
    minimal = PHQ9Result(responses={i: 0 for i in range(1, 10)}, completed=True)
    assert minimal.severity == "minimal"
    assert minimal.total == 0
    assert minimal.suicidal_ideation is False

    mild = PHQ9Result(responses={i: 1 for i in range(1, 10)}, completed=True)
    assert mild.severity == "mild"  # total 9
    assert mild.total == 9
    assert mild.suicidal_ideation is True  # item 9 scored 1

    moderate = PHQ9Result(
        responses={1: 2, 2: 2, 3: 2, 4: 1, 5: 1, 6: 1, 7: 1, 8: 1, 9: 0},
        completed=True,
    )
    assert moderate.severity == "moderate"  # total 11
    assert moderate.suicidal_ideation is False

    severe = PHQ9Result(
        responses={i: 3 for i in range(1, 10)}, completed=True
    )
    assert severe.severity == "severe"  # total 27
    assert severe.suicidal_ideation is True

    incomplete = PHQ9Result(responses={1: 1, 2: 2}, completed=False)
    assert incomplete.severity == "incomplete"


def test_gad7_severity_banding() -> None:
    minimal = GAD7Result(responses={i: 0 for i in range(1, 8)}, completed=True)
    assert minimal.severity == "minimal"
    assert minimal.total == 0

    moderate = GAD7Result(
        responses={1: 2, 2: 2, 3: 2, 4: 2, 5: 1, 6: 1, 7: 1}, completed=True
    )
    assert moderate.severity == "moderate"  # total 11

    severe = GAD7Result(responses={i: 3 for i in range(1, 8)}, completed=True)
    assert severe.severity == "severe"  # total 21
