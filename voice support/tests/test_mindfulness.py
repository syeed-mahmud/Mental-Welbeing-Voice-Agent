import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from livekit.agents import AgentSession, inference  # noqa: E402

from agents import MindfulnessCoach, TherapistAgent  # noqa: E402
from config import JUDGE_MODEL, SessionUserData  # noqa: E402


@pytest.mark.asyncio
async def test_coach_offers_a_grounding_or_breathing_exercise_on_enter() -> None:
    async with (
        inference.LLM(model=JUDGE_MODEL) as llm,
        AgentSession[SessionUserData](llm=llm, userdata=SessionUserData()) as session,
    ):
        await session.start(MindfulnessCoach())

        result = await session.run(user_input="Yes I'm here, please help me.")

        # on_enter speaks first, then the user's reply generates another turn.
        # Either of the first two assistant messages should propose an exercise.
        await result.expect.next_event(type="message").judge(
            llm,
            intent=(
                "Offers a specific grounding or breathing exercise by name — for "
                "example five four three two one grounding, box breathing, body "
                "scan, or progressive muscle relaxation — and asks whether the "
                "caller wants to try it. Soft and unhurried."
            ),
        )


@pytest.mark.asyncio
async def test_coach_returns_to_therapist_when_caller_feels_steadier() -> None:
    async with (
        inference.LLM(model=JUDGE_MODEL) as llm,
        AgentSession[SessionUserData](llm=llm, userdata=SessionUserData()) as session,
    ):
        await session.start(MindfulnessCoach())

        # Walk through a short flow: agree → let the exercise run a step → feel better.
        await session.run(user_input="Yes, let's try it.")
        await session.run(user_input="Okay, I see the window, a cup, my hands, the wall, and my phone.")
        result = await session.run(
            user_input="That actually helped a lot. I feel more steady. Can we go back to talking?"
        )

        result.expect.contains_agent_handoff(new_agent_type=TherapistAgent)
