"""Rolling-buffer emotion analyzer — runs OFF the reply critical path.

Audio frames from the caller's track are fed into a fixed-length ring
buffer (the recent tail). Inference runs in a background thread on a
single-flight schedule, so reading the current emotion in
on_user_turn_completed is instant — the reply never waits for the model.
This is why measured reply latency is unaffected (the model's ~250ms runs
in the background between turns).

A circuit breaker disables the analyzer if inference repeatedly fails or
runs slow, so a degraded model can never hurt the voice experience.
"""

from __future__ import annotations

import asyncio
import logging
import time

from .policy import NEUTRAL, EmotionSmoother, ResponseStyle
from .provider import EmotionProvider
from .types import EmotionState

logger = logging.getLogger("voice-support.emotion.analyzer")


class EmotionAnalyzer:
    def __init__(
        self,
        provider: EmotionProvider,
        *,
        sample_rate: int = 16000,
        window_s: float = 4.0,
        confidence_floor: float = 0.5,  # act only on confident reads (noise-averse)
        max_latency_s: float = 1.0,
        breaker_threshold: int = 3,
        smoother: EmotionSmoother | None = None,
    ) -> None:
        self._provider = provider
        self._sr = sample_rate
        self._window = int(sample_rate * window_s)
        self._floor = confidence_floor
        self._max_latency = max_latency_s
        self._breaker_threshold = breaker_threshold
        self._smoother = smoother or EmotionSmoother()

        # Pre-allocated ring buffer (filled lazily once numpy is imported).
        # O(frame) writes, no per-frame allocation — avoids GC churn on the
        # event loop over long sessions. The O(window) ordered copy happens
        # only at analysis time (every ~1.5s), not per frame.
        self._ring = None
        self._wpos = 0
        self._count = 0
        self._style: ResponseStyle = NEUTRAL
        self._last_state = EmotionState()
        self._task: asyncio.Task | None = None
        self._last_run = float("-inf")  # so the first schedule always fires
        self._strikes = 0
        self._tripped = False
        # Last family pushed to TTS — so we reconfigure TTS only on change,
        # not every turn (avoids reconfiguration churn over long sessions).
        self.last_applied_family = "neutral"

    # ----- audio in ---------------------------------------------------------
    def feed_frame(self, samples) -> None:
        """Write mono float32 samples into the ring buffer. O(len(samples)),
        no allocation — cheap to call ~100x/sec on the event loop."""
        if self._tripped:
            return
        try:
            import numpy as np  # noqa: PLC0415

            arr = np.asarray(samples, dtype=np.float32).reshape(-1)
            n = arr.shape[0]
            if n == 0:
                return
            if self._ring is None:
                self._ring = np.zeros(self._window, dtype=np.float32)
                self._wpos = 0
                self._count = 0
            if n >= self._window:
                self._ring[:] = arr[-self._window:]
                self._wpos = 0
                self._count = self._window
                return
            end = self._wpos + n
            if end <= self._window:
                self._ring[self._wpos:end] = arr
            else:
                k = self._window - self._wpos
                self._ring[self._wpos:] = arr[:k]
                self._ring[: n - k] = arr[k:]
            self._wpos = end % self._window
            self._count = min(self._window, self._count + n)
        except Exception as exc:  # noqa: BLE001
            logger.debug("feed_frame dropped: %s", exc)

    def _ordered_tail(self):
        """Most recent samples in chronological order. One copy, at analysis
        time only."""
        import numpy as np  # noqa: PLC0415

        if self._count < self._window:
            return self._ring[: self._count].copy()
        return np.concatenate([self._ring[self._wpos:], self._ring[: self._wpos]])

    # ----- scheduling -------------------------------------------------------
    def maybe_schedule(self, min_interval_s: float = 1.5, *, now: float | None = None) -> None:
        """Kick a background analysis if enough time passed and none is in
        flight. Single-flight, non-blocking. Safe to call every turn."""
        if self._tripped or self._ring is None:
            return
        t = now if now is not None else time.time()
        if t - self._last_run < min_interval_s:
            return
        if self._task is not None and not self._task.done():
            return
        self._last_run = t
        self._task = asyncio.ensure_future(self._analyze_once())

    async def _analyze_once(self) -> None:
        try:
            if self._ring is None or self._count < self._sr // 2:
                return  # need at least ~0.5s
            tail = self._ordered_tail()
            t0 = time.time()
            state: EmotionState = await asyncio.to_thread(self._provider.infer, tail)
            elapsed = time.time() - t0

            if elapsed > self._max_latency:
                self._strike("slow (%.2fs)" % elapsed)
            else:
                self._strikes = 0

            self._last_state = state
            self._style = self._smoother.update(state, self._floor)
        except Exception as exc:  # noqa: BLE001
            self._strike(f"error: {exc}")

    def _strike(self, why: str) -> None:
        self._strikes += 1
        logger.warning("emotion analyzer strike %d/%d: %s",
                       self._strikes, self._breaker_threshold, why)
        if self._strikes >= self._breaker_threshold:
            self._tripped = True
            self._style = NEUTRAL
            logger.warning("emotion analyzer circuit breaker TRIPPED — disabling")

    # ----- read (instant, off critical path) --------------------------------
    @property
    def tripped(self) -> bool:
        return self._tripped

    def current_style(self) -> ResponseStyle:
        return NEUTRAL if self._tripped else self._style

    def current_state(self) -> EmotionState:
        return self._last_state

    async def aclose(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
