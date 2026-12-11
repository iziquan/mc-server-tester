"""Constant-memory O(1) latency histogram with lock-free multi-shard aggregation."""
from __future__ import annotations

import time
from collections import Counter
from typing import Any, Iterable, Optional

# Piecewise-linear bucket layout (1,431 integer buckets -> ~12 KB RAM total):
#   [0, 10) ms         step 0.1 ms  -> 100 buckets (idx 0..99)
#   [10, 100) ms       step 0.5 ms  -> 180 buckets (idx 100..279)
#   [100, 1000) ms     step 2.0 ms  -> 450 buckets (idx 280..729)
#   [1000, 10000) ms   step 20.0 ms -> 450 buckets (idx 730..1179)
#   [10000, 60000) ms  step 200 ms  -> 250 buckets (idx 1180..1429)
#   >= 60000 ms        overflow     -> 1 bucket    (idx 1430)
_TOTAL_BUCKETS = 1431


def _bucket_index(ms: float) -> int:
    if ms <= 0.0:
        return 0
    if ms < 10.0:
        return int(ms * 10.0)
    if ms < 100.0:
        return 100 + int((ms - 10.0) * 2.0)
    if ms < 1000.0:
        return 280 + int((ms - 100.0) * 0.5)
    if ms < 10000.0:
        return 730 + int((ms - 1000.0) * 0.05)
    if ms < 60000.0:
        return 1180 + int((ms - 10000.0) * 0.005)
    return 1430


def _bucket_midpoint(idx: int) -> float:
    if idx < 100:
        return (idx + 0.5) * 0.1
    if idx < 280:
        return 10.0 + (idx - 100 + 0.5) * 0.5
    if idx < 730:
        return 100.0 + (idx - 280 + 0.5) * 2.0
    if idx < 1180:
        return 1000.0 + (idx - 730 + 0.5) * 20.0
    if idx < 1430:
        return 10000.0 + (idx - 1180 + 0.5) * 200.0
    return 60000.0


_BUCKET_VALUES: tuple[float, ...] = tuple(_bucket_midpoint(i) for i in range(_TOTAL_BUCKETS))


class LatencyHistogram:
    """
    Fixed-memory O(1) latency recorder with sub-millisecond accuracy at low latencies.
    Supports lock-free merging across multi-thread event-loop shards.
    """

    __slots__ = ("_buckets", "count", "sum_ms", "min_ms", "max_ms")

    def __init__(self) -> None:
        self._buckets = [0] * _TOTAL_BUCKETS
        self.count = 0
        self.sum_ms = 0.0
        self.min_ms = float("inf")
        self.max_ms = 0.0

    def record(self, ms: float) -> None:
        if ms < 0.0:
            ms = 0.0
        self._buckets[_bucket_index(ms)] += 1
        self.count += 1
        self.sum_ms += ms
        if ms < self.min_ms:
            self.min_ms = ms
        if ms > self.max_ms:
            self.max_ms = ms

    def merge_from(self, other: LatencyHistogram) -> None:
        if other.count == 0:
            return
        dst = self._buckets
        src = other._buckets
        for i in range(_TOTAL_BUCKETS):
            c = src[i]
            if c:
                dst[i] += c
        self.count += other.count
        self.sum_ms += other.sum_ms
        if other.min_ms < self.min_ms:
            self.min_ms = other.min_ms
        if other.max_ms > self.max_ms:
            self.max_ms = other.max_ms

    @property
    def avg_ms(self) -> float:
        return (self.sum_ms / self.count) if self.count else 0.0

    def percentile(self, p: float) -> float:
        if self.count == 0:
            return 0.0
        target = max(1, int(round(p / 100.0 * self.count)))
        acc = 0
        buckets = self._buckets
        for i in range(_TOTAL_BUCKETS):
            c = buckets[i]
            if c:
                acc += c
                if acc >= target:
                    return min(self.max_ms, _BUCKET_VALUES[i])
        return self.max_ms

    def percentiles_triple(self) -> tuple[float, float, float]:
        if self.count == 0:
            return 0.0, 0.0, 0.0
        t50 = max(1, int(round(0.50 * self.count)))
        t95 = max(1, int(round(0.95 * self.count)))
        t99 = max(1, int(round(0.99 * self.count)))
        p50 = p95 = p99 = self.max_ms
        found50 = found95 = False
        acc = 0
        buckets = self._buckets
        max_ms = self.max_ms
        for i in range(_TOTAL_BUCKETS):
            c = buckets[i]
            if c:
                acc += c
                if not found50 and acc >= t50:
                    p50 = min(max_ms, _BUCKET_VALUES[i])
                    found50 = True
                if not found95 and acc >= t95:
                    p95 = min(max_ms, _BUCKET_VALUES[i])
                    found95 = True
                if acc >= t99:
                    p99 = min(max_ms, _BUCKET_VALUES[i])
                    break
        return p50, p95, p99


class Stats:
    """Per-shard or merged run statistics backed by LatencyHistogram."""

    __slots__ = ("attempts", "ok", "fail", "errors", "hist", "start")

    def __init__(self, start_time: Optional[float] = None) -> None:
        self.attempts = 0
        self.ok = 0
        self.fail = 0
        self.errors: Counter[str] = Counter()
        self.hist = LatencyHistogram()
        self.start = time.monotonic() if start_time is None else start_time

    @classmethod
    def merge_shards(cls, shards: Iterable[Stats], start_time: float) -> Stats:
        merged = cls(start_time=start_time)
        for s in shards:
            merged.attempts += s.attempts
            merged.ok += s.ok
            merged.fail += s.fail
            if s.errors:
                merged.errors.update(dict(s.errors))
            merged.hist.merge_from(s.hist)
        return merged

    def record(self, ok: bool, latency_sec: float, err: Optional[str] = None) -> None:
        if ok:
            self.ok += 1
        else:
            self.fail += 1
            if err:
                self.errors[err] += 1
        self.hist.record(latency_sec * 1000.0)

    def counts(self) -> tuple[int, int, int]:
        return self.attempts, self.ok, self.fail

    def percentile(self, p: float) -> float:
        return self.hist.percentile(p)

    def percentiles_triple(self) -> tuple[float, float, float]:
        return self.hist.percentiles_triple()

    def elapsed(self) -> float:
        return time.monotonic() - self.start

    def summary_dict(self, cfg) -> dict[str, Any]:
        el = self.elapsed()
        p50, p95, p99 = self.percentiles_triple()
        return {
            "target": f"{cfg.host}:{cfg.port}",
            "mode": cfg.mode,
            "profile": getattr(cfg, "profile", "constant"),
            "threads": getattr(cfg, "threads", 1),
            "concurrency": cfg.concurrency,
            "duration": round(el, 3),
            "attempts": self.attempts,
            "ok": self.ok,
            "fail": self.fail,
            "rate": round(self.attempts / el, 2) if el > 0 else 0.0,
            "ok_rate": round(self.ok / el, 2) if el > 0 else 0.0,
            "latency_ms": {
                "min": round(self.hist.min_ms, 2) if self.hist.count else 0.0,
                "avg": round(self.hist.avg_ms, 2),
                "p50": round(p50, 2),
                "p95": round(p95, 2),
                "p99": round(p99, 2),
                "max": round(self.hist.max_ms, 2),
            },
            "errors": dict(self.errors),
        }
