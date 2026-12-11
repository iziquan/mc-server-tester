"""O(1) Slot-Reservation Rate Limiter & Dynamic Load Profile Scheduler."""
from __future__ import annotations

import asyncio
import math
import time


def compute_profile_factor(
    profile: str, elapsed: float, duration: float, ramp: float
) -> tuple[float, str]:
    """
    Compute (load_scale_0_to_1, phase_label) for the current elapsed time.
    Modulates both active worker concurrency and global rate pacing.
    """
    if profile == "step":
        span = duration if duration > 0.0 else 40.0
        prog = min(0.9999, max(0.0, (elapsed % span) / span if duration <= 0 else elapsed / span))
        stage = int(prog * 4)  # 0, 1, 2, 3
        factor = (stage + 1) * 0.25
        return factor, f"Step {stage + 1}/4 ({int(factor * 100)}%)"

    if profile == "spike":
        span = duration if duration > 0.0 else 30.0
        prog = (elapsed % span) / span if duration <= 0 else min(1.0, elapsed / span)
        if prog < 0.25:
            return 0.25, "Baseline (25%)"
        if prog < 0.35:
            f = 0.25 + 0.75 * ((prog - 0.25) / 0.10)
            return f, f"Spike Surge ({int(f * 100)}%)"
        if prog < 0.65:
            return 1.0, "Spike Peak (100%)"
        return 0.25, "Recovery (25%)"

    if profile == "wave":
        period = max(8.0, duration / 3.0) if duration > 0.0 else 12.0
        f = 0.675 + 0.325 * math.sin(2.0 * math.pi * (elapsed / period) - math.pi * 0.5)
        f = min(1.0, max(0.20, f))
        return f, f"Wave ({int(round(f * 100))}%)"

    # Default: "constant" (with optional linear ramp-up)
    if ramp > 0.0 and elapsed < ramp:
        f = min(1.0, max(0.05, elapsed / ramp))
        return f, f"Ramp-up ({int(round(f * 100))}%)"
    return 1.0, "Steady (100%)"


class SlotRateLimiter:
    """
    Smooth rate limiter using atomic slot reservation with dynamic profile scaling.

    Each caller reserves its exact scheduled timestamp separated by 1/effective_rate
    seconds and sleeps at most once, eliminating thundering-herd wakeups.
    """

    __slots__ = ("base_rate", "_scale", "_interval", "_next_slot")

    def __init__(self, rate: float) -> None:
        self.base_rate = float(rate)
        self._scale = 1.0
        self._interval = (1.0 / self.base_rate) if self.base_rate > 0.0 else 0.0
        self._next_slot = 0.0

    def set_scale(self, scale: float) -> None:
        s = max(0.05, min(1.0, float(scale)))
        self._scale = s
        if self.base_rate > 0.0:
            self._interval = 1.0 / (self.base_rate * s)
        else:
            self._interval = 0.0

    async def acquire(self) -> None:
        interval = self._interval
        if interval <= 0.0:
            return
        now = time.monotonic()
        if self._next_slot < now:
            self._next_slot = now
        slot = self._next_slot
        self._next_slot = slot + interval
        wait = slot - now
        if wait > 0.0:
            await asyncio.sleep(wait)
