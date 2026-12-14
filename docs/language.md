# Language

This document explains how Kensho decides which language a caller speaks, how that choice is applied to speech recognition (Deepgram nova-3) and speech synthesis (Cartesia Sonic), how the language is re-checked and switched during a call, and how to add a language. Bangla is the primary audience, and Bangla is also the language the providers handle worst. Most of the code in this area exists to make Bangla recognition work.

## Overview

The spoken language is held in one field, `SessionUserData.detected_language` (BCP-47, default `"en"`, in `voice support/src/config/userdata.py`). Several sources write it, and three helpers in `voice support/src/agents/tools.py` push it to the live STT and TTS.

Sources, in order of arrival during a call:

1. **Profile** (returning callers): `hydrate_userdata` sets `detected_language = profile.preferred_language or "en"` (`voice support/src/agents/hydration.py`).
2. **Browser attribute** `user_lang`: read when the participant joins, and again in the `participant_attributes_changed` handler, because the browser usually sets it after the agent has read attributes (`voice support/src/agent.py`). It overrides the profile value if supported.
3. **Automatic detection**: `LanguageDetector` races candidate languages against the caller's first seconds of audio (`voice support/src/agents/language.py`).
4. **Mid-call re-check**: if a turn's transcript is in the wrong script for the current language, the race runs again.
5. **LLM tool** `switch_language(language_code)`: the conversation LLM can switch explicitly.
6. **`update_profile(preferred_language=...)`**: writes the field (and the profile) but does not retune STT or TTS by itself.

### Why Bangla needs special handling

From the `language.py` module docstring and `voice support/src/config/models.py`:

- Deepgram nova-3 `language="multi"` is one model covering exactly 10 languages (`STT_MULTI_LANGUAGES`: `en, es, fr, de, hi, it, ja, nl, pt, ru`). It auto-detects and code-switches among those 10 only.
- Bangla is not in that set. Sent through `multi`, Bangla comes back as Devanagari nonsense at about 0.73 confidence, high enough that nothing downstream notices. With `language="bn"` the measured result was the exact sentence at 0.994.
- The docstring lists provider auto-detect options that were tried and rejected for Bangla: Deepgram `detect_language`, Deepgram Flux, AssemblyAI multilingual models, ElevenLabs Scribe, Cartesia STT. It also rejects asking the conversation LLM, which answers "hi" when given the Devanagari garble.

Kensho therefore does its own detection by transcribing the same audio in several candidate languages and comparing scores.

## Supported languages

| Layer | Set | Source |
| --- | --- | --- |
| STT, multilingual mode | 10 languages in `STT_MULTI_LANGUAGES` | `config/models.py` |
| STT, explicit mode | 59 base codes in `STT_SUPPORTED_LANGUAGES` (includes `bn`, `ar`, `ta`, `ur`, `as`, `fa`, ...) | `config/models.py` |
| Auto-detect candidates | `bn, en, hi, ur, ar, ta` (`DEFAULT_CANDIDATES`), overridable | `language.py` |
| Frontend picker | `en, bn, hi, ur, ar, ta` (`SUPPORTED_LANGUAGES`) | `frontend/src/lib/language.ts` |
| TTS | Cartesia `sonic-3.6`, 44 languages per the comment in `config/models.py` | `config/models.py` |

"Supported" in agent code (`is_supported`) means "in `STT_SUPPORTED_LANGUAGES`". Nothing checks the code against Cartesia's TTS language list. See Gotchas.

## Key modules

| File | Symbols |
| --- | --- |
| `voice support/src/agents/language.py` | `normalize_language`, `is_supported`, `resolve_stt_language`, `transcript_script`, `script_mismatch`, `candidate_languages`, `score_probes`, `detect_language`, `LanguageDetector`, `LanguageAwareMixin`, `start_language_detection` |
| `voice support/src/agents/tools.py` | `apply_stt_language`, `apply_pending_stt_language`, `apply_session_language`, `switch_language`, `_effective_stt`, `_effective_tts`, `apply_voice_override` |
| `voice support/src/agent.py` | Initial STT/TTS construction, `user_lang` handling, `start_language_detection` call |
| `voice support/src/config/models.py` | `STT_PROVIDER_MODEL`, `STT_MULTI_LANGUAGES`, `STT_SUPPORTED_LANGUAGES`, `TTS_PROVIDER_MODEL`, `TTS_VOICE_*` |
| `frontend/src/lib/language.ts` | `getLanguage`, `setLanguageLocal`, picker list |
| `voice support/src/agents/conversation.py` | `CONVERSATION_GUIDANCE` (register matching, including Bangla তুমি / আপনি) |

## Mapping a language to STT and TTS

### STT (`resolve_stt_language`, `apply_stt_language`)

`normalize_language` lowercases and keeps only the base subtag (`"bn-BD"` becomes `"bn"`, `"EN-us"` becomes `"en"`). Region variants are dropped on purpose: nova-3 accepts every base code, but only some regional ones (`bn-IN` exists, `bn-BD` does not).

`resolve_stt_language(code)` returns:

- `"multi"` for `None`, empty, or any code in `STT_MULTI_LANGUAGES`, so those languages keep code-switching;
- the base code for anything else in `STT_SUPPORTED_LANGUAGES` (for example `"bn"`);
- `"multi"` with a warning for unknown codes.

`apply_stt_language(session, code)` resolves the target, finds the STT in use (`_effective_stt`: agent-level if an agent set one, otherwise session-level; no agent sets its own STT today), and calls `stt.update_options(language=target)`. If the STT is already on that target it does nothing, so the websocket is not reconnected without need. It never raises and returns `None` on failure or when there is no STT.

At session start, `voice support/src/agent.py` builds `deepgram.STT(model="nova-3", language=resolve_stt_language(userdata.detected_language))`, so a returning Bangla caller starts on `bn` immediately. This only applies in the non-realtime pipeline; with `LLM_PROVIDER=openai_realtime` there is no separate STT or TTS.

### TTS and voice selection

- The session TTS (used by the Therapist) is `cartesia.TTS(model="sonic-3.6", voice=TTS_VOICE_THERAPIST, language="en", speed=1.0, emotion=["content"], word_timestamps=False)`.
- `CrisisAgent`, `MindfulnessCoach` and `PsychologistAgent` each construct their own Cartesia TTS with `language="en"`. Each agent's `on_enter` then calls `apply_voice_override(session, role)` (per-user voice from `profiles.voice_preferences`) followed by `apply_session_language(session)`, which sets `tts.update_options(language=detected_language)` and re-applies the STT language. Without this, a handoff would reset speech to English.
- TTS language is set to the normalized code as is (for example `"bn"`). There is no separate TTS language mapping.
- **The voice does not change with language.** All four default voices are native Bangla voices from Cartesia's library:

| Role | Constant | Voice |
| --- | --- | --- |
| Therapist | `TTS_VOICE_THERAPIST` | Rubel (Bangla, male), `2ba861ea-7cdc-43d1-8608-4045b5a41de5` |
| Crisis | `TTS_VOICE_CRISIS` | Rubel, same as Therapist |
| Mindfulness | `TTS_VOICE_MINDFULNESS` | Ananya (Bangla, female), `48b9e1de-e2fa-4914-8b32-31c437813548` |
| Psychologist | `TTS_VOICE_PSYCHOLOGIST` | Rupam (Bangla, male), `ddf9ec71-3337-4a8a-a318-9a42f72433e2` |

  An English-speaking caller hears the same Bangla voice speaking English. The previous English defaults are listed in a comment in `config/models.py`. The frontend voice picker uses the same IDs (`frontend/src/lib/profile.ts`, `AGENT_VOICES`). See [Voice output](voice-output.md).
- `word_timestamps=False` and `sync_transcription=False` in `agent.py`: Cartesia word timestamps only support en/de/es/fr, and with Bangla the aligned-transcript synchroniser crashed and stalled the greeting.
- Emotion tags in agent replies are always written in English even when speaking another language (`voice support/src/agents/voice_tags.py`). See [Emotion](emotion.md).

### Reply language

No code tells the conversation LLM which language to reply in. It replies in the language of the transcript, and prompts tell it to call `switch_language` when the caller changes language. A correct transcript is therefore what keeps the reply language correct: Bangla transcribed as Devanagari led to Hindi replies (see the "Mid-call switches" section of the `language.py` docstring).

## Automatic detection

### Flow

```
caller mic --rtc.AudioStream 16 kHz mono--> LanguageDetector ring buffer (last 5 s)
                                                  |
   on_user_turn_completed (LanguageAwareMixin) ---+--> not settled: maybe_schedule()
                                                  |       (needs >= 2 s buffered)
                                                  |--> settled + script mismatch: request_reprobe()
                                                  v
                             detect_language(): WAV -> one Deepgram batch request per
                             candidate, in parallel threads -> score_probes()
                                                  |
                                       pending_language = winner
                                                  |
   next on_user_turn_completed --> apply_pending_stt_language():
        userdata.detected_language = winner; STT update_options; TTS update_options
```

### Start-up (`start_language_detection`)

Called from `voice support/src/agent.py` after `session.start()` with `prefer=userdata.detected_language` (profile or browser value). It no-ops if `LANGUAGE_AUTO_DETECT` is off. Otherwise it opens `rtc.AudioStream.from_participant(... SOURCE_MICROPHONE, sample_rate=16000, num_channels=1)`, pumps int16 frames (downmixed to mono float32) into `LanguageDetector.feed_frame`, stores the detector on the session as `_language_detector`, and registers a shutdown callback. Any error at start-up returns `None` and leaves the session on its current language.

### Scheduling

`LanguageAwareMixin.on_user_turn_completed` runs on every agent (all four include it). At each caller turn boundary it:

1. Applies any pending detected language (`apply_pending_stt_language`). The switch is done here, not when the probe finishes, because Deepgram's `update_options()` reconnects the websocket and doing that mid-utterance can drop audio.
2. If the detector has not settled, calls `maybe_schedule()`. This is single-flight and only starts once at least `MIN_PROBE_S` (2 s) of audio is buffered.
3. If it has settled, checks `script_mismatch(turn_text, detected_language)` and if true calls `request_reprobe(...)`.

The detector is thus driven by turn events; it has no timer of its own.

### Probing (`detect_language`, `_probe_once`)

- Requires `DEEPGRAM_API_KEY`; without it returns `(None, {})`.
- Converts the last up to `PROBE_WINDOW_S` (5 s) of audio to WAV, then sends one request per candidate to `https://api.deepgram.com/v1/listen?model=nova-3&language=<code>&punctuate=true` in parallel threads (12 s timeout each). These are batch calls separate from the streaming STT and are billed per minute. The comment estimates 5 s times 6 candidates at well under a cent.
- A failed probe becomes `confidence=0.0, transcript=""` and never raises.

### Scoring (`score_probes`)

```
score = confidence * min(1.0, len(transcript) / best_len)
```

- Candidates with `confidence < floor` (default 0.5) or an empty transcript are discarded. If none remain, the result is `(None, {})`.
- Coverage weighting exists for code-mixed speech. On a measured Bangla-English clip, `en` reported 0.999 having transcribed only the 19-character English tail, while `bn` scored 0.961 having captured all 60 characters. Weighted by length, `bn` wins.
- Scores within `margin` (default 0.05) of the leader are a tie. Ties go to the `prefer` hint if it is among the tied languages, otherwise to candidate priority (the order of `LANGUAGE_CANDIDATES`, Bangla first by default). The hint never overrides a clear winner.
- Priority breaks ties instead of refusing to switch: refusing would leave a Bangla caller on `multi`, which is the bug being fixed. The tie case matters because Tamil scored 0.943 on the same clip, 0.018 behind Bangla.

Guaranteed by `tests/test_language.py` (using real measured probe values): Bangla clips pick `bn`, English picks `en`, the mixed clip picks `bn` even though raw confidence would pick `en`, Bangla beats Hindi, low-confidence and empty candidates are dropped, ties follow priority then hint, and the hint does not override a clear winner.

### Settling

`LanguageDetector._run` sets `pending_language` and marks the detector settled when there is a winner. It also marks it settled when probes returned scores but nothing usable, and on any exception. If the probes returned nothing at all (no API key, all requests failed), it stays unsettled and `maybe_schedule` tries again on the next turn.

## Mid-call re-check and switching

### Script-mismatch re-probe

The first race settles the language from the caller's opening seconds. A caller who starts in English and moves to Bangla would otherwise stay on `multi` and be transcribed as Devanagari for the rest of the call.

- `transcript_script(text)` counts letters and combining marks (Indic vowel signs are marks) by Unicode block and returns `latin`, `bengali`, `devanagari`, `arabic`, `tamil` or `other`. It returns `None` with fewer than `MIN_SCRIPT_LETTERS` (6) letters, so "ok" or "হুম" says nothing.
- `LANGUAGE_SCRIPTS` maps languages to their expected script (`bn, as` to bengali; `hi, mr, ne` to devanagari; `ar, ur, fa` to arabic; `ta` to tamil; a list of Latin-script languages to latin). Languages not listed (ja, zh, ru, ...) are never flagged.
- `script_mismatch` is True only when both the expected script and the actual script are known and differ. Examples from tests: Devanagari garble with caller language `en` or `bn` is a mismatch; with `hi` it is not (a real Hindi speaker is left alone); Japanese text with `ja` is not.
- `request_reprobe` runs the race on the latest 5 s **without** the `prefer` hint, since the hint is the language now in doubt, so ties fall to candidate priority. It only runs after the first race has settled, when no probe is in flight, when at least 2 s of audio is buffered, at most `LANGUAGE_MAX_REPROBES` (default 3) times per call, and at least `REPROBE_COOLDOWN_S` (15 s) after the previous run. The ring buffer keeps filling until the re-probe budget is spent.

Tests: `test_reprobe_runs_without_the_stale_hint`, `test_reprobe_respects_cooldown`, `test_reprobe_is_capped_per_call`, `test_reprobe_waits_for_first_race`, `test_ring_keeps_filling_after_first_race`, `test_turn_hook_requests_reprobe_on_script_mismatch`.

### `switch_language` tool

Available to all four agents. `switch_language(language_code)`:

1. Normalizes the code; returns an error string if it cannot be read or is not in `STT_SUPPORTED_LANGUAGES`. The docstring says it accepts language names like "english", but `normalize_language` does not map names to codes, so `"english"` is rejected as unsupported. See Gotchas.
2. Sets `userdata.detected_language`.
3. Updates the effective TTS language.
4. Calls `apply_stt_language`: in-set languages stay on `multi`, others are named explicitly.
5. For identified callers with storage enabled, persists `preferred_language` to the profile so the next session starts in that language.
6. Returns guidance to the LLM: on `multi`, keep following the caller; otherwise, call the tool again if they switch.

### Browser attribute changes

`_on_attributes_changed` in `agent.py` applies a new supported `user_lang` that differs from the current value. After the session has started it calls `apply_session_language` on the live session. `frontend/src/lib/language.ts` (`getLanguage`) always sends a value: the stored choice, else the first supported browser language, else `"en"`.

## Code-mixed speech

- **Within the `multi` set** (for example English and Hindi), Deepgram code-switches natively, which is why `resolve_stt_language` keeps those languages on `multi` rather than locking them.
- **Bangla-English**: once the STT is on `bn`, the comments do not claim the English parts are transcribed in Latin script. The tests only establish that `bn` captures the full mixed clip (60 of 60 characters). Open question: what the `bn` model outputs for the English portions of a mixed utterance.
- **Detection on mixed audio** is handled by coverage weighting (above).
- **Mixed-script transcripts** such as Devanagari followed by an English phrase are classified by majority script (`test_transcript_script`). The re-probe cap and cooldown stop a genuinely mixed-script caller from repeatedly reconnecting the STT.

## Configuration

| Env var / constant | Default | Where | Effect |
| --- | --- | --- | --- |
| `LANGUAGE_AUTO_DETECT` | `1` | `auto_detect_enabled` | `1`, `true`, `yes` enable; anything else disables |
| `LANGUAGE_CANDIDATES` | `bn,en,hi,ur,ar,ta` | `candidate_languages` | Normalized, de-duplicated, filtered to supported codes; falls back to the default if nothing valid remains. Order is the tie-break priority. |
| `LANGUAGE_CONFIDENCE_FLOOR` | `0.5` | `detect_language` | Minimum probe confidence |
| `LANGUAGE_MARGIN` | `0.05` | `detect_language` | Tie window |
| `LANGUAGE_MAX_REPROBES` | `3` | `LanguageDetector` | Mid-call re-detections per call |
| `DEEPGRAM_API_KEY` | none | `detect_language` | Required for probes (and for the Deepgram STT plugin) |
| `PROBE_SAMPLE_RATE` | 16000 | constant | Probe audio sample rate |
| `PROBE_WINDOW_S` | 5.0 | constant | Audio sent per probe |
| `MIN_PROBE_S` | 2.0 | constant | Minimum buffered speech before probing |
| `REPROBE_COOLDOWN_S` | 15.0 | constant | Minimum gap between runs |
| `MIN_SCRIPT_LETTERS` | 6 | constant | Minimum letters to judge a script |
| `STT_PROVIDER_MODEL` | `nova-3` | `config/models.py` | Deepgram model |
| `TTS_PROVIDER_MODEL` | `sonic-3.6` | `config/models.py` | Cartesia model |

## How to add a language

1. **Check STT support.** Confirm nova-3 serves the language and that its base code is in `STT_SUPPORTED_LANGUAGES` (`config/models.py`). If it is one of the 10 `multi` languages, no STT work is needed.
2. **Check TTS support.** Confirm Cartesia `sonic-3.6` supports the code. Nothing in code verifies this.
3. **Script mapping.** Add the language to `LANGUAGE_SCRIPTS` in `language.py`. If its script is not one of the existing ones, add the Unicode block to `_SCRIPT_RANGES`. Without this, script-mismatch re-probes never fire for it.
4. **Detection candidates.** To have it detected automatically, add it to `DEFAULT_CANDIDATES` (or set `LANGUAGE_CANDIDATES` per deployment). Each candidate adds one Deepgram batch request per probe, and the position sets tie priority. Wide candidate sets raise the risk that some language transliterates anything at high confidence (the Tamil case).
5. **Frontend picker.** Add it to `SUPPORTED_LANGUAGES` in `frontend/src/lib/language.ts` so callers can declare it up front (this avoids the garbled first turn). See [Frontend](frontend.md).
6. **Voices.** The defaults are Bangla voices; decide whether they speak the new language acceptably or whether users should pick an override. See [Voice output](voice-output.md).
7. **Prompts.** Review `CONVERSATION_GUIDANCE` and agent prompts for register guidance specific to the language, as was done for Bangla.
8. **Tests.** Add `normalize_language` / `resolve_stt_language` cases, a `transcript_script` / `script_mismatch` case, and, if possible, real measured probe rows for `score_probes` in `tests/test_language.py`. Add a crisis-classifier example in the language to `tests/test_safety_check.py` (see [Safety](safety.md)).

Offline tests:

```bash
cd "voice support"
.venv/bin/python -m pytest -q tests/test_language.py
```

## Gotchas and invariants

- **First turns may be garbled.** Detection needs 2 s of speech, takes a round of batch requests, and is applied only at the *next* turn boundary. Until then a Bangla caller on `multi` is transcribed as Devanagari. The frontend docstring calls this "one garbled turn"; declaring the language in the picker avoids it.
- **Late attribute can override detection.** If `user_lang` arrives after the detector has applied a different language, `_on_attributes_changed` overwrites `detected_language` with the browser value. Because `getLanguage` defaults to `"en"`, a caller who never picked a language and has an English browser can be pulled back to `en`/`multi`. Open question: whether this race happens in practice; the attribute is usually set right after `room.connect()`, before the first 2 s of speech.
- **`update_profile(preferred_language=...)` does not retune STT/TTS**; it only writes `detected_language` and the profile. It also does not normalize or validate against the supported set (only a 2 to 12 character length check).
- **`switch_language` does not accept language names**, despite its docstring ("english" is rejected as unsupported).
- **TTS language is not validated.** A code that nova-3 supports but Cartesia does not would be passed to `tts.update_options(language=...)`; failures are only logged.
- **Fail-open everywhere.** Nothing in `language.py` may raise into the voice pipeline; every error leaves the current language in place.
- **Realtime mode.** With `LLM_PROVIDER=openai_realtime` there is no Deepgram STT or Cartesia TTS; the detector can still start, but the STT and TTS helpers find nothing with `update_options` and no-op.
- **Safety depends on correct transcripts.** The crisis classifier reads the STT output; wrong-language transcription degrades it. See [Safety](safety.md).

## Related docs

- [Voice output](voice-output.md): Cartesia TTS, voice overrides, speed and emotion
- [Emotion](emotion.md): emotion tags and the audio emotion layer
- [Agent runtime](agent-runtime.md): session construction in `agent.py`
- [Frontend](frontend.md): language picker and participant attributes
- [Configuration](configuration.md)
- [Safety](safety.md)
