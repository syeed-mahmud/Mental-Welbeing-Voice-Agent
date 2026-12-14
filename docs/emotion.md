# Emotion detection (vocal emotion layer)

The emotion layer listens to the caller's microphone audio in the background, detects audible emotional events (currently crying and laughter), and uses the result to shape the next reply: it adds a short guidance message to the LLM turn context and nudges the Cartesia TTS volume and emotion. It is off by default (`EMOTION_AWARE`), runs entirely off the reply critical path, and fails open: any missing model, import error or inference failure leaves the call running exactly as it would without the layer.

Code lives in `voice support/src/agents/emotion/`. The model files live in `voice support/models/ser/`.

## Overview

The layer has three decoupled parts:

| Layer | Module | Job |
|---|---|---|
| Detection | `provider.py` (`EmotionProvider`, `SedProvider`) | Turn a mono float32 PCM window into an `EmotionState` (raw label scores). |
| Scheduling | `analyzer.py` (`EmotionAnalyzer`) | Hold a rolling audio buffer, run inference in a background thread, apply a circuit breaker, expose the latest reading instantly. |
| Policy | `policy.py` (`family_for_label`, `EmotionSmoother`, `FAMILIES`, `build_llm_hint`) | Map raw labels to a small set of response families, smooth across readings with a comfort bias, produce the LLM hint and TTS settings. |
| Glue | `integration.py` (`emotion_enabled`, `load_provider`, `build_analyzer`, `start_emotion`, `EmotionAwareMixin`) | Feature flag, worker prewarm, audio subscription, per-turn hook on agents. |

`types.py` holds `EmotionState`. It deliberately imports nothing from LiveKit, numpy or onnxruntime so `config.userdata` can reference it without an import cycle.

Despite the directory name `models/ser/` ("speech emotion recognition") and several comments that mention a wav2vec2 SER model and a 16 kHz rate, the only provider in the code today is `SedProvider`, a sound-event-detection model. It detects audible events, not emotional tone of normal speech.

## Key modules

### Model files (`voice support/models/ser/`)

| File | Size | Loaded by | Notes |
|---|---|---|---|
| `sed_backbone.onnx` | ~25 MB | `SedProvider._load` via `onnxruntime.InferenceSession(..., providers=["CPUExecutionProvider"])` | CNN-GRU backbone of the cnn8rnn AudioSet SED model, exported without the STFT front end. Input `dbmel` shape `[b, 64, t]`; output `clipwise` shape `[b, 447]` (clip-level event probabilities). |
| `sed_melfb.npy` | ~128 KB | `SedProvider._load` via `np.load(...).astype(np.float32)` | Mel filterbank, shape `(64, 513)`. |

Input/output names and shapes above were read from the ONNX session metadata, not from code. The code only uses `get_inputs()[0].name` and `run(None, ...)[0]`.

Path resolution (`SedProvider.__init__`, `SedProvider._resolve`):

1. Model path: constructor argument, else `EMOTION_MODEL_PATH`.
2. Filterbank path: constructor argument, else `EMOTION_MEL_FB`, else `sed_melfb.npy` in the same directory as the model.
3. For env-derived paths only: if the configured path does not exist, fall back to the checked-in copy at `voice support/models/ser/<filename>` (logged at INFO). This lets the container path in `.env.example` (`/app/models/ser/...`) also work on a laptop.
4. An explicit constructor path is used as given, with no fallback. Tests rely on a bogus explicit path producing `ready=False`.

The Dockerfile copies the whole `voice support/` directory (`COPY . .`), so the model files ship in the image at `/app/models/ser/`. `onnxruntime` and `numpy` are not listed in `requirements.txt` directly; they arrive as dependencies of `livekit-plugins-turn-detector` / `livekit-plugins-silero` and `livekit-agents`.

### Provider (`provider.py`)

`EmotionProvider` is the abstract seam. Contract:

- `sample_rate` attribute: the rate the provider expects. The audio subscription asks LiveKit to resample to this rate.
- `infer(pcm_mono) -> EmotionState`: must never raise; return a neutral `EmotionState()` on failure.
- `ready` property: default `False`.

`SedProvider` implementation:

- Sample rate 32000 Hz (`_SED_SR`).
- Mel front end in numpy (`SedProvider._mel_db`), matched to the model's torchaudio `MelSpectrogram` + `AmplitudeToDB` (the code comment states it was validated to 0.0001 dB against torch):
  - reflect-pad by `n_fft // 2` (512 samples),
  - frames of 1024 samples, hop 320 (10 ms at 32 kHz), periodic Hann window,
  - `np.fft.rfft` power spectrum (513 bins) multiplied by the 64x513 filterbank,
  - `10 * log10(max(mel, 1e-10))`, then clamp to `max - 80 dB`,
  - returns shape `(1, 64, n_frames)`, or `None` if the padded input is shorter than 1024 samples.
- ONNX session: `intra_op_num_threads = threads` (default 2), `inter_op_num_threads = 1`, CPU provider only.
- Label grouping (`_SED_GROUPS`): the score for each label is the max of the clip-wise probabilities at fixed AudioSet indices. Indices are revision-specific (comment: verified against revision `2b0f297`).

| Label | AudioSet indices | Events (from code comment) |
|---|---|---|
| `crying` | 119, 410, 420, 16 | Crying/sobbing, Wail/moan, Whimper, Baby cry |
| `laughter` | 229, 179, 89, 29, 17 | Laughter, Giggle, Chuckle, Belly laugh, Baby laughter |

`sigh` (index 325) was removed because it fired at about 0.2 to 0.25 on ordinary speech. `LABEL_TO_FAMILY` still maps `sigh`, but the provider never emits it.

The returned `EmotionState` has `raw_scores` with exactly the two keys above, `top_label` = the higher one, `confidence` = its score. `valence` and `arousal` are always `None` for this provider.

### Analyzer (`analyzer.py`)

`EmotionAnalyzer(provider, sample_rate=16000, window_s=4.0, confidence_floor=0.5, max_latency_s=1.0, breaker_threshold=3, smoother=None)`.

`build_analyzer` constructs it with `sample_rate=provider.sample_rate` (32000 for SED) and `confidence_floor` from `EMOTION_CONFIDENCE_FLOOR` (default 0.2), leaving the other defaults. So in production the window is 4 s = 128,000 samples.

- `feed_frame(samples)`: writes into a pre-allocated float32 ring buffer of `window` samples. No per-frame allocation. A frame longer than the window replaces the whole buffer. Errors are logged at DEBUG and dropped.
- `maybe_schedule(min_interval_s=1.5)`: starts one background analysis if at least 1.5 s passed since the last start and none is in flight (single flight). No-op if tripped or no audio yet.
- `_analyze_once`: requires at least 0.5 s of audio (`sample_rate // 2` samples). Copies the ring in chronological order, runs `provider.infer` in `asyncio.to_thread`, times it, then updates `_last_state` and the smoothed `_style`.
- Circuit breaker (`_strike`): an inference slower than `max_latency_s` (1.0 s) or an exception counts as a strike. A fast, successful run resets strikes to 0. At `breaker_threshold` (3) consecutive strikes the analyzer trips: style is forced to neutral, `feed_frame` and `maybe_schedule` become no-ops for the rest of the session.
- Reads are instant: `current_style()` (neutral when tripped), `current_state()`, `tripped`.
- Extra attributes set by other code: `last_applied_family` (last family pushed to TTS, initialised to `"neutral"`) and `manual_override` (set by `set_voice_tone`, read with `getattr(..., False)`).

### Policy (`policy.py`)

**Label to family.** `family_for_label(label)` lowercases and strips the label and looks it up in `LABEL_TO_FAMILY`. Unknown labels map to `neutral`. The table covers SED labels (`crying` to `comfort`, `laughter` to `warm`, `sigh` to `grounding`) plus vocabulary from categorical and richer SER models (sad, anger, fear, confusion, shame, tired and synonyms) so that a future provider needs no policy change.

**Positive gate.** If the family is `warm` and `EMOTION_ALLOW_POSITIVE` is not `1`/`true`/`yes`, the result is `neutral`. Rationale in the code: SER misreads distress as happiness often enough that sounding cheerful at a crying caller is the worse error. With the default setting, laughter never changes the voice.

**Families.** Each `ResponseStyle` carries an LLM hint, an absolute speed, an absolute volume and an optional Cartesia emotion string.

| Family | Triggered by (SED) | Speed | Volume | Cartesia emotion | LLM hint (abridged) |
|---|---|---|---|---|---|
| `neutral` | default | 1.0 (fallback only, see below) | 1.0 | `content` | none |
| `comfort` | `crying` | 1.0 | 0.9 | `sad` | tearful or in distress; slow down, validate first |
| `grounding` | (`sigh`, not emitted) | 1.0 | 1.0 | `calm` | anxious or fearful; calm, short, one thing at a time |
| `deescalate` | none | 1.0 | 0.95 | `calm` | frustrated or angry; non-defensive, acknowledge |
| `clarify` | none | 1.0 | 1.0 | `content` | confused; simplify, check understanding |
| `reassure` | none | 1.0 | 0.9 | `content` | ashamed or guilty; normalise, no judgment |
| `reengage` | none | 1.0 | 1.0 | `content` | tired or flat; gently re-engage |
| `warm` | `laughter`, only with `EMOTION_ALLOW_POSITIVE=1` | 1.0 | 1.0 | `happy` | lighter or positive; warm up a touch |

All family speeds are 1.0 in the current tree, so in practice the layer changes volume and emotion, not pace. The module docstring still describes speed as "anchored to the agent's 0.85 baseline"; that is out of date (all agents are created at speed 1.0, see [Voice output](voice-output.md)).

With the SED provider only `neutral`, `comfort` and (when allowed) `warm` are reachable.

**Smoothing.** `EmotionSmoother(decay=0.6, floor=0.35)` keeps a decayed score per family:

1. If the reading's confidence is below the analyzer's confidence floor (0.2 by default), the incoming family is neutral with weight 0.
2. Every stored score is multiplied by the decay. Sticky families (`comfort`, `grounding`, `reassure`) use `0.6 * 1.15 = 0.69`; others use 0.6. The multiplier is capped at 0.95. Scores under 0.001 are dropped.
3. A non-neutral incoming family adds its confidence to its score.
4. The family with the highest score wins if that score is at least 0.35; otherwise the result is neutral.

Effect: a single reading at confidence 0.3 does not change the voice (0.3 < 0.35); sustained crying does; one positive blip after sustained crying does not snap the voice to warm.

**Hint.** `build_llm_hint(style, state)` returns `""` for neutral, otherwise:

```
[Voice emotion — <family hint> (voice signal: crying 0.62, laughter 0.01)]
```

The top-3 raw scores are included so the LLM can see the underlying signal.

## Flow

```
prewarm (per worker process)
  load_provider() -> SedProvider  ->  proc.userdata["emotion_provider"]

voice_support() (per call), after session.start(...)
  start_emotion(session, ctx, participant)
    build_analyzer(shared provider)
    rtc.AudioStream.from_participant(mic, sample_rate=32000, mono)
    _feed_loop task:  frame -> int16 to float32 -> analyzer.feed_frame()
                                                -> analyzer.maybe_schedule()
    session._emotion_analyzer = analyzer
    ctx.add_shutdown_callback(cancel feed task, analyzer.aclose())

  background thread (every >= 1.5 s, single flight)
    SedProvider.infer(last 4 s) -> EmotionState -> EmotionSmoother -> ResponseStyle

each user turn (EmotionAwareMixin.on_user_turn_completed)
  maybe_schedule()
  style = current_style()                 # instant, no inference
  if style != neutral: add developer message with build_llm_hint(...)
  if family changed since last applied:   update effective TTS speed/volume/emotion
  super().on_user_turn_completed(...)

LLM reply -> VoiceTagMixin.tts_node may override the TTS emotion per reply
```

Wiring points in `voice support/src/agent.py`:

- `prewarm` calls `agents.emotion.load_provider()` and stores the result in `proc.userdata["emotion_provider"]` so the model is loaded once per worker process.
- `voice_support` calls `start_emotion(session, ctx, participant)` immediately after `session.start(...)`.

`start_emotion` falls back to building a fresh provider when prewarm did not run (for example in tests). `_frame_to_float32` converts int16 PCM to float32 in [-1, 1) and averages channels if more than one arrives.

## Integration into the agent turn

`EmotionAwareMixin` is mixed into `TherapistAgent`, `MindfulnessCoach` and `PsychologistAgent`. `CrisisAgent` does not include it: no emotion hint is injected and the emotion layer never retunes the crisis TTS. The analyzer keeps running during a crisis segment (the feed loop schedules analyses on its own), and `VoiceTagMixin` on the crisis agent still reads it.

Mixin order on the three agents is `VoiceTagMixin, LanguageAwareMixin, EmotionAwareMixin, CrisisGuardMixin, Agent`. `EmotionAwareMixin.on_user_turn_completed` always calls `super()`, even when its own logic raises.

Per turn, when a non-tripped analyzer is attached to the session:

1. **LLM hint.** If the current family is not neutral, a `developer` role message with the hint is added to `turn_ctx`, on every such turn.
2. **TTS retune, only on family change.** The TTS is updated only when `style.family != analyzer.last_applied_family`, to avoid calling `update_options` every turn.
   - The target is `tools._effective_tts(session)`: the agent's own TTS if it has one, else the session TTS. Mindfulness, Psychologist and Crisis create their own `cartesia.TTS`; only the Therapist uses the session TTS.
   - Non-neutral: `update_options(speed=style.speed, volume=style.volume, emotion=style.cartesia_emotion)`.
   - Neutral: speed and volume are restored from `tools.voice_baseline(tts)` (the values the TTS was created with, captured on first call) instead of the family's fallback 1.0. Emotion is set to `content`.
3. **Manual tone interplay.** If `set_voice_tone` set `analyzer.manual_override = True`, a change back to neutral is not applied (the manual tone stays). A change to a non-neutral family is applied and clears `manual_override`.

## How it interacts with voice tags

The LLM also picks a per-reply emotion tag (see [Voice output](voice-output.md)). Order within one turn: the emotion mixin runs in `on_user_turn_completed` before the LLM is called, and `VoiceTagMixin.tts_node` runs as the reply is synthesised. So a valid tag normally wins for that reply. Exceptions, all in `VoiceTagMixin._apply_voice_tag`:

- If the detected family is `comfort`, `grounding` or `reassure` and the tag is in the uplift group (`happy`, `enthusiastic`, `excited`, `proud`, `confident`, `determined`, `trust`), the tag is dropped and the detection layer's emotion stays.
- If the reply has no usable tag and the detected family is not neutral, the detection layer's emotion stays. If the detected family is neutral, the role baseline emotion is restored.

## Signals produced

| Signal | Where | Consumer |
|---|---|---|
| `EmotionState` (`raw_scores`, `top_label`, `confidence`) | `analyzer.current_state()` | `build_llm_hint` (top-3 scores) |
| `ResponseStyle` (family, hint, speed, volume, emotion) | `analyzer.current_style()` | `EmotionAwareMixin`, `VoiceTagMixin._apply_voice_tag` (family only) |
| `[Voice emotion — ...]` developer message | turn context | LLM, current turn only |
| `update_options(speed, volume, emotion)` | effective Cartesia TTS | speech output until the next change |

Nothing from this layer is persisted to Supabase. Open question: whether any of these signals are surfaced in logs or metrics beyond the INFO/WARNING lines shown below.

## Performance

- Inference runs in a worker thread (`asyncio.to_thread`) at most once per 1.5 s, on the last 4 s of audio. Reading the style on a turn does no inference.
- The module docstring quotes about 250 ms per inference. A local offline measurement during the writing of this doc (4 s of noise, 2 threads, CPU) gave about 110 ms. Treat both as rough; the breaker threshold is 1.0 s.
- The ring buffer avoids per-frame allocation; one ordered copy is made per analysis.
- The provider (ONNX session plus filterbank) is loaded once per worker process in `prewarm`, not per call.
- When `EMOTION_AWARE` is off, `load_provider`, `build_analyzer` and `start_emotion` return `None` immediately and no audio stream is opened.

## Failure behaviour

| Failure | Behaviour | Log |
|---|---|---|
| `EMOTION_AWARE` unset/0 | Layer fully inert. | none |
| Model or filterbank file missing | `SedProvider.ready = False`; `infer` returns neutral. Analyzer still runs, always neutral. | WARNING `SED model/filterbank not found ... provider disabled`, plus WARNING from `load_provider` |
| `onnxruntime`/`numpy` import or session creation fails | Same as missing model. | WARNING `failed to load SED model` |
| Exception inside `infer` | Returns neutral `EmotionState()` (does not count as a strike, because the provider swallows it). | WARNING `SED inference failed` |
| Exception in the analyzer around inference | Strike. | WARNING `emotion analyzer strike n/3` |
| Inference slower than 1.0 s | Strike (the reading is still applied). | same |
| 3 consecutive strikes | Breaker trips; neutral for the rest of the session. | WARNING `circuit breaker TRIPPED` |
| Audio stream setup fails (rtc API mismatch, no mic track) | `start_emotion` returns `None`; session runs neutral. | WARNING `emotion layer failed to start` |
| Audio stream errors mid-call | Feed loop exits; last style persists, no new readings. | WARNING `emotion audio feed stopped` |
| Error in the turn hook | Skipped; `super().on_user_turn_completed` still runs. | DEBUG `emotion turn hook skipped` |

## Configuration

| Env var | Default in code | Read by | Effect |
|---|---|---|---|
| `EMOTION_AWARE` | `0` | `integration.emotion_enabled` | Master switch. `1`/`true`/`yes` enables. |
| `EMOTION_MODEL_PATH` | `""` (repo fallback applies) | `SedProvider.__init__` | ONNX backbone path. `.env.example` sets `/app/models/ser/sed_backbone.onnx`. |
| `EMOTION_MEL_FB` | `""` (model dir, then repo fallback) | `SedProvider.__init__` | Filterbank path. `.env.example` sets `/app/models/ser/sed_melfb.npy`. |
| `EMOTION_CONFIDENCE_FLOOR` | `0.2` (invalid values fall back to 0.2) | `integration.build_analyzer` | Minimum per-reading confidence before a reading counts. |
| `EMOTION_ALLOW_POSITIVE` | `0` | `policy._allow_positive` | Allows the `warm` family (laughter). |

Constants (code only, no env var):

| Constant | Value | Location |
|---|---|---|
| Analysis window | 4.0 s | `EmotionAnalyzer.__init__` `window_s` |
| Minimum audio before analysing | 0.5 s | `EmotionAnalyzer._analyze_once` |
| Minimum interval between analyses | 1.5 s | `EmotionAnalyzer.maybe_schedule` |
| Slow-inference threshold | 1.0 s | `EmotionAnalyzer.__init__` `max_latency_s` |
| Breaker threshold | 3 strikes | `EmotionAnalyzer.__init__` |
| Smoother decay / floor | 0.6 / 0.35 | `EmotionSmoother.__init__` |
| Sticky decay multiplier | 1.15 (cap 0.95) | `EmotionSmoother.update` |
| ONNX threads | intra 2, inter 1 | `SedProvider.__init__`, `_load` |

## Extension points

### How to add or swap a provider

1. Subclass `EmotionProvider` in `provider.py`. Set `sample_rate`, implement `ready`, and implement `infer` so it never raises.
2. Emit labels that exist in `LABEL_TO_FAMILY` (`policy.py`), or add mappings there. Unknown labels become neutral silently.
3. Return the new class from `integration._new_provider()`. `load_provider` and `build_analyzer` pick it up.
4. Revisit `EMOTION_CONFIDENCE_FLOOR`: the SED default of 0.2 reflects low SED event probabilities; `.env.example` suggests 0.5 for an SER model.
5. Add tests in `voice support/tests/test_emotion.py` alongside `test_sed_provider_*`.

### How to change what a family does

Edit `FAMILIES` in `policy.py`. Speed and volume are absolute Cartesia values (speed range 0.6 to 1.5 per the comment in `config/models.py`). `cartesia_emotion` must be one of the Cartesia emotion strings in `voice_tags.CARTESIA_EMOTIONS`; Cartesia does not validate the value (see [Voice output](voice-output.md)), so a typo silently does nothing.

### How to make another agent emotion-aware

Add `EmotionAwareMixin` to the agent's bases, after `VoiceTagMixin` and `LanguageAwareMixin` and before `Agent`, matching the existing agents.

## Gotchas and invariants

- `infer` must never raise. The analyzer only counts strikes for exceptions that escape the provider, so a provider that swallows errors and returns neutral will never trip the breaker on errors, only on slowness.
- `voice_baseline(tts)` must be called before the first `update_options(speed=..., volume=...)` on a TTS instance, or the "baseline" captured is the modified value. `EmotionAwareMixin` and `set_voice_tone` both do this.
- `last_applied_family` is stored on the analyzer, not on the TTS. After a handoff the new agent has a fresh TTS instance, but if the detected family has not changed, the mixin will not retune the new TTS until the family changes. Open question: whether this is intended.
- Returning to neutral sets the Cartesia emotion to `content` for every agent, including Mindfulness whose baseline is `calm`. The next reply's voice tag (or the role baseline restored by `VoiceTagMixin`) then sets it again.
- Do not import `pathlib` in `emotion/provider.py`: the package's own `types.py` shadows the stdlib `types` module in that context (comment in `SedProvider`).
- AudioSet indices in `_SED_GROUPS` are tied to the exported model revision. Re-exporting the model requires re-checking them.
- The audio stream is subscribed with `rtc.TrackSource.SOURCE_MICROPHONE`; the comment in `start_emotion` notes this path needs a live deploy to confirm against the installed rtc API.

## Tests

`voice support/tests/test_emotion.py` covers label mapping and the positive gate, hint text, smoother behaviour, `SedProvider` fail-open and (when the model files are present) a real inference, ring-buffer ordering and capping, single-flight scheduling, both breaker paths, the flag, the mixin's hint/TTS behaviour, neutral restoring the agent's own speed, and `voice_baseline` capture. All run offline.

## Related docs

- [Voice output](voice-output.md): TTS stack, voice tags, `set_voice_tone`.
- [Tools](tools.md): `set_voice_tone`, `_effective_tts`, `voice_baseline`.
- [Agent runtime](agent-runtime.md): session construction and prewarm.
- [Agents](agents.md): mixin composition per agent.
- [Configuration](configuration.md): full env var list.
- [Testing](testing.md).
