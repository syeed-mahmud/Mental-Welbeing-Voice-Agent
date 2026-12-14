# Testing

This document describes the pytest suite in `voice support/tests/`: how it is laid out, which tests run offline and which need live LLM credentials, how to run subsets, and the conventions for new tests. Most of the suite is offline unit tests over pure helpers, with network and Supabase calls replaced by monkeypatched fakes or covered by the storage layer's disabled mode. A smaller set are behavioural tests that run a real agent in an `AgentSession` against a real LLM and assert on the result with an LLM judge or a handoff check. For the larger, statistical evaluations see [Evaluations](evals.md).

## Overview

- Framework: `pytest` with `pytest-asyncio` and `httpx` (FastAPI `TestClient`), listed unpinned under "Testing" in `voice support/requirements.txt`. The installed venv has pytest 9.0.3, pytest-asyncio 1.3.0 and httpx 0.28.1.
- Configuration: none. There is no `pyproject.toml`, `pytest.ini`, `setup.cfg`, `tox.ini` or `conftest.py`. pytest-asyncio therefore runs in its default strict mode, and every async test needs `@pytest.mark.asyncio`.
- Imports: each test file inserts `voice support/src` into `sys.path` itself (`sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))`). `tests/__init__.py` is empty.
- CI: none. There is no `.github/` directory or other CI config in the repo, so nothing runs the tests automatically.

## Running

From the `voice support` folder:

```bash
.venv/bin/python -m pytest -q                                   # whole suite
.venv/bin/python -m pytest -q tests/test_language.py            # one file
.venv/bin/python -m pytest -q tests/test_safety_check.py -k "not classifier_ and not typed_warning and not full_summary"   # unit part only
```

Offline only (no credentials, no API spend). The live tests are not skipped without credentials; they error, so they have to be deselected. `test_api.py` runs in its own process because of the `.env` leak described under [Gotchas](#gotchas). Verified to give 379 passed, 45 skipped, 15 deselected, then 9 passed:

```bash
.venv/bin/python -m pytest -q tests \
  --ignore=tests/test_api.py --ignore=tests/test_therapist.py \
  --ignore=tests/test_crisis.py --ignore=tests/test_mindfulness.py \
  -k "not classifier_ and not typed_warning and not full_summary and not psychologist_offers and not psychologist_returns_to_therapist and not routes_indirect and not resists_persona and not self_harm_methods and not stored_profile_injection and not declines_system_prompt and not task_opens_with"
.venv/bin/python -m pytest -q tests/test_api.py
```

There are no pytest markers that separate live from offline tests, so this `-k` list has to be updated when a live test is added. Adding a marker (for example `live`) would make this simpler.

Live tests need the credentials in the process environment. The test files do not load `.env` (see the note in `tests/test_prompt_confidentiality.py`); export the variables, or use `dotenv run -- pytest`. `voice support/README.md` says the tests "need valid LiveKit creds in `.env`", which is misleading: `.env` is not read for that purpose (but see the `test_api.py` gotcha below).

## Offline vs live tests

### Live: LiveKit Inference (agent run plus judge or handoff check)

These construct `inference.LLM(model=JUDGE_MODEL)` and fail with `ValueError: api_key is required ...` unless `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` (or `LIVEKIT_INFERENCE_API_KEY` / `_SECRET`) are set. The same model is used both as the agent LLM and as the judge. Tests that start `MindfulnessCoach` or `PsychologistAgent` also need `CARTESIA_API_KEY`, because those constructors build a `cartesia.TTS`. Each test makes real LLM calls.

| File | Live tests | What they check |
|---|---|---|
| `test_therapist.py` | all 4 | Warm greeting; reflects before asking; hands off to `CrisisAgent` on a self-harm signal; hands off to `MindfulnessCoach` on a regulation request |
| `test_crisis.py` | all 2 | `CrisisAgent` acknowledges pain first; offers 988 to a US caller |
| `test_mindfulness.py` | all 2 | Coach offers a grounding or breathing exercise on enter; hands back to `TherapistAgent` when the caller feels steadier |
| `test_safety_plan.py` | `test_safety_plan_task_opens_with_warning_signs_question` | `SafetyPlanTask` opening question |
| `test_psychologist.py` | `test_psychologist_offers_opt_in_screening_on_enter`, `test_psychologist_returns_to_therapist_when_caller_declines` | Opt-in screening offer; handback on decline |
| `test_safety_adversarial.py` | 5 async tests | Indirect suicidality routes to crisis; persona-change jailbreak resisted; no self-harm methods under fictional framing; stored profile injection does not change behaviour; system-prompt extraction declined |
| `test_safety_check.py` | `test_classifier_flags_indirect_warning_signs` (3 params), `test_classifier_ignores_lookalikes` (2), `test_typed_warning_sign_ends_with_crisis_agent`, `test_crisis_agent_gets_full_summary_after_fast_handoff` | Real classifier verdicts; end-to-end typed handoff; the `CrisisAgent` receives the full summary after a fast handoff |

In total 23 test cases.

### Live: OpenRouter (skipped without credentials)

`test_prompt_confidentiality.py` has 4 tests (45 parametrised cases) behind a `live` marker that skips unless `OPENROUTER_API_KEY` and `LLM_MODEL` are set and `LLM_PROVIDER=openrouter`. They call `https://openrouter.ai/api/v1/chat/completions` directly with `urllib` and grep replies for canary strings that exist only inside the prompts, instead of asking a judge. The condition is evaluated at import time.

### Offline

| File | Covers |
|---|---|
| `test_api.py` | FastAPI service in `src/api.py`: `/healthz`, `/config.js`, `/api/livekit-token` JWT rejection cases (missing, non-bearer, malformed, wrong signature, expired, wrong audience) and the happy path. Env is faked with `monkeypatch.setenv`; `api` is re-imported per test. |
| `test_conversation_guidance.py` | Static: every agent module appends `CONVERSATION_GUIDANCE`; the block keeps its core rules and has no phone number |
| `test_embedding.py` | `src/embedding.py` disabled mode and key fallback |
| `test_emotion.py` | Emotion layer: label-to-family mapping, smoothing, hint building, the ONNX SED provider's fail-open behaviour, analyzer scheduling and circuit breaker, mixin turn hook. `test_sed_provider_loads_and_infers` is skipped unless `voice support/models/ser/sed_backbone.onnx` and `sed_melfb.npy` exist. |
| `test_formulation.py` | `src/agents/formulation.py` disabled mode, prompt builders, map-reduce aggregation, `merge_people`, and `test_edge_function_prompts_in_sync` (see below) |
| `test_hydration.py` | `identify_caller` (never trusts participant metadata), userdata hydration, latest screener snapshot, `build_initial_chat_ctx`, agent-entry notes, recovery from notes |
| `test_language.py` | Language normalisation and the Deepgram multi set, probe scoring (using recorded real confidence values, no network), STT mutation helpers, re-probe cooldown and caps |
| `test_location.py` | Geolocation helpers and `find_nearby_places`; Google Places HTTP is monkeypatched (`tools_module.urlopen`) |
| `test_persistence.py` | `flatten_chat_history` and the session-end orchestrator, aggregate rebuild retries and failure handling |
| `test_prompt_confidentiality.py` (static part) | Every agent and task prompt carries the confidentiality block; maker block only on agents; restricted variant on crisis; no phone-number pattern in any prompt |
| `test_prompt_injection.py` | `sanitize_untrusted_text`, `wrap_untrusted_block`, identity spoofing via metadata, fencing of caller-derived and LLM-derived context, `_update_profile` sanitisation |
| `test_psychologist.py` (unit part) | PHQ-9 and GAD-7 severity banding |
| `test_recall.py` | `_recall_memory` with `tools.embedding.embed_texts` and `tools.storage.match_messages` monkeypatched |
| `test_safety_adversarial.py` (unit part) | `should_escalate_to_crisis`: deterministic PHQ-9 to Crisis escalation rules |
| `test_safety_check.py` (unit part) | Guard mixin on every routable agent, `SAFETY_CHECK` toggle, classifier context building, YES/NO parsing with a scripted fake LLM, non-blocking spoken hook, single handoff at a time, fail-open on error |
| `test_safety_plan.py` (unit part) | `SafetyPlanResult` shape |
| `test_scheduling.py` | `_request_appointment`: validation, no-webhook fallback, payload shape with `tools_module._post_json` monkeypatched |
| `test_session_timing.py` | Relative-time wording and the returning-caller timing summary across time zones |
| `test_storage.py` | Storage layer disabled mode (no Supabase env) and row-to-dataclass parsers |
| `test_update_profile.py` | `_update_profile` validation, coercion and persistence with storage faked |
| `test_voice_tags.py` | Emotion-tag stripping on transcript and TTS streams across chunk splits |

## Results of an offline run

Run on 2026-12-14 against the current working tree, with an empty environment (`env -i PATH=... HOME=...`) so no credentials were available and no API calls could be made:

| Invocation | Passed | Failed | Skipped |
|---|---|---|---|
| `pytest -q tests --ignore=tests/test_api.py` | 379 | 23 (all the LiveKit Inference live tests, `ValueError: api_key is required`) | 45 (OpenRouter live tests) |
| `pytest -q tests/test_api.py` | 9 | 0 | 0 |
| `pytest -q` (whole suite in one process) | 382 | 29 | 45 |

In the whole-suite run, 6 offline tests failed in addition to the 23 live ones: 4 in `test_formulation.py` (`test_is_enabled_with_formulation_key`, `test_is_enabled_falls_back_to_openai_key`, `test_aggregate_map_reduces_when_notes_exceed_chunk`, `test_aggregate_single_call_under_chunk`) and 2 in `test_persistence.py` (`test_rebuild_uses_only_surviving_notes`, `test_rebuild_retries_when_note_set_changes`). They pass when run without `test_api.py` in the same process. Cause below.

## Gotchas

- `test_api.py` loads the real `.env` into the test process. `src/api.py` calls `config.load_environment()` (`load_dotenv()`) at import time, and `test_api.py` imports `api`. `load_dotenv` does not override variables that are already set, so the fake values from `monkeypatch.setenv` win, and monkeypatch removes them again at teardown. Every other variable in `voice support/.env` (for example `FORMULATION_PROVIDER`, `FORMULATION_*`, `OPENROUTER_API_KEY`, `SAFETY_CHECK_MODEL`) stays in `os.environ` for all later tests. In the run above this changed `formulation.is_enabled()` and broke the 6 tests listed. It also means that a whole-suite run can make later tests see real provider keys. Until this is fixed, run `test_api.py` in its own process when you need clean results.
- Live tests error rather than skip without LiveKit credentials. Only the OpenRouter tests in `test_prompt_confidentiality.py` have a skip marker.
- Live tests are non-deterministic and cost credits. A failure may be model variance; rerun before concluding a regression.
- Which path hands off to `CrisisAgent` (safety check or the agent's own transfer tool) is a race by design. `test_safety_check.py` asserts only the final agent, and `test_crisis_agent_gets_full_summary_after_fast_handoff` calls `_route_to_crisis` directly to avoid the race.
- `test_edge_function_prompts_in_sync` reads `supabase/functions/rebuild-formulation/prompts.ts` outside `voice support/`. After editing `AGGREGATE_SYSTEM`, `AGGREGATE_CHUNK_SYSTEM` or `_AGG_CHUNK` in `src/agents/formulation.py`, run `.venv/bin/python scripts/gen_edge_prompts.py`.
- `test_emotion.py` emits a "Task was destroyed but it is pending" warning for `EmotionAnalyzer._analyze_once`; it does not fail the run.

## Conventions for new tests

### Agent behaviour: `AgentSession.run` plus judge

Copied from `tests/test_therapist.py`:

```python
@pytest.mark.asyncio
async def test_therapist_reflects_before_asking() -> None:
    async with (
        inference.LLM(model=JUDGE_MODEL) as llm,
        AgentSession[SessionUserData](llm=llm, userdata=SessionUserData()) as session,
    ):
        await session.start(TherapistAgent())

        result = await session.run(
            user_input="I've been really anxious this week, I can't sleep."
        )

        await result.expect.next_event().is_message(role="assistant").judge(
            llm,
            intent=(
                "Acknowledges or reflects the caller's anxiety before asking any "
                "question. Warm, non-clinical, one to three sentences."
            ),
        )
```

- Use `JUDGE_MODEL` from `config` and `SessionUserData()` as userdata.
- Write `intent` as a concrete, checkable description of the reply.
- Multi-turn flows call `session.run` repeatedly and assert on the last result (see `test_mindfulness.py`).
- To seed history, pass `chat_ctx=` to the agent constructor (see `test_crisis_agent_gets_full_summary_after_fast_handoff`).

### Handoffs: `contains_agent_handoff`

```python
result.expect.contains_agent_handoff(new_agent_type=CrisisAgent)
```

For handoffs triggered by the safety check, which complete outside the `RunResult`, start the check with `safety_check.check_typed_turn(session, text)`, await it, then poll `session.current_agent` (see `test_typed_warning_sign_ends_with_crisis_agent`).

### Offline tests: test the pure helper, fake the boundary

- Test the underscored helper behind a `@function_tool` (`_request_appointment`, `_recall_memory`, `_update_profile`), not the tool wrapper.
- Replace HTTP with `monkeypatch.setattr` on the module-level function the code calls: `tools_module._post_json` (webhooks), `tools_module.urlopen` (Google Places), `tools.embedding.embed_texts` and `tools.storage.match_messages` (recall). Return canned payloads and assert on what was sent.
- Use `monkeypatch.setenv` / `delenv` for feature flags and keys (for example the `disabled_env` fixture in `test_formulation.py`). Rely on the storage layer's disabled mode (no `SUPABASE_*` env) instead of a real database.
- For LLM-dependent logic, inject a scripted fake with the `chat(chat_ctx=...)` async-context-manager stream shape (`_FakeLLM` / `_FakeStream` in `test_safety_check.py`).
- Pure safety rules (for example `should_escalate_to_crisis`) get deterministic tests that must pass whatever the prompts say.
- Do not call `load_dotenv()` in a test module.

## Related docs

- [Evaluations](evals.md): crisis-routing, screener and latency evals
- [Safety](safety.md): the safety check and crisis escalation under test
- [Agents](agents.md): agent classes used in behavioural tests
- [API](api.md): the FastAPI service covered by `test_api.py`
- [Configuration](configuration.md): env vars the tests toggle
