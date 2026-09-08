"""Speech-emotion providers.

EmotionProvider is the swappable seam: the rest of the system never knows
which model produces the emotion. Swapping providers is a one-class change.

SedProvider (below) is the one in use: a self-hosted AudioSet sound-event
model (cnn8rnn, ~6.4M) that detects audible emotional events — crying,
laughter, sighs — via onnxruntime + a numpy mel front-end (no torch/librosa
at runtime). All failures degrade to a low-confidence neutral state — never
raise into the voice pipeline.
"""

from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod

from .types import EmotionState

logger = logging.getLogger("voice-support.emotion.provider")


class EmotionProvider(ABC):
    """Maps a mono float32 PCM window (at `sample_rate`) to an EmotionState."""

    # Audio sample rate the provider expects; the audio feed resamples to it.
    sample_rate: int = 16000

    @abstractmethod
    def infer(self, pcm_mono: "list[float] | object") -> EmotionState:
        """Run inference. `pcm_mono` is a 1-D float32 numpy array at
        `self.sample_rate`. Must never raise — return a neutral
        EmotionState on any failure."""
        raise NotImplementedError

    @property
    def ready(self) -> bool:  # overridden; default safe
        return False


# AudioSet event indices for the pinned cnn8rnn-audioset-sed model, grouped
# into our emotion labels. Pin the model revision if you re-export — indices
# are revision-specific. (Verified against revision 2b0f297.)
_SED_GROUPS: dict[str, list[int]] = {
    "crying": [119, 410, 420, 16],   # Crying/sobbing, Wail/moan, Whimper, Baby cry
    "laughter": [229, 179, 89, 29, 17],  # Laughter, Giggle, Chuckle, Belly laugh, Baby laughter
    # 'sigh' (325) dropped: it fired ~0.2-0.25 on normal speech (false
    # positives above the floor), which kept turns non-neutral and churned TTS.
}

# Mel front-end params — MUST match the model's torchaudio MelSpectrogram
# (sr 32000, n_fft 1024, hop 320, win 1024, f_min 50, f_max 14000, slaney,
# slaney-norm) + AmplitudeToDB(power). Validated to 0.0001 dB vs torch.
_SED_SR, _SED_NFFT, _SED_HOP, _SED_WIN = 32000, 1024, 320, 1024


class SedProvider(EmotionProvider):
    """Self-hosted AudioSet sound-event-detection model (cnn8rnn, ~6.4M).

    Detects audible emotional events — crying, laughter, sighs — on real
    audio. The ONNX graph is the CNN-GRU backbone (no STFT); the mel
    front-end runs in numpy (a shipped filterbank + numpy FFT), so no
    librosa/torch at runtime. ~15x less memory than the wav2vec2 SER model.
    """

    # Fallback to the checked-in models/ser/ directory when the configured
    # path is missing. EMOTION_MODEL_PATH is normally the CONTAINER path
    # (/app/models/ser/...), which does not exist during local dev — and the
    # provider then silently disabled itself, so EMOTION_AWARE=1 looked
    # enabled while every turn stayed neutral. With this, one .env works both
    # in Docker and on a laptop, and no machine-specific absolute path is
    # needed anywhere.
    #
    # os.path only, deliberately: this package ships its own types.py, and
    # importing pathlib here resolves `types` to that module instead of the
    # stdlib one.
    _REPO_MODEL_DIR = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))),
        "models", "ser",
    )

    @classmethod
    def _resolve(cls, configured: str, filename: str) -> str:
        """Prefer the configured path; fall back to the repo copy if absent."""
        if configured and os.path.exists(configured):
            return configured
        local = os.path.join(cls._REPO_MODEL_DIR, filename)
        if os.path.exists(local):
            if configured:
                logger.info(
                    "EMOTION path %r not found; using repo copy %s", configured, local
                )
            return local
        return configured

    def __init__(self, model_path: str | None = None, mel_fb_path: str | None = None,
                 threads: int = 2) -> None:
        # The repo fallback applies ONLY to env-derived paths. An explicit
        # constructor argument is honored exactly as given and allowed to
        # fail — callers passing a path mean that path, and tests rely on a
        # bogus one yielding ready=False.
        self._model_path = model_path or os.getenv("EMOTION_MODEL_PATH", "")
        if model_path is None:
            self._model_path = self._resolve(self._model_path, "sed_backbone.onnx")

        self._fb_path = mel_fb_path or os.getenv("EMOTION_MEL_FB", "")
        if not self._fb_path and self._model_path:
            self._fb_path = os.path.join(os.path.dirname(self._model_path), "sed_melfb.npy")
        if mel_fb_path is None:
            self._fb_path = self._resolve(self._fb_path, "sed_melfb.npy")
        self._threads = threads
        self.sample_rate = _SED_SR
        self._sess = None
        self._input_name: str | None = None
        self._fb = None
        self._win = None
        self._load()

    def _load(self) -> None:
        if not (self._model_path and os.path.exists(self._model_path)
                and self._fb_path and os.path.exists(self._fb_path)):
            logger.warning("SED model/filterbank not found (%r, %r) — provider disabled",
                           self._model_path, self._fb_path)
            return
        try:
            import numpy as np  # noqa: PLC0415
            import onnxruntime as ort  # noqa: PLC0415

            self._fb = np.load(self._fb_path).astype(np.float32)  # (64, 513)
            self._win = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(_SED_WIN) / _SED_WIN)).astype(np.float32)
            so = ort.SessionOptions()
            so.intra_op_num_threads = self._threads
            so.inter_op_num_threads = 1
            self._sess = ort.InferenceSession(self._model_path, so, providers=["CPUExecutionProvider"])
            self._input_name = self._sess.get_inputs()[0].name
            logger.info("SED ONNX model loaded: %s", self._model_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("failed to load SED model: %s", exc)
            self._sess = None

    @property
    def ready(self) -> bool:
        return self._sess is not None and self._fb is not None

    def _mel_db(self, wav):
        import numpy as np  # noqa: PLC0415

        pad = _SED_NFFT // 2
        x = np.pad(np.asarray(wav, dtype=np.float32).reshape(-1), pad, mode="reflect")
        if len(x) < _SED_NFFT:
            return None
        n = 1 + (len(x) - _SED_NFFT) // _SED_HOP
        idx = np.arange(_SED_NFFT)[None, :] + _SED_HOP * np.arange(n)[:, None]
        frames = x[idx] * self._win
        spec = np.fft.rfft(frames, n=_SED_NFFT, axis=1)
        power = (spec.real ** 2 + spec.imag ** 2).T.astype(np.float32)  # (513, n)
        mel = self._fb @ power  # (64, n)
        db = 10.0 * np.log10(np.maximum(mel, 1e-10))
        db = np.maximum(db, db.max() - 80.0)
        return db.astype(np.float32)[None, :, :]  # (1, 64, n)

    def infer(self, pcm_mono) -> EmotionState:
        if not self.ready:
            return EmotionState()
        try:
            import numpy as np  # noqa: PLC0415

            dbmel = self._mel_db(pcm_mono)
            if dbmel is None:
                return EmotionState()
            clip = np.asarray(self._sess.run(None, {self._input_name: dbmel})[0]).reshape(-1)
            scores = {lbl: float(clip[idxs].max()) for lbl, idxs in _SED_GROUPS.items()}
            top = max(scores, key=scores.get)
            return EmotionState(raw_scores=scores, top_label=top, confidence=scores[top])
        except Exception as exc:  # noqa: BLE001
            logger.warning("SED inference failed: %s", exc)
            return EmotionState()
