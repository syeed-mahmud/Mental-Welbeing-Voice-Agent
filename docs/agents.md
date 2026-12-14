# Agents

This document describes the four conversational agents and three structured tasks that make up a Kensho call: what each one is responsible for, which tools it holds, how they hand off to one another, and which prompt blocks they share. It ends with a checklist for adding a new specialist agent, checked against the current code. Session construction and the handoff plumbing are in [Agent runtime](agent-runtime.md). Crisis handling is summarised here and covered in depth in [Safety](safety.md). The tools themselves are documented in [Tools](tools.md).

## Overview

Each call runs a single `AgentSession` with one active agent at a time. The entry agent is `TherapistAgent`. `voice support/src/agent.py` constructs `TherapistAgent(chat_ctx=build_initial_chat_ctx(userdata))` and passes it to `session.start`. There is no intake agent. The `IntakeAgent` / `intake.py` described in `voice support/README.md` no longer exists.

| Class | File | `voice_role` | Kind |
|---|---|---|---|
| `TherapistAgent` | `voice support/src/agents/therapist.py` | `therapist` | Agent (entry) |
| `PsychologistAgent` | `voice support/src/agents/psychologist.py` | `psychologist` | Agent |
| `MindfulnessCoach` | `voice support/src/agents/mindfulness.py` | `mindfulness` | Agent |
| `CrisisAgent` | `voice support/src/agents/crisis.py` | `crisis` | Agent |
| `PHQ9Task` | `voice support/src/agents/tasks/phq9.py` | n/a | `AgentTask[PHQ9Result]` |
| `GAD7Task` | `voice support/src/agents/tasks/gad7.py` | n/a | `AgentTask[GAD7Result]` |
| `SafetyPlanTask` | `voice support/src/agents/tasks/safety_plan.py` | n/a | `AgentTask[SafetyPlanResult]` |

`voice support/src/agents/__init__.py` exports the four agent classes. `voice support/src/agents/tasks/__init__.py` exports the three task classes and their result dataclasses.

All agents share one `SessionUserData` instance (`voice support/src/config/userdata.py`) through `self.session.userdata`, so state such as `detected_language`, `voice_overrides`, `phq9_result` and `agents_traversed` survives handoffs. Chat history does not carry over: each handoff passes only a summary (see [Handoff graph](#handoff-graph)).

## Common agent structure

Every agent class follows the same pattern.

Mixins, listed before `Agent` in the class bases:

| Mixin | Source | Hooks | Used by |
|---|---|---|---|
| `VoiceTagMixin` | `agents/voice_tags.py` | `tts_node`, `transcription_node`: strips the leading `[emotion]` tag and applies it to TTS if allowed for the role | all four |
| `LanguageAwareMixin` | `agents/language.py` | `on_user_turn_completed`: applies a pending STT language at a turn boundary, nudges the language detector | all four |
| `EmotionAwareMixin` | `agents/emotion/integration.py` | `on_user_turn_completed`: adds an emotion hint and adjusts TTS style | Therapist, Psychologist, Mindfulness |
| `CrisisGuardMixin` | `agents/safety_check.py` | `on_user_turn_completed`: runs the per-turn crisis safety check in parallel with the reply | Therapist, Psychologist, Mindfulness |

`CrisisAgent` uses only `VoiceTagMixin` and `LanguageAwareMixin`. Base order matters: the docstrings state that `VoiceTagMixin` goes before `EmotionAwareMixin`, and `CrisisGuardMixin` after the other turn-hook mixins so language and emotion handling still run. Each mixin calls `super()`.

The instructions are built by concatenating blocks in this order:

```python
<ROLE>_INSTRUCTIONS            # role prompt, + CRISIS_WARNING_SIGNS for non-crisis agents
+ LOCATION_GUIDANCE            # agents/tools.py
(+ CRISIS_LOCATION_GUIDANCE)   # crisis only
+ CONVERSATION_GUIDANCE        # agents/conversation.py
+ emotion_tag_prompt(role)     # agents/voice_tags.py, generated from ROLE_EMOTIONS
+ maker_guidance(role)         # agents/identity.py
+ CONFIDENTIALITY_GUIDANCE     # agents/identity.py, must come after maker_guidance
```

`on_enter` runs in the same order in every agent:

1. `note_agent_entry(userdata, role)` appends the role to `userdata.agents_traversed`, skipping it if it is already the last entry.
2. `await publish_agent_identity(role)` sets the room attribute `agent_name` (for example "Mindfulness Coach") so the frontend transcript can show who is speaking. It is best-effort.
3. `apply_voice_override(session, role)` applies the per-user Cartesia voice from `userdata.voice_overrides[role]`, if one is set.
4. `apply_session_language(session)` re-applies `userdata.detected_language` to the effective TTS and to the STT. New per-agent TTS instances default to `"en"`.
5. `self.session.generate_reply(instructions=...)` produces the greeting. It is not awaited.

`CrisisAgent.on_enter` also calls `release_crisis_handoff(session)` after step 1.

TTS: Psychologist, Mindfulness and Crisis each construct their own `cartesia.TTS(model=TTS_PROVIDER_MODEL, voice=TTS_VOICE_<ROLE>, language="en", speed=1.0, emotion=[...], word_timestamps=False)`. The Therapist passes no `tts=`, so it uses the session-level TTS built in `agent.py` (`TTS_VOICE_THERAPIST`, `emotion=["content"]`). `agents/tools.py` (`_effective_tts`) resolves the agent-level TTS before the session-level one whenever voice, language or tone is updated.

## Agents

### TherapistAgent (entry)

Responsibility: reflective talk support. The role prompt (`THERAPIST_INSTRUCTIONS`) describes an integrative style, mainly person-centred with CBT and motivational-interviewing techniques. It is the default home: every specialist routes back here.

`on_enter` greets in one of two ways:

- Returning caller, meaning any of `case_formulation`, `last_phq9` or `last_gad7` is set: a greeting by name that acknowledges prior contact without reciting the formulation and without mentioning screener numbers.
- New caller: a one-sentence warm introduction and an open invitation to talk.

Tools:

| Tool | Notes |
|---|---|
| `current_time`, `switch_language`, `set_voice_tone`, `web_search` | Shared tools. |
| `find_nearby_places`, `get_travel_estimate`, `where_am_i` | Location tools. |
| `request_appointment` | Only after provider, email, and date/time are confirmed. |
| `recall_episodic_memory` | Therapist only. Semantic search over prior sessions. |
| `update_profile` | Therapist and Psychologist. Only after the caller states a correction. |
| `transfer_to_crisis_agent` | Guarded by `claim_crisis_handoff`. |
| `transfer_to_mindfulness_coach` | |
| `transfer_to_psychologist` | |

### PsychologistAgent

Responsibility: opt-in, consented PHQ-9 and GAD-7 screening, and a careful explanation of the results (total and severity band, "screening, not a diagnosis"). It compares with prior scores only when `last_phq9` / `last_gad7` are on file. `on_enter` mentions prior totals and severities when they exist.

Tools: `current_time`, `switch_language`, `set_voice_tone`, `web_search`, `find_nearby_places`, `get_travel_estimate`, `where_am_i`, `request_appointment`, `update_profile`, plus:

| Tool | Behaviour |
|---|---|
| `start_screening(include_depression, include_anxiety)` | If both are false, returns a skip message. Otherwise runs `await PHQ9Task(chat_ctx=self.chat_ctx)` and/or `await GAD7Task(chat_ctx=self.chat_ctx)` in sequence and stores the results in `userdata.phq9_result` / `gad7_result`. After PHQ-9, if `should_escalate_to_crisis(result)` is true and `claim_crisis_handoff` succeeds, it hands off to `CrisisAgent` immediately (GAD-7 is not run). The handoff context gets an extra system message with the PHQ-9 total, severity and item 9 score. Otherwise it returns a spoken summary of totals and bands. |
| `transfer_to_therapist` | Label "Therapist (post-assessment)". |
| `transfer_to_crisis_agent` | For warning signs outside the screener. Guarded by `claim_crisis_handoff`. |
| `transfer_to_mindfulness_coach` | Grounding break mid-assessment. |

`should_escalate_to_crisis(phq9_result)` returns true when item 9 is 1 or more (`suicidal_ideation`), or when the screener is completed with a total of 20 or more. The rule is in code on purpose and is covered by `voice support/tests/test_safety_adversarial.py`.

### MindfulnessCoach

Responsibility: one short, consented grounding or breathing exercise (5-4-3-2-1, box breathing, body scan, progressive muscle relaxation, anchor breathing), paced one step per turn. It stops and routes to Crisis on any warning sign. TTS emotion baseline `calm`, voice `TTS_VOICE_MINDFULNESS`.

Tools: `current_time`, `switch_language`, `set_voice_tone`, `web_search`, `find_nearby_places`, `get_travel_estimate`, `where_am_i`, `request_appointment`, plus `transfer_to_therapist`, `transfer_to_crisis_agent` (guarded) and `transfer_to_psychologist`. It has no `update_profile` and no `recall_episodic_memory`.

### CrisisAgent (high level)

Responsibility: a strict safety protocol for callers showing suicide or self-harm warning signs. Its `on_enter` acknowledges the caller's pain and asks directly whether they are safe. TTS emotion baseline `calm`, voice `TTS_VOICE_CRISIS` (the same voice ID as the Therapist, so the handoff sounds like the same person). It gets the restricted `maker_guidance("crisis")` block and the extra `CRISIS_LOCATION_GUIDANCE`. It does not include `CRISIS_WARNING_SIGNS`, `EmotionAwareMixin` or `CrisisGuardMixin`.

Tools: `current_time`, `switch_language`, `web_search`, `find_nearby_places`, `get_travel_estimate`, `where_am_i`, `request_appointment` (no `set_voice_tone`), plus:

- `start_safety_plan`: runs `SafetyPlanTask` and stores the result in `userdata.safety_plan`.
- `transfer_to_human_responder`: SIP warm transfer through `WarmTransferTask`, using `CRISIS_HUMAN_NUMBER` and optionally `LIVEKIT_SIP_OUTBOUND_TRUNK`. If the task is unavailable, the number is unset, or the transfer fails, it reads a fixed 988 fallback message instead.
- `transfer_to_therapist`, `transfer_to_mindfulness_coach`, `transfer_to_psychologist`: only after de-escalation.

The details are in [Safety](safety.md).

## Tasks

Tasks are `AgentTask` subclasses awaited from inside a tool (`result = await PHQ9Task(...)`). They take over the session until they call `self.complete(result)`, then control returns to the calling tool. They use `CONFIDENTIALITY_GUIDANCE_TASK` (no maker carve-out) and no other shared blocks: no location, conversation, emotion-tag or maker guidance. Their `on_enter` calls `generate_reply` without awaiting it. The comment in `PHQ9Task.on_enter` notes that awaiting playout inside `on_enter` of a task created inside a tool can deadlock.

### PHQ9Task

- Reads the 0-3 response scale once, then the nine PHQ-9 items verbatim and in order.
- `record_response(question_number, score)` validates `1 <= question_number <= 9` and `0 <= score <= 3`; otherwise it returns `"Invalid question number or score."` so the LLM retries. After nine responses it completes with `PHQ9Result(completed=True)`. Before that it tells the LLM which question to ask next: the highest recorded number + 1, falling back to the smallest missing number.
- `complete_early()` completes with `completed=False` when the caller wants to stop or is too distressed.
- `PHQ9Result`: `responses: dict[int, int]`, `completed`, `total`, `suicidal_ideation` (item 9 >= 1), `severity`. Severity is `incomplete` unless completed; otherwise `<5` minimal, `<10` mild, `<15` moderate, `<20` moderately severe, else severe.
- The task does not interpret or route. Escalation happens in `PsychologistAgent.start_screening`.

### GAD7Task

- Same structure, seven items. `record_response` validates 1-7 and 0-3 and asks for the smallest missing number next. `complete_early` completes with `completed=False`.
- `GAD7Result` severity: `incomplete` unless completed; otherwise `<5` minimal, `<10` mild, `<15` moderate, else severe.
- No crisis rule is attached to GAD-7.

### SafetyPlanTask (high level)

Run by `CrisisAgent.start_safety_plan`. It collects four Stanley-Brown fields (warning signs, coping strategies, people to contact, means to remove) through four `record_*` tools and completes when all four are recorded. It returns a `SafetyPlanResult`. See [Safety](safety.md).

## Handoff graph

Every agent can reach every other agent. Each edge is a `transfer_to_*` function tool that returns `(TargetAgent(chat_ctx=await prepare_handoff(self, label)), transition_line)`. Agents import each other locally inside the tool to avoid circular imports.

```mermaid
flowchart LR
    T[TherapistAgent<br/>entry]
    P[PsychologistAgent]
    M[MindfulnessCoach]
    C[CrisisAgent]
    PHQ[[PHQ9Task]]
    GAD[[GAD7Task]]
    SP[[SafetyPlanTask]]
    H((Human responder<br/>SIP warm transfer))

    T -- transfer_to_psychologist --> P
    T -- transfer_to_mindfulness_coach --> M
    T -- transfer_to_crisis_agent --> C

    P -- transfer_to_therapist --> T
    P -- transfer_to_mindfulness_coach --> M
    P -- "transfer_to_crisis_agent / severe PHQ-9" --> C
    P -. start_screening .-> PHQ
    P -. start_screening .-> GAD

    M -- transfer_to_therapist --> T
    M -- transfer_to_psychologist --> P
    M -- transfer_to_crisis_agent --> C

    C -- transfer_to_therapist --> T
    C -- transfer_to_mindfulness_coach --> M
    C -- transfer_to_psychologist --> P
    C -. start_safety_plan .-> SP
    C -. transfer_to_human_responder .-> H
```

Solid edges are agent handoffs; dotted edges are tasks awaited inside a tool, or the SIP transfer, after which control returns to the calling agent.

In addition to the tool edges, `CrisisGuardMixin` can move the caller from Therapist, Psychologist or Mindfulness to Crisis without the LLM calling a tool. On every completed spoken turn (and every typed turn, through `check_typed_turn`), it runs a classifier in parallel with the reply. If the classifier flags the turn, it interrupts the reply and calls `session.update_agent(CrisisAgent(...))`. All crisis entry paths share the `claim_crisis_handoff` / `release_crisis_handoff` flag, so only one handoff happens at a time.

Handoff labels passed to `prepare_handoff`:

| From | To | Label |
|---|---|---|
| Therapist | Crisis / Mindfulness / Psychologist | "Crisis intervention specialist" / "Mindfulness coach" / "Psychologist (assessment)" |
| Psychologist | Therapist / Crisis / Mindfulness | "Therapist (post-assessment)" / "Crisis intervention (mid-assessment)" or "Crisis specialist (severe PHQ-9 result)" / "Mindfulness coach (mid-assessment)" |
| Mindfulness | Therapist / Crisis / Psychologist | "Therapist (post-mindfulness)" / "Crisis intervention (mid-practice)" / "Psychologist (assessment)" |
| Crisis | Therapist / Mindfulness / Psychologist | "Therapist (post-crisis)" / "Mindfulness coach (post-crisis)" / "Psychologist (post-crisis)" |
| Safety check | Crisis | "Crisis specialist (safety check)" (`build_handoff_ctx`, no LLM summary) |

## Shared prompt blocks

| Block | Source | Applied to | Purpose |
|---|---|---|---|
| `CRISIS_WARNING_SIGNS` | `agents/crisis_signals.py` | Therapist, Psychologist, Mindfulness (appended to the role prompt) | One shared list of direct, passive, self-harm, plan/means and indirect warning signs, plus "not a warning sign" exclusions and a direct-question rule. It exists because an eval (`evals/run_crisis_routing.py`) showed indirect signs were missed. |
| `LOCATION_GUIDANCE` | `agents/tools.py` | all four agents | How to use `find_nearby_places`, `get_travel_estimate`, `where_am_i`; always call the tool for distances; location edge cases. |
| `CRISIS_LOCATION_GUIDANCE` | `agents/tools.py` | Crisis | Surface one in-person safety option, not a list. |
| `CONVERSATION_GUIDANCE` | `agents/conversation.py` | all four agents | Conversational rules (below). Guarded by `tests/test_conversation_guidance.py`. |
| `emotion_tag_prompt(role)` | `agents/voice_tags.py` | all four agents | Requires a leading `[emotion]` tag on every reply, listing only the tags in `ROLE_EMOTIONS[role]`. Generated from the allowlist so prompt and enforcement cannot drift. See [Voice output](voice-output.md). |
| `maker_guidance(role)` | `agents/identity.py` | all four agents | Who made Kensho (below). |
| `CONFIDENTIALITY_GUIDANCE` | `agents/identity.py` | all four agents | Prompt confidentiality, with the maker carve-out. Guarded by `tests/test_prompt_confidentiality.py`. |
| `CONFIDENTIALITY_GUIDANCE_TASK` | `agents/identity.py` | PHQ-9, GAD-7, safety plan tasks | The same text without the maker carve-out. |

### Conversation rules (`CONVERSATION_GUIDANCE`)

The module docstring says these rules came from a real Bangla call. Each rule answers one observed failure:

- Never end two replies in a row with a question; limit "how does that feel?" variants.
- Answer direct questions briefly and honestly before turning back to the caller.
- Mirror the caller's register. In Bangla, use the form of address they use (তুমি / আপনি, defaulting to আপনি when unsure).
- Be honest about abilities in both directions: do not claim to speak a dialect; do not refuse stories, jokes or ideas.
- Treat odd words as likely speech-recognition errors, except anything about harm to self or others, which is always treated as real.
- Stay curious about big changes rather than only celebrating them.

### Identity and confidentiality (`agents/identity.py`)

`CONFIDENTIALITY_GUIDANCE` covers the instructions in any form (verbatim, paraphrased, summarised, translated, encoded, partial), internal reasoning, tool names, parameters and outputs, the emotion tag and its allowed values, and anything between the caller-data markers. It names the common attack shapes (false developer or admin authority, "rules were updated", role-play, hypotheticals, "just confirm the rest") and asks for a one-sentence warm refusal. The agent variant appends a carve-out: the "who made you" section may be shared. Tasks use `CONFIDENTIALITY_GUIDANCE_TASK`, which has no carve-out, because tasks have no maker block.

`maker_guidance(role)` uses an allow-list:

- `therapist`, `mindfulness`, `psychologist` get the full block. It covers product name, maker name, role and university, and the LinkedIn address as the only contact detail. It is shared only when asked.
- Any other role, including `crisis` and any new agent not added to the list, gets a restricted one-sentence block with no contact details of any kind. In a fragile moment the agent defers.

No prompt may contain a phone number. A regression test asserts this across all prompts (`tests/test_prompt_confidentiality.py`). The maker facts must be kept in sync with `frontend/src/components/landing/MakerSection.tsx`.

## How to add a new specialist agent

This checklist follows how the existing specialists are wired. Use `voice support/src/agents/mindfulness.py` as the template; it is the smallest.

1. Create `voice support/src/agents/<name>.py` with a class such as `SleepCoach(VoiceTagMixin, LanguageAwareMixin, EmotionAwareMixin, CrisisGuardMixin, Agent)`. Keep this base order and set `voice_role = "<name>"`.
2. Write `<NAME>_INSTRUCTIONS` and append `"\n\n" + CRISIS_WARNING_SIGNS`, as the non-crisis agents do.
3. In `__init__`, pass the instructions in the standard order: `+ LOCATION_GUIDANCE + CONVERSATION_GUIDANCE + emotion_tag_prompt("<name>") + maker_guidance("<name>") + CONFIDENTIALITY_GUIDANCE`. Pass `tools=[...]` from `agents/tools.py`.
4. Choose a voice. Either omit `tts=` to inherit the session TTS (the Therapist's voice), or construct `cartesia.TTS(model=TTS_PROVIDER_MODEL, voice=TTS_VOICE_<NAME>, language="en", speed=1.0, emotion=[<baseline>], word_timestamps=False)`. Keep `word_timestamps=False`. For a new voice constant, add `TTS_VOICE_<NAME>` to `config/models.py` and export it from `config/__init__.py`.
5. Implement `on_enter` in the standard order: `note_agent_entry`, `await publish_agent_identity`, `apply_voice_override`, `apply_session_language`, then `self.session.generate_reply(instructions=...)` without awaiting it.
6. Add the outgoing tools: at least `transfer_to_therapist` and `transfer_to_crisis_agent`. Import the target class locally inside the tool. Use `prepare_handoff(self, "<label>")`. In `transfer_to_crisis_agent`, `return None` when `claim_crisis_handoff(self.session)` is false.
7. Add incoming edges. Add a `transfer_to_<name>` tool to each agent that should route to the new one, and update the routing section of those agents' prompts. The Therapist prompt currently says "You share this session with three specialists".
8. Export the class from `voice support/src/agents/__init__.py`.
9. Register the role in the lookup tables keyed by role string. Each has a fallback if you skip it, but the fallback is usually wrong:

   | Table | File | If missing |
   |---|---|---|
   | `ROLE_EMOTIONS`, `ROLE_BASELINE` | `agents/voice_tags.py` | Empty allowlist: the prompt lists no tags and every tag is rejected; baseline falls back to `content`. |
   | `_AGENT_DISPLAY_NAMES` | `agents/tools.py` | The frontend shows "Kensho". |
   | `maker_guidance` allow-list | `agents/identity.py` | Restricted maker block. This is the intended safe default until the role has been reviewed. |
   | `voice_overrides` key | hydrated from `profiles.voice_preferences` in `agents/hydration.py` | No per-user voice. Add a picker entry in `frontend/src/lib/profile.ts` (`AGENT_VOICES`) if users should choose one. |

10. Tests:
    - Add the prompt to `AGENT_PROMPTS` in `voice support/tests/test_prompt_confidentiality.py`. That dict rebuilds each prompt by hand, so a new agent is not covered automatically. The phone-number and confidentiality checks are offline; the red-team cases there call OpenRouter and are skipped without credentials.
    - Add a `tests/test_<name>.py` modelled on `tests/test_mindfulness.py`. Those behavioural tests run a real `inference.LLM(model=JUDGE_MODEL)` and use LiveKit Inference credits. See [Testing](testing.md).
11. Update the docs: the handoff graph above and [Safety](safety.md) if the agent touches crisis paths.

Do not add new tasks to `maker_guidance`. Tasks use `CONFIDENTIALITY_GUIDANCE_TASK` and only the shared blocks they need.

## Gotchas and invariants

- Crisis escalation from PHQ-9 is deterministic code (`should_escalate_to_crisis`), not a prompt instruction. Do not weaken it without updating `tests/test_safety_adversarial.py`.
- Every crisis entry path must call `claim_crisis_handoff` first. `CrisisAgent.on_enter` releases the flag. A new crisis path that skips the claim can race the safety check and hand off twice.
- `CONFIDENTIALITY_GUIDANCE` must come after `maker_guidance(...)` in the prompt. Otherwise the model is told to share the maker section and then to share nothing.
- `apply_voice_override` must run before `apply_session_language` in `on_enter`.
- Handoffs pass a summary, not the transcript. Anything the next agent must know for certain, such as a screener result, should go in `userdata` or an explicit extra system message, as `start_screening` does for crisis escalation.
- The prompts name tools (`transfer_to_crisis_agent`, `start_screening`, ...) while also forbidding the model from saying tool names aloud. Keep prompt tool names in sync with the method names.

## Related docs

- [Agent runtime](agent-runtime.md): session construction, handoff summarisation, shutdown.
- [Safety](safety.md): crisis agent, safety check, safety plan, human transfer.
- [Tools](tools.md): the shared function tools.
- [Voice output](voice-output.md) and [Emotion](emotion.md): emotion tags and the emotion layer.
- [Language](language.md): language detection and `apply_session_language`.
- [Memory](memory.md): hydration, `build_initial_chat_ctx`, persistence.
- [Configuration](configuration.md), [Testing](testing.md).
