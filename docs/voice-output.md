# Voice output (TTS, voices and emotion tags)

This doc covers how Kensho produces speech: the Cartesia TTS configuration, which voice and speed each agent uses, how the LLM picks an emotion for each reply through a leading `[tag]`, how those tags are validated, applied and stripped, and how to change a voice. The automatic, audio-driven emotion layer is covered in [Emotion detection](emotion.md); this doc covers where the two meet.

## Overview

- TTS provider: Cartesia, through `livekit.plugins.cartesia.TTS` (plugin version comes from `livekit-agents[...,cartesia]==1.5.6` in `voice support/requirements.txt`).
- Model: `TTS_PROVIDER_MODEL = "sonic-3.6"` in `voice support/src/config/models.py`.
- Four agents, each with its own default voice. The Therapist uses the session-level TTS; Crisis, Mindfulness and Psychologist each construct their own `cartesia.TTS` in `__init__`.
- Per-user voice overrides come from `profiles.voice_preferences` and are applied on each agent's `on_enter`.
- Emotion is controlled from three places: the per-reply LLM tag (`voice_tags.py`), the `set_voice_tone` tool (`tools.py`), and the optional detection layer (`emotion/integration.py`). All three call `update_options` on the same effective TTS instance.
- In `LLM_PROVIDER=openai_realtime` mode none of the Cartesia setup applies (see Realtime mode below).

## Key modules

| Path | Role |
|---|---|
| `voice support/src/config/models.py` | `TTS_PROVIDER_MODEL`, default voice IDs `TTS_VOICE_*`, back-compat aliases `TTS_MODEL_NAME`, `TTS_MODEL`. |
| `voice support/src/agent.py` (`voice_support`) | Builds the session-level `cartesia.TTS` (used by the Therapist) and room output options. |
| `voice support/src/agents/{crisis,mindfulness,psychologist}.py` | Agent-level `cartesia.TTS` instances. |
| `voice support/src/agents/voice_tags.py` | Emotion vocabulary, per-role allowlists, tag parsing, `VoiceTagMixin` (`tts_node`, `transcription_node`), `emotion_tag_prompt`, `strip_emotion_tag`. |
| `voice support/src/agents/tools.py` | `_effective_tts`, `apply_voice_override`, `voice_baseline`, `set_voice_tone`, language helpers that set TTS language. |
| `voice support/src/agents/hydration.py` | Copies `profile.voice_preferences` into `userdata.voice_overrides`. |
| `voice support/src/agents/persistence.py`, `voice support/src/workflows/handoff.py` | Call `strip_emotion_tag` on stored text and handoff summaries. |
| `frontend/src/lib/profile.ts` (`AGENT_VOICES`) | Curated voice list per role shown in the web app's profile page. |

## TTS configuration

Every Cartesia TTS in the code is created with the same options apart from voice and emotion:

| Option | Value | Why (from code comments) |
|---|---|---|
| `model` | `TTS_PROVIDER_MODEL` (`sonic-3.6`) | Floating alias to the latest stable 3.6 snapshot. A dated snapshot such as `sonic-3.6-2026-08-27` can be set to pin. Do not use `sonic-preview`. |
| `language` | `"en"` at construction | Changed at runtime by the language layer (`apply_session_language`, `switch_language`, `apply_pending_stt_language` call `update_options(language=...)`). |
| `speed` | `1.0` | All agents currently run at 1.0. |
| `emotion` | `["content"]` or `["calm"]` | Sonic-3 vocabulary. The older `"positivity:low"` style is Sonic-1/2 and is ignored by Sonic-3. |
| `word_timestamps` | `False` | Cartesia word timestamps only cover en/de/es/fr; leaving them on broke transcription sync for multilingual output. |

`agent.py` also passes `text_output=room_io.TextOutputOptions(sync_transcription=False)` to `session.start`, for the same reason (the aligned-transcript synchroniser crashed with Sonic-3 plus Bangla).

The emotion option is passed as a list. The installed plugin (`livekit/plugins/cartesia/tts.py`, `_to_cartesia_options`) wraps a string in a list and, for Sonic-3 models, sends only the first element as `generation_config.emotion`. Speed and volume are sent as `generation_config.speed` / `generation_config.volume`. Per the comment in `config/models.py`, the Sonic-3.6 speed range is 0.6 to 1.5.

`config/models.py` notes that Sonic-3.6 also accepts a `locale` field, but it is mutually exclusive with `language` and the plugin sends `language`, so `locale` is unavailable without a plugin change.

## Per-agent voices and speeds

| Agent | TTS instance | Default voice constant | Voice ID | Voice (from comment) | Speed | Construction emotion | `voice_role` | Role baseline emotion |
|---|---|---|---|---|---|---|---|---|
| Therapist | session-level, `agent.py` | `TTS_VOICE_THERAPIST` | `2ba861ea-7cdc-43d1-8608-4045b5a41de5` | Rubel (Bangla, male) | 1.0 | `content` | `therapist` | `content` |
| Crisis | agent-level, `CrisisAgent.__init__` | `TTS_VOICE_CRISIS` | `2ba861ea-7cdc-43d1-8608-4045b5a41de5` | Rubel (same as Therapist, so the handoff sounds like the same person) | 1.0 | `calm` | `crisis` | `calm` |
| Mindfulness | agent-level, `MindfulnessCoach.__init__` | `TTS_VOICE_MINDFULNESS` | `48b9e1de-e2fa-4914-8b32-31c437813548` | Ananya (Bangla, female) | 1.0 | `calm` | `mindfulness` | `calm` |
| Psychologist | agent-level, `PsychologistAgent.__init__` | `TTS_VOICE_PSYCHOLOGIST` | `ddf9ec71-3337-4a8a-a318-9a42f72433e2` | Rupam (Bangla, male) | 1.0 | `content` | `psychologist` | `content` |

`config/models.py` keeps the previous English defaults in a comment (Jacqueline, Daniel, Skylar, Gemma) for reference.

Because Crisis, Mindfulness and Psychologist own their TTS, `session.tts.update_options(...)` has no effect on their speech. All runtime changes go through `tools._effective_tts(session)`, which returns `session.current_agent.tts` when it is set and falls back to `session.tts`.

A handoff creates a fresh agent and therefore a fresh TTS instance at its construction defaults. Each agent's `on_enter` re-applies state in this order: `publish_agent_identity`, `apply_voice_override(session, role)`, `apply_session_language(session)`. Emotion is not carried across; the new agent starts at its construction emotion until a tag or the detection layer changes it.

## Per-user voice overrides

1. The web app's profile page (`frontend/src/pages/ProfilePage.tsx`) writes `profiles.voice_preferences`, a JSON object keyed by role (`therapist`, `crisis`, `mindfulness`, `psychologist`) with a Cartesia voice ID or `null`. Choices come from `AGENT_VOICES` in `frontend/src/lib/profile.ts`. The `authenticated` role has column-level `update` on `voice_preferences` (`supabase/migrations/20261023000000_lock_down_client_access.sql`).
2. At session start `agents/hydration.py` copies non-empty string values into `userdata.voice_overrides` (`config/userdata.py`).
3. `apply_voice_override(session, role)` in each agent's `on_enter` calls `update_options(voice=override)` on the effective TTS. A failure is logged at WARNING and the default voice stays.

The backend does not validate that an override ID is a real Cartesia voice.

## Emotion tags (`voice_tags.py`)

### Why tags exist

The LLM chooses how its own voice should sound for each reply. Cartesia Sonic-3 accepts a single emotion string in `generation_config.emotion`. Per the module docstring (verified against the live API by the authors): an array is rejected with HTTP 400, casing is ignored, and unknown values are not validated (`"banana"` returns 200 and does nothing). So the allowlist in this module is the only control over which emotions reach the TTS.

### Format

The LLM is instructed to start every spoken reply with exactly one lowercase English tag:

```
[sympathetic] That sounds exhausting.
```

The instruction block is generated by `emotion_tag_prompt(role)` from the role's allowlist and appended to each agent's instructions (`TherapistAgent`, `CrisisAgent`, `MindfulnessCoach`, `PsychologistAgent`). It tells the model: one tag, first, always in English even when speaking another language, chosen for how the agent should sound rather than how the caller feels, change it only when the register shifts, use the baseline when unsure, and prefer the tag over `set_voice_tone` for single replies.

### Vocabulary and allowlists

`CARTESIA_EMOTIONS` is the full 59-value Sonic-3 vocabulary (mirrors `livekit.plugins.cartesia.models.TTSVoiceEmotion`). Tags are grouped by how the agent should sound:

| Group | Tags | Prompt guidance |
|---|---|---|
| Steady | neutral, calm, peaceful, serene, content | default register |
| Empathic | sympathetic, affectionate, grateful, apologetic | meeting their pain directly |
| Moved | sad, melancholic, wistful, nostalgic | genuinely moved, or sitting with loss |
| Reflective | curious, contemplative, hesitant | wondering aloud, thinking with them |
| Uplift | happy, enthusiastic, excited, proud, confident, determined, trust | only over something good they named first |

`ROLE_EMOTIONS`:

| Role | Allowed tags |
|---|---|
| `therapist` | all five groups (23 tags) |
| `mindfulness` | Steady + sympathetic, affectionate, grateful, contemplative, curious |
| `psychologist` | Steady + sympathetic, apologetic, grateful + Reflective + confident, determined |
| `crisis` | neutral, calm, peaceful, serene, content, sympathetic |

Emotions in no group (angry, sarcastic, flirtatious, panicked, scared, joking/comedic, euphoric, contempt and the rest) are unreachable for every role.

### Parsing and application (`VoiceTagMixin.tts_node`)

1. Buffer streamed LLM text only until it is clear whether a tag is present: whitespace-only so far keeps buffering; first non-space char not `[` means untagged; a `]` means parse with `split_leading_tag`; more than 40 chars (`_MAX_TAG_CHARS`) without `]` means treat as prose.
2. `_apply_voice_tag(tag)` runs before delegating to the default `tts_node`. This order matters: the plugin's `SynthesizeStream` copies the TTS options when it is constructed, and the default `tts_node` opens the stream before reading the first text chunk, so applying the emotion later would land one reply late.
3. The remaining text (tag removed) is forwarded to the default `tts_node`.

`_apply_voice_tag` logic:

| Condition | Result |
|---|---|
| `VOICE_EMOTION_TAGS` is off | Nothing applied (stripping still happens). |
| Tag on the role's allowlist, not uplift | `update_options(emotion=tag)` on the effective TTS. |
| Tag is uplift and the detection layer's family is `comfort`, `grounding` or `reassure` | Dropped; the detection layer's emotion stays. |
| No tag, or tag not allowed for the role (logged at INFO), and detected family is neutral or the layer is off | Role baseline restored (`ROLE_BASELINE`), so a previous reply's emotion does not linger. |
| No usable tag and detected family is not neutral | Nothing applied; the detection layer owns the voice. |
| Any exception | Logged at DEBUG; reply speaks with whatever emotion is current. |

### Stripping

Stripping is unconditional; applying is not. Any leading `[token]` of 1 to 32 non-bracket, non-newline characters (`_LEADING_TAG_RE`) is removed from speech, even if it is not a real emotion, so a hallucinated `[gently]` is never read aloud.

| Path | Function | Rule |
|---|---|---|
| Audio | `VoiceTagMixin.tts_node` | Any leading bracketed token, buffered as above. |
| Transcript sent to the frontend | `VoiceTagMixin.transcription_node` | Same rule and buffering. Never drops a partial delta (a previous version leaked residue such as `ympathetic] Thank you`). If the stream ends while still undecided, the buffer is emitted as-is. The first emitted segment may lose `TimedString` timing; word timestamps are disabled anyway. |
| Persistence (`messages` table, case formulation, episodic recall) | `strip_emotion_tag` in `agents/persistence.py` | Conservative: strips only when the token is one of the 59 `CARTESIA_EMOTIONS`, so genuine bracketed prose is kept. |
| Handoff summaries | `strip_emotion_tag` in `workflows/handoff.py` | Same conservative rule. |

Tags are never transformed into another form (for example SSML); they are either applied as the Cartesia emotion string or discarded.

### Provider support

| Output path | Tag behaviour |
|---|---|
| Cartesia Sonic-3.x (`sonic-3.6`) via the LiveKit plugin | Supported. Applied through `generation_config.emotion` (single string, first list element). Speed/volume via `generation_config`. |
| OpenAI realtime (`LLM_PROVIDER=openai_realtime`) | No Cartesia TTS is configured. Open question: the realtime model produces audio itself, so `tts_node` is likely not on the audio path and the prompt still asks for a leading tag; whether the tag is then spoken aloud has not been verified. |

No other TTS provider is wired in the current tree.

## `set_voice_tone` tool

`set_voice_tone(tone)` (in `tools.py`, held by Therapist, Mindfulness and Psychologist; not Crisis) sets a sustained tone:

| Tone | Cartesia emotion | Speed |
|---|---|---|
| `calm` | `calm` | 1.0 |
| `gentle` | `sad` | 1.0 |
| `warm` | `content` | 1.0 |
| `bright` | `happy` | 1.0 |

It calls `voice_baseline(tts)` first, then `update_options(emotion=..., speed=...)`, and sets `analyzer.manual_override = True` so the detection layer does not reset it on a neutral turn. A tag on the next reply still overrides its emotion for that reply, and a reply with no tag restores the role baseline (when detection is neutral). See [Tools](tools.md).

## Realtime mode

When `LLM_PROVIDER=openai_realtime` (`config.models.is_realtime_llm`), `agent.py` does not set `stt` or `tts` on the session; the realtime model voice comes from `REALTIME_VOICE` (default `coral`) in `build_llm`. Open question: Crisis, Mindfulness and Psychologist still pass their own `cartesia.TTS` to `Agent.__init__` in this mode; how LiveKit treats an agent-level TTS alongside a realtime model has not been checked here.

## Configuration

| Name | Kind | Default | Location |
|---|---|---|---|
| `CARTESIA_API_KEY` | env | none | read by the Cartesia plugin |
| `VOICE_EMOTION_TAGS` | env | `1` | `voice_tags._enabled`; `0` stops applying tags, stripping continues |
| `REALTIME_VOICE` | env | `coral` | `config/models.py` `build_llm`, realtime mode only |
| `TTS_PROVIDER_MODEL` | constant | `sonic-3.6` | `config/models.py` |
| `TTS_VOICE_THERAPIST` / `_CRISIS` / `_MINDFULNESS` / `_PSYCHOLOGIST` | constant | see table above | `config/models.py` |
| `TTS_MODEL_NAME`, `TTS_MODEL` | constant | `cartesia/sonic-3.6`, `cartesia/sonic-3.6:<therapist voice>` | back-compat aliases used by tests and older code |
| `ROLE_EMOTIONS`, `ROLE_BASELINE` | constant | see tables above | `voice_tags.py` |
| `_MAX_TAG_CHARS` | constant | 40 | `voice_tags.py` |

## How to change a voice

**Default voice for an agent.** Edit the matching `TTS_VOICE_*` constant in `voice support/src/config/models.py`. If the voice should also be selectable in the web app, add it to that role's list in `AGENT_VOICES` in `frontend/src/lib/profile.ts` (the comment in `config/models.py` says the same IDs are offered there). Check the voice supports the languages you need; the current defaults are Bangla voices because Bangla is the primary audience.

**For one user.** Set `profiles.voice_preferences` for that user, for example `{"therapist": "<voice-id>"}`, through the profile page or directly in Supabase. It takes effect on the next agent `on_enter`.

**Speed or construction emotion.** Edit `speed=` / `emotion=` in the `cartesia.TTS(...)` call: `agent.py` for the Therapist, the agent's `__init__` for the others. If you change the construction emotion, also update `ROLE_BASELINE` in `voice_tags.py` so the untagged-reply fallback matches (the comment on `ROLE_BASELINE` states they should match).

**TTS model.** Edit `TTS_PROVIDER_MODEL`. The plugin's Sonic-3 payload path (`generation_config`) is selected by a `sonic-3` name prefix, so a non-Sonic-3 model would change how emotion, speed and volume are sent.

**Allowed emotions for a role.** Edit `ROLE_EMOTIONS` (and the groups if needed). The prompt text is regenerated from it by `emotion_tag_prompt`, so prompt and enforcement stay in sync. Keep the crisis set narrow.

**A new agent.** Mix in `VoiceTagMixin` first in the bases, set `voice_role`, add a `ROLE_EMOTIONS` and `ROLE_BASELINE` entry, append `emotion_tag_prompt(role)` to its instructions, and call `apply_voice_override(self.session, role)` then `apply_session_language(self.session)` in `on_enter`. Add a display name in `tools._AGENT_DISPLAY_NAMES` for `publish_agent_identity`.

## Gotchas and invariants

- Always change TTS settings through `_effective_tts(session)`. Updating `session.tts` directly is a no-op for the three agents that own their TTS.
- Call `voice_baseline(tts)` before the first speed/volume change on an instance, otherwise "restore to baseline" restores the modified value.
- `VoiceTagMixin` must come before `EmotionAwareMixin` and `Agent` in the bases so its `tts_node` and `transcription_node` wrap the defaults.
- The `voice_baseline` docstring in `tools.py` gives example speeds (Therapist 0.85, Crisis 0.75) that no longer match the code; every agent is created at 1.0.
- Because `sonic-3.6` is a floating alias, a new Cartesia snapshot can change prosody or emotion rendering with no code change.
- Cartesia accepts any emotion string without error. A typo in `FAMILIES`, `_VOICE_TONES` or a construction `emotion=` silently does nothing; compare against `CARTESIA_EMOTIONS`.

## Tests

- `voice support/tests/test_voice_tags.py`: tag stripping on both nodes across every chunk split, no half-tag leakage, bracketed prose left alone, unclosed bracket flushed at end of stream, conservative `strip_emotion_tag`, normalisation.
- `voice support/tests/test_emotion.py`: `voice_baseline` capture and neutral restoring the agent's own speed.

## Related docs

- [Emotion detection](emotion.md)
- [Tools](tools.md)
- [Language](language.md): runtime TTS/STT language switching.
- [Agents](agents.md)
- [Configuration](configuration.md)
- [Frontend](frontend.md): profile page voice picker.
