"""Built-in load benchmark presets shared between GUI and CLI."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

_CPU = max(1, os.cpu_count() or 2)
_FAST_THREADS = min(4, max(2, _CPU // 2))
_MAX_THREADS = min(8, max(2, _CPU))


@dataclass(frozen=True, slots=True)
class BenchmarkPreset:
    key: str
    name: str
    short_label: str
    description: str
    mode: str
    profile: str
    threads: int
    concurrency: int
    duration: float
    rate: float
    ramp: float
    timeout: float = 5.0
    name_len: int = 10
    ping: bool = True
    hold: float = 0.0
    junk: int = 0
    featured: bool = False


BENCHMARK_PRESETS: tuple[BenchmarkPreset, ...] = (
    BenchmarkPreset(
        key="smoke_check",
        name="Quick Smoke Check",
        short_label="Smoke 100/s",
        description="Light 10s status + ping sanity check at 100 req/s to verify baseline responsiveness.",
        mode="status",
        profile="constant",
        threads=1,
        concurrency=30,
        duration=10.0,
        rate=100.0,
        ramp=1.0,
        timeout=4.0,
        ping=True,
        featured=True,
    ),
    BenchmarkPreset(
        key="slp_sustained",
        name="Sustained SLP Benchmark",
        short_label="Sustained 800/s",
        description="Steady multi-thread Server List Ping load (800 req/s) with smooth 3s ramp-up.",
        mode="status",
        profile="constant",
        threads=_FAST_THREADS,
        concurrency=160,
        duration=30.0,
        rate=800.0,
        ramp=3.0,
        timeout=5.0,
        ping=True,
    ),
    BenchmarkPreset(
        key="capacity_step",
        name="Stepped Capacity Finder (25% -> 100%)",
        short_label="Capacity Step",
        description="4-stage stepped load (25% -> 50% -> 75% -> 100%) to pinpoint exact latency saturation.",
        mode="status",
        profile="step",
        threads=_FAST_THREADS,
        concurrency=320,
        duration=40.0,
        rate=2000.0,
        ramp=0.0,
        timeout=5.0,
        ping=True,
        featured=True,
    ),
    BenchmarkPreset(
        key="slp_max_throughput",
        name="Max Throughput SLP Stress",
        short_label="SLP Max",
        description="Uncapped multi-core status flood using pre-compiled packet bursts for peak RPS testing.",
        mode="status",
        profile="constant",
        threads=_MAX_THREADS,
        concurrency=450,
        duration=30.0,
        rate=0.0,
        ramp=3.0,
        timeout=5.0,
        ping=False,
        featured=True,
    ),
    BenchmarkPreset(
        key="login_join_surge",
        name="Player Join Surge (Login + Compression)",
        short_label="Login Surge",
        description="Simulates a lobby restart / event join spike with LoginStart + zlib Set Compression.",
        mode="login",
        profile="spike",
        threads=_FAST_THREADS,
        concurrency=240,
        duration=30.0,
        rate=600.0,
        ramp=2.0,
        timeout=6.0,
        name_len=12,
        ping=False,
        featured=True,
    ),
    BenchmarkPreset(
        key="login_heavy",
        name="High-Throughput Login Stress",
        short_label="Login Max",
        description="Multi-core uncapped login handshake benchmark backed by a 4,096-identity packet pool.",
        mode="login",
        profile="constant",
        threads=_MAX_THREADS,
        concurrency=400,
        duration=30.0,
        rate=0.0,
        ramp=4.0,
        timeout=6.0,
        name_len=10,
        ping=False,
    ),
    BenchmarkPreset(
        key="tcp_slot_hold",
        name="TCP Connection Slot & Hold Test",
        short_label="TCP Hold 3s",
        description="Holds 300 concurrent TCP sockets open (3s each) to test proxy/firewall slot limits.",
        mode="tcp",
        profile="constant",
        threads=_FAST_THREADS,
        concurrency=300,
        duration=25.0,
        rate=0.0,
        ramp=3.0,
        timeout=5.0,
        ping=False,
        hold=3.0,
        junk=64,
    ),
    BenchmarkPreset(
        key="wave_resilience",
        name="Realistic Traffic Wave",
        short_label="Sine Wave",
        description="Oscillating sine-wave load (35% <-> 100%) testing dynamic threadpool & GC stability.",
        mode="status",
        profile="wave",
        threads=_FAST_THREADS,
        concurrency=220,
        duration=35.0,
        rate=1200.0,
        ramp=2.0,
        timeout=5.0,
        ping=True,
    ),
)

PRESET_BY_KEY: dict[str, BenchmarkPreset] = {p.key: p for p in BENCHMARK_PRESETS}


def get_preset(key: str) -> Optional[BenchmarkPreset]:
    return PRESET_BY_KEY.get(key.strip().lower())
