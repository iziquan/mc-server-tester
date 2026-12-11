"""Multi-thread sharded async Minecraft benchmark engine with O(1) packet pools & load profiles."""
from __future__ import annotations

import asyncio
import os
import random
import signal
import threading
import time
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Optional

from ..models import StressConfig, TickSnapshot
from ..net.connector import (
    AdaptiveProxyPool,
    TargetEndpoint,
    open_conn,
    pre_resolve_targets,
)
from ..protocol.connection import BufferedMinecraftConn, timeout_ctx
from ..protocol.packets import (
    build_handshake,
    build_login_start,
    build_ping,
    build_status_burst,
    random_name,
)
from ..protocol.varint import decode_varint, frame
from .limiter import SlotRateLimiter, compute_profile_factor
from .stats import Stats

_LOGIN_POOL_MASK = 4095  # 4,096 pre-compiled login bursts (power of 2)
_PING_POOL_MASK = 1023   # 1,024 pre-compiled ping frames (power of 2)


class StopController:
    """Thread-safe controller that stops all event-loop shards immediately."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stopped = threading.Event()
        self._loops: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []

    @property
    def is_stopped(self) -> bool:
        return self._stopped.is_set()

    def register(self, loop: asyncio.AbstractEventLoop, ev: asyncio.Event) -> None:
        with self._lock:
            self._loops.append((loop, ev))
            already = self._stopped.is_set()
        if already and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(ev.set)
            except RuntimeError:
                pass

    def stop(self) -> None:
        self._stopped.set()
        with self._lock:
            targets = list(self._loops)
        for loop, ev in targets:
            if not loop.is_closed():
                try:
                    loop.call_soon_threadsafe(ev.set)
                except RuntimeError:
                    pass


@dataclass(slots=True)
class _SharedPayloads:
    """Immutable pre-compiled packet buffers shared across all shard threads."""

    endpoints: tuple[TargetEndpoint, ...]
    status_burst: bytes
    ping_pool: tuple[bytes, ...]
    login_pool: tuple[bytes, ...]
    junk_payload: bytes


class _ShardContext:
    """Thread-local state for one asyncio event-loop shard (zero cross-thread locks)."""

    __slots__ = (
        "cfg",
        "shared",
        "proxy_pool",
        "shard_concurrency",
        "active_limit",
        "_seq",
    )

    def __init__(
        self,
        cfg: StressConfig,
        shared: _SharedPayloads,
        shard_concurrency: int,
        seed_offset: int,
    ) -> None:
        self.cfg = cfg
        self.shared = shared
        self.proxy_pool = AdaptiveProxyPool(cfg.proxies) if cfg.proxies else None
        self.shard_concurrency = shard_concurrency
        self.active_limit = shard_concurrency
        self._seq = seed_offset

    def next_endpoint(self) -> Optional[TargetEndpoint]:
        eps = self.shared.endpoints
        if not eps:
            return None
        if len(eps) == 1:
            return eps[0]
        idx = self._seq
        self._seq = idx + 1
        return eps[idx % len(eps)]

    def next_seq(self) -> int:
        s = self._seq
        self._seq = s + 1
        return s


def _build_shared_payloads(
    cfg: StressConfig, endpoints: tuple[TargetEndpoint, ...]
) -> _SharedPayloads:
    status_burst = (
        build_status_burst(cfg.fake_host, cfg.port, cfg.protocol)
        if cfg.mode == "status"
        else b""
    )
    ping_pool: tuple[bytes, ...] = ()
    if cfg.mode == "status" and cfg.ping:
        ping_pool = tuple(
            frame(build_ping(random.getrandbits(63)))
            for _ in range(_PING_POOL_MASK + 1)
        )

    login_pool: tuple[bytes, ...] = ()
    if cfg.mode == "login":
        hs_frame = frame(build_handshake(cfg.fake_host, cfg.port, 2, cfg.protocol))
        login_pool = tuple(
            hs_frame + frame(build_login_start(random_name(cfg.name_len), cfg.protocol))
            for _ in range(_LOGIN_POOL_MASK + 1)
        )

    junk_payload = os.urandom(cfg.junk) if (cfg.mode == "tcp" and cfg.junk > 0) else b""
    return _SharedPayloads(
        endpoints=endpoints,
        status_burst=status_burst,
        ping_pool=ping_pool,
        login_pool=login_pool,
        junk_payload=junk_payload,
    )


async def _mode_tcp(ctx: _ShardContext) -> None:
    cfg = ctx.cfg
    _, writer = await open_conn(
        cfg.host,
        cfg.port,
        cfg.timeout,
        endpoint=ctx.next_endpoint(),
        proxy_pool=ctx.proxy_pool,
    )
    try:
        junk = ctx.shared.junk_payload
        if junk:
            async with timeout_ctx(cfg.timeout):
                writer.write(junk)
                await writer.drain()
        if cfg.hold > 0:
            await asyncio.sleep(cfg.hold)
    finally:
        writer.close()


async def _mode_status(ctx: _ShardContext) -> None:
    cfg = ctx.cfg
    reader, writer = await open_conn(
        cfg.host,
        cfg.port,
        cfg.timeout,
        endpoint=ctx.next_endpoint(),
        proxy_pool=ctx.proxy_pool,
    )
    conn = BufferedMinecraftConn(reader, writer, cfg.timeout)
    try:
        await conn.send_raw(ctx.shared.status_burst)
        pid, _ = await conn.recv()
        if pid != 0x00:
            raise ValueError(f"unexpected status packet 0x{pid:02x}")
        if cfg.ping:
            ping_frame = ctx.shared.ping_pool[ctx.next_seq() & _PING_POOL_MASK]
            await conn.send_raw(ping_frame)
            pid, _ = await conn.recv()
            if pid != 0x01:
                raise ValueError("no pong")
    finally:
        conn.close()


async def _mode_login(ctx: _ShardContext) -> None:
    cfg = ctx.cfg
    reader, writer = await open_conn(
        cfg.host,
        cfg.port,
        cfg.timeout,
        endpoint=ctx.next_endpoint(),
        proxy_pool=ctx.proxy_pool,
    )
    conn = BufferedMinecraftConn(reader, writer, cfg.timeout)
    try:
        # O(1) lookup from pre-compiled Handshake + LoginStart ring pool
        burst = ctx.shared.login_pool[ctx.next_seq() & _LOGIN_POOL_MASK]
        await conn.send_raw(burst)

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


async def _mode_legacy(ctx: _ShardContext) -> None:
    cfg = ctx.cfg
    reader, writer = await open_conn(
        cfg.host,
        cfg.port,
        cfg.timeout,
        endpoint=ctx.next_endpoint(),
        proxy_pool=ctx.proxy_pool,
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


async def _profile_modulator(
    ctx: _ShardContext,
    limiter: SlotRateLimiter,
    start_time: float,
    stop: asyncio.Event,
) -> None:
    """Updates shard concurrency ceiling & rate scale every 50ms according to Load Profile."""
    cfg = ctx.cfg
    while not stop.is_set():
        elapsed = time.monotonic() - start_time
        factor, _ = compute_profile_factor(cfg.profile, elapsed, cfg.duration, cfg.ramp)
        limiter.set_scale(factor)
        ctx.active_limit = max(1, int(round(ctx.shard_concurrency * factor)))
        try:
            await asyncio.wait_for(stop.wait(), 0.05)
            return
        except asyncio.TimeoutError:
            pass


async def _worker(
    worker_idx: int,
    ctx: _ShardContext,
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
        # Respect dynamic load profile concurrency ceiling
        if worker_idx >= ctx.active_limit:
            try:
                await asyncio.wait_for(stop.wait(), 0.05)
                return
            except asyncio.TimeoutError:
                continue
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


async def _run_shard(
    shard_id: int,
    shard_conc: int,
    shard_rate: float,
    cfg: StressConfig,
    shared: _SharedPayloads,
    shard_stats: Stats,
    shard_ctx_out: list[_ShardContext],
    stop_ctrl: StopController,
    start_time: float,
    on_primary_ready: Optional[Callable[[asyncio.AbstractEventLoop, asyncio.Event], None]] = None,
    reporter_coro=None,
) -> None:
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    stop_ctrl.register(loop, stop)

    if on_primary_ready is not None:
        on_primary_ready(loop, stop)

    ctx = _ShardContext(
        cfg=cfg,
        shared=shared,
        shard_concurrency=shard_conc,
        seed_offset=shard_id * 1024,
    )
    shard_ctx_out.append(ctx)

    limiter = SlotRateLimiter(shard_rate)
    initial_factor, _ = compute_profile_factor(cfg.profile, 0.0, cfg.duration, cfg.ramp)
    limiter.set_scale(initial_factor)
    ctx.active_limit = max(1, int(round(shard_conc * initial_factor)))

    mode_fn = MODES[cfg.mode]
    modulator = asyncio.create_task(_profile_modulator(ctx, limiter, start_time, stop))
    tasks = [
        asyncio.create_task(_worker(i, ctx, shard_stats, limiter, stop, mode_fn))
        for i in range(shard_conc)
    ]
    extra_tasks = [modulator]
    if reporter_coro is not None:
        extra_tasks.append(asyncio.create_task(reporter_coro(stop)))

    if cfg.duration > 0:
        remaining = max(0.0, (start_time + cfg.duration) - time.monotonic())
        try:
            await asyncio.wait_for(stop.wait(), remaining)
        except asyncio.TimeoutError:
            pass
    else:
        await stop.wait()

    stop_ctrl.stop()
    stop.set()
    for t in tasks:
        t.cancel()
    for et in extra_tasks:
        et.cancel()
    await asyncio.gather(*tasks, *extra_tasks, return_exceptions=True)


async def _multi_report_loop(
    cfg: StressConfig,
    all_stats: list[Stats],
    all_ctxs: list[list[_ShardContext]],
    start_time: float,
    stop: asyncio.Event,
    on_tick: Optional[Callable[[TickSnapshot], None]] = None,
) -> None:
    prev_att = prev_ok = prev_fail = 0
    prev_t = time.monotonic()
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), cfg.interval)
            break
        except asyncio.TimeoutError:
            pass

        now = time.monotonic()
        elapsed = now - start_time
        dt = max(now - prev_t, 1e-9)

        merged = Stats.merge_shards(all_stats, start_time)
        cur_att, cur_ok, cur_fail = merged.counts()
        d_att = cur_att - prev_att
        d_ok = cur_ok - prev_ok
        d_fail = cur_fail - prev_fail
        rps = d_att / dt
        ok_rps = d_ok / dt
        p50, p95, p99 = merged.percentiles_triple()

        active_workers = sum(c[0].active_limit for c in all_ctxs if c)
        _, phase = compute_profile_factor(cfg.profile, elapsed, cfg.duration, cfg.ramp)
        err_top: Counter[str] = merged.errors

        line = (
            f"[{elapsed:6.1f}s] {rps:7,.0f} req/s  "
            f"ok={cur_ok:,} fail={cur_fail:,}  "
            f"p50={p50:.1f}ms p95={p95:.1f}ms  "
            f"workers={active_workers} [{phase}] (+{d_ok} ok / +{d_fail} fail)"
        )
        if on_tick is not None:
            on_tick(
                TickSnapshot(
                    elapsed=elapsed,
                    rps=rps,
                    ok_rps=ok_rps,
                    attempts=cur_att,
                    ok=cur_ok,
                    fail=cur_fail,
                    p50=p50,
                    p95=p95,
                    p99=p99,
                    avg_ms=merged.hist.avg_ms,
                    active_workers=active_workers,
                    phase=phase,
                    errors=dict(err_top.most_common(12)),
                    line=line,
                )
            )
        else:
            print(line, flush=True)

        prev_att, prev_ok, prev_fail, prev_t = cur_att, cur_ok, cur_fail, now


async def run(
    cfg: StressConfig,
    on_tick: Optional[Callable[[TickSnapshot], None]] = None,
    on_ready: Optional[Callable[[asyncio.AbstractEventLoop, asyncio.Event], None]] = None,
    on_controller: Optional[Callable[[StopController], None]] = None,
    install_signals: bool = True,
) -> Stats:
    start_time = time.monotonic()
    stop_ctrl = StopController()
    if on_controller is not None:
        on_controller(stop_ctrl)

    loop = asyncio.get_running_loop()
    if install_signals:
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop_ctrl.stop)
            except (NotImplementedError, RuntimeError, ValueError):
                pass

    endpoints: tuple[TargetEndpoint, ...] = ()
    if not cfg.proxies:
        try:
            endpoints = await pre_resolve_targets(cfg.host, cfg.port, cfg.timeout)
        except Exception:
            endpoints = ()

    shared = _build_shared_payloads(cfg, endpoints)

    num_threads = max(1, min(int(cfg.threads), int(cfg.concurrency), 16))
    base_c, rem_c = divmod(cfg.concurrency, num_threads)
    shard_concs = [base_c + (1 if i < rem_c else 0) for i in range(num_threads)]
    shard_rate = (cfg.rate / num_threads) if cfg.rate > 0 else 0.0

    all_stats = [Stats(start_time=start_time) for _ in range(num_threads)]
    all_ctxs: list[list[_ShardContext]] = [[] for _ in range(num_threads)]

    def _primary_ready(primary_loop: asyncio.AbstractEventLoop, primary_ev: asyncio.Event) -> None:
        if on_ready is not None:
            on_ready(primary_loop, primary_ev)

    def _make_reporter(primary_stop: asyncio.Event):
        return _multi_report_loop(
            cfg, all_stats, all_ctxs, start_time, primary_stop, on_tick=on_tick
        )

    bg_threads: list[threading.Thread] = []
    for tid in range(1, num_threads):
        def _thread_target(idx: int = tid) -> None:
            asyncio.run(
                _run_shard(
                    shard_id=idx,
                    shard_conc=shard_concs[idx],
                    shard_rate=shard_rate,
                    cfg=cfg,
                    shared=shared,
                    shard_stats=all_stats[idx],
                    shard_ctx_out=all_ctxs[idx],
                    stop_ctrl=stop_ctrl,
                    start_time=start_time,
                )
            )

        thr = threading.Thread(
            target=_thread_target, name=f"mc-shard-{tid}", daemon=True
        )
        bg_threads.append(thr)
        thr.start()

    try:
        await _run_shard(
            shard_id=0,
            shard_conc=shard_concs[0],
            shard_rate=shard_rate,
            cfg=cfg,
            shared=shared,
            shard_stats=all_stats[0],
            shard_ctx_out=all_ctxs[0],
            stop_ctrl=stop_ctrl,
            start_time=start_time,
            on_primary_ready=_primary_ready,
            reporter_coro=_make_reporter,
        )
    finally:
        stop_ctrl.stop()
        for thr in bg_threads:
            thr.join(timeout=3.0)

    if num_threads == 1:
        return all_stats[0]
    return Stats.merge_shards(all_stats, start_time)
