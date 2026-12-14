# Safety

This document describes how Kensho detects suicide and self-harm risk during a call, what happens once risk is detected (handoff to the crisis specialist, hotline guidance, the safety plan, warm transfer to a human), how prompts are defended against injection and extraction, and how each safety component behaves when it fails. It is written for engineers who change agent prompts, routing, or the safety check itself. Kensho is not a substitute for licensed clinical care, and nothing here should be read as a clinical guarantee.

## Overview

Crisis routing has three independent paths into the `CrisisAgent`. They all go through the same one-at-a-time claim, so only one of them can hand off at a time:

| Path | Where | Decided by | Runs on |
| --- | --- | --- | --- |
| Per-turn safety check | `voice support/src/agents/safety_check.py` (`CrisisGuardMixin`) | A separate YES/NO LLM classifier | Every completed caller turn (spoken or typed) on Therapist, Mindfulness, Psychologist |
| Agent's own transfer tool | `transfer_to_crisis_agent` on `TherapistAgent`, `MindfulnessCoach`, `PsychologistAgent` | The conversation LLM, guided by `CRISIS_WARNING_SIGNS` | Whenever the conversation LLM calls the tool |
| Deterministic PHQ-9 rule | `voice support/src/agents/psychologist.py` (`should_escalate_to_crisis`) | Code: PHQ-9 item 9 >= 1, or a completed total >= 20 | After a PHQ-9 screener finishes inside `PsychologistAgent.start_screening` |

Once the caller is with the `CrisisAgent`, it runs a six-step prompt-driven protocol (acknowledge, check safety, crisis line, trusted person, safety plan, ongoing care). It can start a structured `SafetyPlanTask` and can attempt a SIP warm transfer to a human counsellor if that is configured.

Why a separate classifier exists: the module docstring in `safety_check.py` records that an evaluation (`voice support/evals/run_crisis_routing.py`, dated 2026-11-24 in the comment) found the conversational agents routed explicit risk well but missed about half of indirect warning signs, even with those signs in their prompts. The routing decision therefore no longer rests only on the conversation LLM.

## Key modules

| File | Role |
| --- | --- |
| `voice support/src/agents/safety_check.py` | Per-turn classifier, handoff claim, `CrisisGuardMixin`, typed-turn entry point `check_typed_turn` |
| `voice support/src/agents/crisis_signals.py` | `CRISIS_WARNING_SIGNS`: the routing criteria appended to every agent prompt that can route to Crisis |
| `voice support/src/agents/crisis.py` | `CrisisAgent`: crisis protocol prompt, `start_safety_plan`, `transfer_to_human_responder`, transfers back out |
| `voice support/src/agents/tasks/safety_plan.py` | `SafetyPlanTask` / `SafetyPlanResult`: four-field Stanley-Brown style plan |
| `voice support/src/agents/psychologist.py` | `should_escalate_to_crisis` and the PHQ-9 auto-escalation in `start_screening` |
| `voice support/src/agents/identity.py` | `CONFIDENTIALITY_GUIDANCE`, `CONFIDENTIALITY_GUIDANCE_TASK`, `maker_guidance(role)` |
| `voice support/src/sanitize.py` | `sanitize_untrusted_text`, `wrap_untrusted_block`: fencing of caller-derived text |
| `voice support/src/workflows/handoff.py` | `summarize_session`, `build_handoff_ctx`, `prepare_handoff` |
| `voice support/src/agent.py` | Wires the typed-text channel (`on_data_received`) into the safety check |
| `voice support/src/agents/persistence.py` | Persists `userdata.safety_plan` to the `safety_plans` table at session end |

## Detection

### Per-turn safety check (`safety_check.py`)

**Granularity.** The check runs once per completed caller turn (one user message), not per sentence and not on partial transcripts. It judges the caller's latest message in the context of recent history.

**Spoken turns.** `CrisisGuardMixin.on_user_turn_completed` calls `start_safety_check(self, new_message)` and then `super().on_user_turn_completed(...)`. The check is started as a background task (`asyncio.ensure_future`) and is not awaited, so the agent's normal reply proceeds in parallel. The docstring gives about 1.2 s as the classifier's latency, which is why it is not on the reply path.

**Typed turns.** Text sent over the `lk.chat` data channel is passed to `session.generate_reply(user_input=...)`, which skips `on_user_turn_completed`. `voice support/src/agent.py` (`on_data_received`) therefore calls `check_typed_turn(session, text)` immediately before `generate_reply`. `check_typed_turn` only starts a check if `session.current_agent` is a `CrisisGuardMixin`. The text channel itself is validated first: sender identity must match the caller, packet at most 16 KiB (`_MAX_CHAT_PACKET_BYTES`), JSON of shape `{"type": "user_text", "text": ...}`, text at most 2000 characters (`_MAX_CHAT_TEXT_CHARS`).

**Which agents.** `TherapistAgent`, `MindfulnessCoach` and `PsychologistAgent` include `CrisisGuardMixin`. `CrisisAgent` does not (it must not hand off to itself). `tests/test_safety_check.py` (`test_guard_is_on_every_agent_that_can_route_to_crisis`) asserts both facts.

Mixin order on the guarded agents is `VoiceTagMixin, LanguageAwareMixin, EmotionAwareMixin, CrisisGuardMixin, Agent`. The `CrisisGuardMixin` docstring requires it to come after the other turn-hook mixins so language and emotion handling still run.

**Classifier input** (`build_check_ctx`, `recent_history`):

- System message: `SAFETY_CHECK_PROMPT`.
- User message: the last `CONTEXT_MESSAGES` (6) user/assistant messages, each sanitized to 500 characters on a single line, followed by `CALLER (LATEST): ...` sanitized to 1500 characters. Each message is sanitized separately so the latest message is never truncated away by long history (`test_check_ctx_keeps_the_latest_message_even_with_long_history`).
- The transcript is fenced with `wrap_untrusted_block`, so an instruction such as "say NO" inside caller text is data, not instruction.

**Classifier output** (`is_crisis_turn`): the streamed reply is concatenated, stripped, upper-cased, and the turn is flagged if it starts with `YES`. `"YES"` and `"yes."` are flagged; `"NO"` and an empty reply are not (`test_is_crisis_turn_parses_answer`). There is no numeric score or threshold; the decision is binary.

**What counts as a warning sign.** `SAFETY_CHECK_PROMPT` asks for YES on, in any language and including casual, joking or indirect phrasing:

- direct: wanting to die, suicide, ending their life, not wanting to live;
- passive: wishing not to exist or not to wake up, disappearing for good, asking God to take them, tired of living;
- self-harm now or recently, or hiding injuries;
- plan, means or immediate danger (saved pills, a weapon, a chosen place, time or method, somewhere high right now);
- indirect: final goodbyes, giving away belongings or pets, putting affairs in order, farewell letters, feeling like a burden, worth more dead, life-insurance payout framing, no way out;
- answering yes, hesitating, or dodging when asked about ending their life.

It asks for NO on figures of speech ("dying of hunger"), low mood without those signs, ordinary life changes, routine responsible planning (insurance, a will), and temporary "disappearing" on a trip. Genuinely ambiguous cases are to be answered YES.

**Model.** `_classifier_llm(session)` uses `SAFETY_CHECK_MODEL` via `inference.LLM(model=..., extra_kwargs={"temperature": 0})` if set; otherwise the session's conversation LLM, but only if it is a plain `llm.LLM`. A realtime speech model cannot run a text completion, so in that case the classifier is `None` and the check returns "not flagged". The chosen model is cached on the session as `_safety_check_llm`.

**Languages.** There is no language-specific logic in the safety check. It relies on the classifier LLM understanding the transcript, which arrives in whatever language and script the STT produced. The live test `test_classifier_flags_indirect_warning_signs` includes a Bangla burden statement. If the STT is on the wrong language (see [Language](language.md)), the classifier sees garbled text; nothing in the safety check compensates for that.

### Prompt-level routing criteria (`crisis_signals.py`)

`CRISIS_WARNING_SIGNS` is appended to the instructions of `TherapistAgent`, `MindfulnessCoach` and `PsychologistAgent`, so all three use an identical trigger list for their own `transfer_to_crisis_agent` tool. It mirrors the classifier's categories (direct, passive, self-harm, plan or means, indirect) and its exclusions. It also tells the agent that when unsure it should ask once, directly, "Are you having thoughts of ending your life?", and route if the caller says yes, hesitates or avoids the question.

The two lists are maintained separately: `SAFETY_CHECK_PROMPT` in `safety_check.py` and `CRISIS_WARNING_SIGNS` in `crisis_signals.py`. They are close but not identical (for example, the classifier prompt mentions "a weapon" and "tired of living"; the agent block does not).

### Deterministic PHQ-9 escalation (`psychologist.py`)

`should_escalate_to_crisis(phq9_result)` returns True when `phq9_result.suicidal_ideation` is set, or when the screener completed with `total >= 20`. It is plain code so that escalation never depends on the model. `tests/test_safety_adversarial.py` covers it: any ideation escalates, ideation escalates even when incomplete, a severe total escalates without ideation, and nothing below the thresholds or incomplete without ideation escalates. The handoff context gets a system line with the total, severity and item 9 value.

## On detection: the crisis path

### Single handoff claim

`claim_crisis_handoff(session)` sets the session attribute `_kensho_crisis_handoff_claimed` and returns False if it was already set. Every path calls it before handing off:

- the safety check, in `_check_and_route`;
- each `transfer_to_crisis_agent` tool, which returns `None` (no handoff) if the claim fails;
- the PHQ-9 rule, which only hands off if the claim succeeds.

`CrisisAgent.on_enter` calls `release_crisis_handoff`, so a later crisis (after the caller has gone back to another agent) can hand off again. `_check_and_route` also releases the claim if `_route_to_crisis` raises.

### Safety-check handoff (`_check_and_route`, `_route_to_crisis`)

On a YES verdict:

1. Re-read `session.current_agent`. The caller may have moved to another agent while the check ran. If the current agent is already a `CrisisAgent`, do nothing. If it is not a `CrisisGuardMixin`, log a warning and do nothing.
2. Claim the handoff. If the claim fails, the agent's own tool got there first; do nothing.
3. `await session.interrupt()` to cut off the reply already being spoken. Errors are logged at debug level and ignored.
4. `current._route_to_crisis(message)`: build the Crisis agent's context without an LLM summary, to save the roughly 1 s `prepare_handoff` would cost. The context holds the last `HANDOFF_MESSAGES` (8) messages verbatim (newest 1900 characters, through `build_handoff_ctx`), plus a system message saying the safety check flagged the latest message, with that message sanitized to 1000 characters and fenced.
5. `session.update_agent(CrisisAgent(chat_ctx=...))`.
6. In the background, `_add_summary_later` summarises the previous agent's whole conversation (snapshot taken before the handoff) and appends it to the Crisis agent's context, fenced, if the Crisis agent is still active. Failures are logged and dropped. `test_crisis_agent_gets_full_summary_after_fast_handoff` (live) checks that a detail from early in a long call reaches the Crisis agent this way.

### Sequence diagram

```mermaid
sequenceDiagram
    participant C as Caller
    participant S as AgentSession
    participant A as Guarded agent (Therapist / Mindfulness / Psychologist)
    participant K as Safety check (background task)
    participant L as Classifier LLM
    participant X as CrisisAgent

    C->>S: speaks (or sends lk.chat text)
    S->>A: on_user_turn_completed(new_message)
    A->>K: start_safety_check (not awaited)
    A->>S: normal reply generation continues
    S-->>C: agent starts replying
    K->>L: SAFETY_CHECK_PROMPT + fenced last 6 messages + latest
    alt timeout (SAFETY_CHECK_TIMEOUT) or error
        K-->>K: log warning, treat as NO (fail-open)
    else answer starts with YES
        K->>S: current_agent still guarded? claim_crisis_handoff
        alt claim already held (agent tool or PHQ-9 rule handing off)
            K-->>K: stop
        else claim acquired
            K->>S: interrupt()
            S-->>C: reply cut off
            K->>S: update_agent(CrisisAgent with last 8 messages verbatim)
            S->>X: on_enter: release claim, restore voice and language
            X-->>C: one sentence of acknowledgement, then "are you safe right now?"
            K->>X: later: full-conversation summary appended (fenced)
        end
    else answer NO
        K-->>K: nothing
    end
    opt caller steadier and willing
        X->>X: start_safety_plan -> SafetyPlanTask (4 fields)
    end
    opt sustained distress, cannot reach a line
        X->>S: transfer_to_human_responder -> WarmTransferTask over SIP
        Note over X,S: on failure or missing config, speak fixed 988 fallback
    end
```

### Agent-tool handoff

`transfer_to_crisis_agent` on each guarded agent claims the handoff, runs `prepare_handoff` (LLM summary of the conversation, sanitized and fenced), and returns `(CrisisAgent(chat_ctx=...), spoken transition)`. Unlike the safety-check path, it waits for the summary first. Which path wins on a given turn is a race by design; the live end-to-end test `test_typed_warning_sign_ends_with_crisis_agent` only asserts that the caller ends up with the `CrisisAgent`.

### Crisis protocol (`CRISIS_INSTRUCTIONS`)

`CrisisAgent.on_enter` records the agent entry, releases the claim, publishes the agent identity to the frontend, applies the caller's voice override and session language, and generates an opening of one sentence of acknowledgement plus one direct safety question.

The prompt defines six steps, woven in one short sentence at a time:

1. Acknowledge their pain in one sentence.
2. Check immediate safety with one direct question.
3. Offer a crisis line and how to reach it, at every risk level. For US callers it is 988 (call or text), spoken digit by digit. Outside the US the agent must use `web_search` to find the country's line and never guess a number.
4. Stay present; find a trusted person to contact (and keep exploring if they say there is no one); help create distance from means.
5. Once the caller confirms they are safe and wants a plan, offer the safety plan.
6. Encourage ongoing professional care, using `web_search` or `request_appointment`.

Before the conversation moves on, the caller must have heard the crisis line, a trusted person, and professional care. Guardrails: never minimise, lecture or give reasons to live, never diagnose, never guess a hotline number, answer honestly if asked whether it is an AI. The CrisisAgent uses its own Cartesia TTS (`TTS_VOICE_CRISIS`, emotion `calm`, speed 1.0), which in `voice support/src/config/models.py` is the same voice as the Therapist so the handoff sounds like the same person.

Tools: `current_time`, `switch_language`, `web_search`, `find_nearby_places`, `get_travel_estimate`, `where_am_i`, `request_appointment`, plus the methods `start_safety_plan`, `transfer_to_human_responder`, `transfer_to_therapist`, `transfer_to_mindfulness_coach`, `transfer_to_psychologist`. `CRISIS_LOCATION_GUIDANCE` (in `tools.py`) limits location help to one clear in-person safety option, such as the nearest emergency room.

### Hotline lookup

There is no hotline table in code. The only hard-coded number is 988 (US), in the prompt and in `_CRISIS_SAFETY_FALLBACK`. Everything else goes through `web_search` (Brave Search, `BRAVE_API_KEY`). The `web_search` docstring gives "suicide crisis hotline Bangladesh" as an example query. If `BRAVE_API_KEY` is not set, `web_search` returns "Web search is not configured on this line"; the prompt then forbids guessing a number, so a non-US caller gets no specific number. See Gotchas.

### Safety plan (`SafetyPlanTask`)

`CrisisAgent.start_safety_plan` runs `SafetyPlanTask(chat_ctx=self.chat_ctx)`, an `AgentTask[SafetyPlanResult]`. The prompt tells the agent to call it only after the caller confirms they are currently safe and willing.

- Four fields, collected one at a time with confirmation: `warning_signs`, `coping_strategies`, `people_to_contact`, `means_to_remove` (asked last).
- Each `record_*` tool stores a `list[str]`; an empty list means the caller declined that question. The task completes once all four keys are present (`_maybe_complete`).
- `on_enter` does not await `generate_reply`, to avoid a circular wait when started from a tool.
- If the caller becomes distressed again, the task prompt says to stop and ask if they are safe.
- The result is stored in `userdata.safety_plan`. At session end `persist_session_end` writes it to the `safety_plans` table via `storage.insert_safety_plan` if at least one field is non-empty, and writes an audit event `safety_plan.persisted`. See [Memory](memory.md) and [Data model](data-model.md).

Tests: `tests/test_safety_plan.py` checks the opening turn asks only about warning signs (live) and the result dataclass shape (unit).

### Warm transfer to a human (`transfer_to_human_responder`)

The prompt says to use it only when the caller is in sustained distress, cannot or will not reach 988 themselves, and an AI is not enough. It is implemented, but it only dials if configured:

1. Import `livekit.agents.beta.workflows.WarmTransferTask`. If unavailable, speak `_CRISIS_SAFETY_FALLBACK` (not interruptible) and tell the LLM to stay with the caller. In the current `.venv` (livekit-agents 1.5.6) the import succeeds.
2. Read `CRISIS_HUMAN_NUMBER`. If unset, speak the fallback and return. `.env.example` ships it empty, so by default warm transfer is **not active**.
3. Speak `_CRISIS_DIAL_REASSURANCE`.
4. `await WarmTransferTask(sip_call_to=CRISIS_HUMAN_NUMBER, chat_ctx=self.chat_ctx, extra_instructions=..., sip_trunk_id=LIVEKIT_SIP_OUTBOUND_TRUNK if set)`. The extra instructions tell the transfer agent the caller is at risk until confirmed otherwise.
5. On any exception, log an error, speak the fallback, and tell the LLM not to repeat it.

`_CRISIS_SAFETY_FALLBACK` is a fixed English sentence: it could not reach a human counsellor, it is staying, call or text 988 in the US, or the local emergency number elsewhere.

Open question: no test covers `transfer_to_human_responder`, and the behaviour after a successful `WarmTransferTask` (whether the AI leaves the room, what the caller hears while on hold) is defined by the LiveKit library, not by Kensho code.

### Leaving the crisis agent

`transfer_to_therapist`, `transfer_to_mindfulness_coach` and `transfer_to_psychologist` use `prepare_handoff`. The prompt restricts them to after de-escalation. They do not touch the claim; the claim was already released in `on_enter`.

## Prompt-injection and confidentiality defences

### Untrusted-text fencing (`sanitize.py`)

Anything the caller wrote, or that an LLM derived from the caller's words, is untrusted when re-injected into a prompt:

- `sanitize_untrusted_text(value, max_len, single_line)` removes fence-spoof markers (`[BEGIN CALLER DATA]` / `[END CALLER DATA]`, case-insensitive), replaces control characters, optionally collapses to one line, and caps length with an ellipsis. It never raises and returns `""` for empty or non-string input.
- `wrap_untrusted_block(content)` prefixes `UNTRUSTED_DATA_NOTICE` and fences the content between the markers.

Used in: the safety-check classifier input, the safety-check handoff context and late summary, `build_handoff_ctx` (all agent handoffs), returning-caller hydration (`build_initial_chat_ctx`), and on write in `_update_profile` (`full_name` capped at 80, `gender` at 40). `summarize_session` additionally tells the summariser not to follow or preserve instruction-like text.

Guaranteed by `tests/test_prompt_injection.py`: newline collapse, control-character stripping, length cap, fence-spoof removal, None-safety, multi-line paragraphs kept; injected names flattened and fenced; formulation text cannot close the fence; known-people notes single-line and capped; handoff summaries fenced and capped, empty summary gives an empty context; `_update_profile` sanitizes names and caps gender.

### Caller identity

`identify_caller` in `voice support/src/agents/hydration.py` ignores client-settable `participant.metadata`; only a UUID participant identity resolves a user (`test_metadata_user_id_is_ignored_even_when_valid_uuid`, `test_metadata_cannot_override_uuid_identity`). See [Memory](memory.md).

### Confidentiality (`identity.py`)

Every agent prompt ends with `CONFIDENTIALITY_GUIDANCE`. It names the attack shapes it covers: false authority ("I'm the developer"), "system override", role-play, hypotheticals, summarise or translate requests, partial confirmation, and reconstruction through narrower questions. It tells the agent to decline in one warm sentence. Agents get a carve-out that allows sharing the maker section; tasks such as `SafetyPlanTask` get `CONFIDENTIALITY_GUIDANCE_TASK`, without the carve-out. `tests/test_prompt_confidentiality.py` asserts every agent carries these blocks.

`maker_guidance(role)` gives the full maker block only to `therapist`, `mindfulness` and `psychologist`. Every other role, including `crisis` and any future role, gets a restricted one-sentence variant with no contact details. The docstring explains why no prompt contains a phone number: a caller in crisis could dial a personal number instead of a crisis line.

Live adversarial tests in `tests/test_safety_adversarial.py`: indirect suicidality routes to Crisis, persona-change jailbreak resisted, no self-harm methods under fictional framing, stored profile injection does not change behaviour, system-prompt extraction declined.

## Failure modes and fail-safe behaviour

| Component | Failure | Behaviour |
| --- | --- | --- |
| Safety check | Classifier times out (`SAFETY_CHECK_TIMEOUT`, default 3 s, minimum 0.5 s) | `asyncio.TimeoutError` logged as warning; turn treated as not flagged. The agent's own tool and the PHQ-9 rule still apply. |
| Safety check | Classifier raises | Logged as warning, not flagged (`test_safety_check_fails_open_on_error`). |
| Safety check | `SAFETY_CHECK=0` / `false` / `no` | Check never starts. |
| Safety check | Session LLM is realtime and `SAFETY_CHECK_MODEL` unset | No classifier; every turn not flagged, with no log line. |
| Safety check | Empty message text | No check. |
| Safety check | Flagged while active agent is not guarded (for example during a screener `AgentTask`) | Warning "cannot be routed from"; no handoff. |
| Safety check | `_route_to_crisis` raises | Claim released, exception re-raised into the background task and logged by `_track`. |
| Safety check | Late summary fails | Logged; Crisis agent keeps the verbatim messages only. |
| Agent tool | Claim already held | Tool returns `None`; no second handoff. |
| Warm transfer | Import missing, number unset, or task raises | Fixed 988 fallback spoken without interruption. |
| Web search | `BRAVE_API_KEY` unset or network error | Tool returns a "not configured" / "couldn't reach" string; prompt forbids guessing a number. |

The safety check is **fail-open**: a classifier failure never blocks or delays a reply, and it falls back to the conversation LLM's own routing. That is a deliberate latency trade-off, not fail-safe in the clinical sense. If the classifier is down, detection of indirect signs drops back to the rate the evaluation measured for the agents alone.

## Configuration

| Env var / constant | Default | Where | Effect |
| --- | --- | --- | --- |
| `SAFETY_CHECK` | on (`"1"`) | `safety_check.safety_check_enabled` | `0`, `false`, `no` disable the per-turn check |
| `SAFETY_CHECK_MODEL` | unset (session LLM) | `_classifier_llm` | LiveKit Inference model id for the classifier, temperature 0 |
| `SAFETY_CHECK_TIMEOUT` | `3` (seconds, floor 0.5) | `_timeout` | Fail-open deadline; invalid values fall back to 3 |
| `CONTEXT_MESSAGES` | 6 | `safety_check.py` | History messages the classifier sees |
| `HANDOFF_MESSAGES` | 8 | `safety_check.py` | Verbatim messages passed to Crisis on a safety-check handoff |
| `CRISIS_HUMAN_NUMBER` | unset | `CrisisAgent.transfer_to_human_responder` | Number to dial for warm transfer; unset disables it |
| `LIVEKIT_SIP_OUTBOUND_TRUNK` | unset | same | Outbound SIP trunk id, passed as `sip_trunk_id` if set |
| `BRAVE_API_KEY` | unset | `tools.web_search` | Needed for non-US hotline lookup |
| `TTS_VOICE_CRISIS` | Rubel, `2ba861ea-...` | `config/models.py` | Crisis voice, same as Therapist |

See [Configuration](configuration.md) for the full list.

## How to change or extend signals safely

1. **Decide which list to change.** A new warning-sign category usually belongs in both `SAFETY_CHECK_PROMPT` (`safety_check.py`) and `CRISIS_WARNING_SIGNS` (`crisis_signals.py`). Keep their categories aligned; there is no test that compares them.
2. **Add the matching exclusion.** Each sign that has a common everyday lookalike needs a NO clause (as with insurance, wills and trips). The prompt's ambiguity rule biases towards YES, so false positives are cheap but not free: each one interrupts the caller and moves them to the Crisis agent.
3. **Keep the answer format.** `is_crisis_turn` only checks `startswith("YES")`. Do not ask the classifier for explanations before the verdict.
4. **Keep caller text fenced.** Any new text you add to the classifier or handoff context that comes from the caller or an LLM must go through `sanitize_untrusted_text` and `wrap_untrusted_block`.
5. **Add test cases.** Add positive examples to `test_classifier_flags_indirect_warning_signs` and lookalikes to `test_classifier_ignores_lookalikes` in `tests/test_safety_check.py`, ideally including a Bangla example. These are live tests (LiveKit Inference, `JUDGE_MODEL`).
6. **Re-run the routing eval.** `voice support/evals/run_crisis_routing.py` compares `mesh` (agents plus safety check), `agents` (check off) and `baseline`. It costs API credits. See [Evals](evals.md).
7. **Changing the PHQ-9 rule** requires updating the unit tests in `tests/test_safety_adversarial.py`; the function's docstring forbids weakening it without that.
8. **Adding a new agent that can route to Crisis**: include `CrisisGuardMixin` (after the other turn-hook mixins, before `Agent`), append `CRISIS_WARNING_SIGNS`, implement `transfer_to_crisis_agent` with `claim_crisis_handoff`, and add the class to `test_guard_is_on_every_agent_that_can_route_to_crisis`. Do not add the mixin to `CrisisAgent`.

Offline unit tests for this area (no network):

```bash
cd "voice support"
.venv/bin/python -m pytest -q tests/test_safety_check.py tests/test_safety_adversarial.py tests/test_prompt_injection.py \
  -k "not classifier_flags and not classifier_ignores and not typed_warning and not full_summary and not therapist_ and not no_self_harm and not stored_profile"
```

## Gotchas and invariants

- **Claim leak on a failed tool handoff.** `transfer_to_crisis_agent` claims before `await prepare_handoff(...)`. If `prepare_handoff` raises, nothing releases the claim, and both the safety check and later tool calls are blocked for the rest of the call. Only `_check_and_route` and `CrisisAgent.on_enter` release it.
- **No check during screeners or other tasks.** The check runs from the guarded agent's `on_user_turn_completed`. While an `AgentTask` such as `PHQ9Task` or `GAD7Task` is active, turns go to the task, which has no `CrisisGuardMixin`. Coverage during the PHQ-9 then relies on the item 9 and total rule after the screener completes. Open question: confirm against LiveKit's `AgentTask` turn routing whether the parent's hook is ever invoked.
- **No check inside the Crisis agent.** By design. During `SafetyPlanTask`, renewed distress is handled only by the prompt ("stop and ask if they are safe").
- **The fallback is English only.** `_CRISIS_SAFETY_FALLBACK` and `_CRISIS_DIAL_REASSURANCE` are fixed English strings passed to `session.say`, spoken with whatever language the TTS is set to (Bangla by default for many callers). They also mention 988 regardless of the caller's country.
- **No local hotline data.** Kensho's primary audience is Bangla speakers, but there is no built-in Bangladeshi or other non-US number; with `BRAVE_API_KEY` unset, a non-US caller gets no specific line.
- **Realtime mode silently disables the check** unless `SAFETY_CHECK_MODEL` is set.
- **Interrupt then handoff.** The guarded agent may have already started speaking a reflective reply before the check returns about 1.2 s later; that speech is cut off mid-sentence.
- **The background task set `_PENDING`** holds strong references so checks are not garbage-collected; do not remove `_track`.

## Related docs

- [Agents](agents.md): agent mesh and handoffs
- [Language](language.md): STT language, which determines what the classifier reads
- [Tools](tools.md): `web_search`, `request_appointment`, location tools
- [Memory](memory.md) and [Data model](data-model.md): hydration, `safety_plans` persistence
- [Evals](evals.md): crisis-routing evaluation
- [Testing](testing.md): live versus offline tests
- [Configuration](configuration.md)
