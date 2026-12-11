"""O(1) Slot-Reservation Rate Limiter that eliminates thundering-herd wakeups."""
from __future__ import annotations

import asyncio
import time


class SlotRateLimiter:
    """
    Smooth global rate limiter using atomic slot reservation.

    Each caller reserves its exact scheduled timestamp separated by 1/rate seconds
    and performs at most a single asyncio.sleep(wait), avoiding busy loops and
    simultaneous worker wakeups when concurrency is high.
    """

    __slots__ = ("rate", "_interval", "_next_slot")

    def __init__(self, rate: float) -> None:
        self.rate = float(rate)
        self._interval = (1.0 / self.rate) if self.rate > 0.0 else 0.0
        self._next_slot = 0.0

    async def acquire(self) -> None:
        if self._interval <= 0.0:
            return
        now = time.monotonic()
        if self._next_slot < now:
            self._next_slot = now
        slot = self._next_slot
        self._next_slot = slot + self._interval
        wait = slot - now
        if wait > 0.0:
            await asyncio.sleep(wait)
