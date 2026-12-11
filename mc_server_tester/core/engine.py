"""High-throughput async Minecraft stress-test engine with prebuilt frames & pre-resolved DNS."""
from __future__ import annotations

import asyncio
import os
import random
import signal
import time
from dataclasses import dataclass
from typing import Callable, Optional

from ..models import StressConfig, TickSnapshot
from ..net.connector import TargetEndpoint, open_conn, pre_resolve_target
from ..protocol.connection import BufferedMinecraftConn, timeout_ctx
from ..protocol.packets import (
    build_handshake,
    build_login_start,
    build_ping,
    build_status_burst,
    random_name,
)
from ..protocol.varint import decode_varint, frame
from .limiter import SlotRateLimiter
from .stats import Stats


@dataclass(slots=True)
class _RuntimeContext:
    """Pre-computed immutable artifacts shared across all workers in a run."""

    cfg: StressConfig
    endpoint: Optional[TargetEndpoint]
    status_burst: bytes
    login_handshake_frame: bytes
    junk_payload: bytes


async def _mode_tcp(ctx: _RuntimeContext) -> None:
    cfg = ctx.cfg
    _, writer = await open_conn(
        cfg.host, cfg.port, cfg.timeout, cfg.proxies, ctx.endpoint
    )
    try:
        if ctx.junk_payload:
            async with timeout_ctx(cfg.timeout):
                writer.write(ctx.junk_payload)
                await writer.drain()
        if cfg.hold > 0:
            await asyncio.sleep(cfg.hold)
    finally:
        writer.close()


async def _mode_status(ctx: _RuntimeContext) -> None:
    cfg = ctx.cfg
    reader, writer = await open_conn(
        cfg.host, cfg.port, cfg.timeout, cfg.proxies, ctx.endpoint
    )
    conn = BufferedMinecraftConn(reader, writer, cfg.timeout)
    try:
        # Single coalesced write for Handshake + Status Request
        await conn.send_raw(ctx.status_burst)
        pid, _ = await conn.recv()
        if pid != 0x00:
            raise ValueError(f"unexpected status packet 0x{pid:02x}")
        if cfg.ping:
            await conn.send(build_ping(random.getrandbits(63)))
            pid, _ = await conn.recv()
            if pid != 0x01:
                raise ValueError("no pong")
    finally:
        conn.close()


async def _mode_login(ctx: _RuntimeContext) -> None:
    cfg = ctx.cfg
    reader, writer = await open_conn(
        cfg.host, cfg.port, cfg.timeout, cfg.proxies, ctx.endpoint
    )
    conn = BufferedMinecraftConn(reader, writer, cfg.timeout)
    try:
        # Coalesced Handshake(login) + Login Start in 1 TCP write
        login_frame = frame(build_login_start(random_name(cfg.name_len), cfg.protocol))
        await conn.send_raw(ctx.login_handshake_frame + login_frame)

        deadline = time.monotonic() + cfg.timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("login flow timeout")
            conn.timeout = remaining
            pid, data = await conn.recv()
            if pid == 0x03:                     # Set Compression
                thr, _ = decode_varint(data)
                conn.threshold = thr
            elif pid == 0x02 or pid == 0x01:    # Login Success / Encryption Request
                return
            elif pid == 0x00:                   # Disconnect
                raise ValueError("disconnected")
            # 0x04 Login Plugin Request -> skip
    finally:
        conn.close()


async def _mode_legacy(ctx: _RuntimeContext) -> None:
    cfg = ctx.cfg
    reader, writer = await open_conn(
        cfg.host, cfg.port, cfg.timeout, cfg.proxies, ctx.endpoint
    )
    try:
        async with timeout_ctx(cfg.timeout):
            writer.write(b"\xFE\x01")
            await writer.drain()
            data = await reader.read(4096)
        if not data:
            raise ValueError("empty legacy response")
    finally:
        writer.close()


MODES = {
    "tcp": _mode_tcp,
    "status": _mode_status,
    "login": _mode_login,
    "legacy": _mode_legacy,
}


async def _report_loop(
    stats: Stats,
    interval: float,
    stop: asyncio.Event,
    on_tick: Optional[Callable[[TickSnapshot], None]] = None,
) -> None:
    prev = stats.counts()
    prev_t = time.monotonic()
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), interval)
            break
        except asyncio.TimeoutError:
            pass
        cur = stats.counts()
        now = time.monotonic()
        dt = max(now - prev_t, 1e-9)
        d_att = cur[0] - prev[0]
        d_ok = cur[1] - prev[1]
        d_fail = cur[2] - prev[2]
        rps = d_att / dt
        ok_rps = d_ok / dt
        p50, p95, p99 = stats.percentiles_triple()
        line = (
            f"[{stats.elapsed():7.1f}s] {rps:7,.0f} req/s  "
            f"ok={cur[1]:,} fail={cur[2]:,}  "
            f"p50={p50:.1f}ms p95={p95:.1f}ms  "
            f"(tick: +{d_ok} ok / +{d_fail} fail)"
        )
        if on_tick is not None:
            on_tick(
                TickSnapshot(
                    elapsed=stats.elapsed(),
                    rps=rps,
                    ok_rps=ok_rps,
                    attempts=cur[0],
                    ok=cur[1],
                    fail=cur[2],
                    p50=p50,
                    p95=p95,
                    p99=p99,
                    avg_ms=stats.hist.avg_ms,
                    errors=dict(stats.errors.most_common(12)),
                    line=line,
                )
            )
        else:
            print(line, flush=True)
        prev, prev_t = cur, now


async def _worker(
    ctx: _RuntimeContext,
    stats: Stats,
    limiter: SlotRateLimiter,
    stop: asyncio.Event,
    mode_fn,
) -> None:
    perf = time.perf_counter
    is_stopped = stop.is_set
    acquire = limiter.acquire
    record = stats.record
    while not is_stopped():
        await acquire()
        if is_stopped():
            return
        stats.attempts += 1
        t0 = perf()
        try:
            await mode_fn(ctx)
            record(True, perf() - t0)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            record(False, perf() - t0, type(e).__name__)


async def run(
    cfg: StressConfig,
    on_tick: Optional[Callable[[TickSnapshot], None]] = None,
    on_ready: Optional[Callable[[asyncio.AbstractEventLoop, asyncio.Event], None]] = None,
    install_signals: bool = True,
) -> Stats:
    stats = Stats()
    limiter = SlotRateLimiter(cfg.rate)
    stop = asyncio.Event()

    loop = asyncio.get_running_loop()
    if on_ready is not None:
        on_ready(loop, stop)

    if install_signals:
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop.set)
            except (NotImplementedError, RuntimeError, ValueError):
                pass

    # Pre-resolve target DNS once to avoid threadpool getaddrinfo per connection
    endpoint: Optional[TargetEndpoint] = None
    if not cfg.proxies:
        try:
            endpoint = await pre_resolve_target(cfg.host, cfg.port, cfg.timeout)
        except Exception:
            endpoint = None

    ctx = _RuntimeContext(
        cfg=cfg,
        endpoint=endpoint,
        status_burst=build_status_burst(cfg.fake_host, cfg.port, cfg.protocol),
        login_handshake_frame=frame(
            build_handshake(cfg.fake_host, cfg.port, 2, cfg.protocol)
        ),
        junk_payload=os.urandom(cfg.junk) if cfg.junk > 0 else b"",
    )

    mode_fn = MODES[cfg.mode]
    tasks: list[asyncio.Task] = []
    for i in range(cfg.concurrency):
        delay = (cfg.ramp * i / (cfg.concurrency - 1)) if (cfg.ramp > 0 and cfg.concurrency > 1) else 0.0

        async def _runner(d: float = delay) -> None:
            if d > 0.0:
                try:
                    await asyncio.wait_for(stop.wait(), d)
                    return
                except asyncio.TimeoutError:
                    pass
            await _worker(ctx, stats, limiter, stop, mode_fn)

        tasks.append(asyncio.create_task(_runner()))

    reporter = asyncio.create_task(
        _report_loop(stats, cfg.interval, stop, on_tick=on_tick)
    )

    if cfg.duration > 0:
        try:
            await asyncio.wait_for(stop.wait(), cfg.duration)
        except asyncio.TimeoutError:
            pass
    else:
        await stop.wait()

    stop.set()
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    reporter.cancel()
    await asyncio.gather(reporter, return_exceptions=True)

    return stats
