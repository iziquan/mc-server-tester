"""Optimized async TCP & Adaptive Health-Scored SOCKS5 connectors."""
from __future__ import annotations

import asyncio
import random
import socket
import time
from dataclasses import dataclass
from typing import Optional

from ..protocol.connection import timeout_ctx


@dataclass(slots=True)
class TargetEndpoint:
    """Pre-resolved IP/family endpoint to avoid repeated getaddrinfo per worker."""

    host: str
    port: int
    ip: str
    family: int


class AdaptiveProxyPool:
    """
    Health-aware SOCKS5 proxy selector.

    Deprioritizes failing proxies using exponential backoff cooldowns (2s -> 12s)
    so dead entries in proxies.txt do not drag down benchmark throughput.
    """

    __slots__ = ("_proxies", "_n", "_cursor", "_cooldown_until", "_strikes")

    def __init__(self, proxies: list[str]) -> None:
        self._proxies = tuple(proxies)
        self._n = len(self._proxies)
        self._cursor = random.randrange(self._n) if self._n > 0 else 0
        self._cooldown_until = [0.0] * self._n
        self._strikes = [0] * self._n

    def pick(self) -> tuple[int, str]:
        n = self._n
        now = time.monotonic()
        cooldown = self._cooldown_until
        start = self._cursor
        for step in range(n):
            idx = (start + step) % n
            if cooldown[idx] <= now:
                self._cursor = (idx + 1) % n
                return idx, self._proxies[idx]
        # All proxies cooling down -> pick the one expiring soonest
        best_idx = min(range(n), key=cooldown.__getitem__)
        self._cursor = (best_idx + 1) % n
        return best_idx, self._proxies[best_idx]

    def report_ok(self, idx: int) -> None:
        if 0 <= idx < self._n:
            self._strikes[idx] = 0
            self._cooldown_until[idx] = 0.0

    def report_fail(self, idx: int) -> None:
        if 0 <= idx < self._n:
            s = min(4, self._strikes[idx] + 1)
            self._strikes[idx] = s
            self._cooldown_until[idx] = time.monotonic() + min(12.0, 1.5 * (2 ** (s - 1)))


def _tune_socket(writer: asyncio.StreamWriter) -> None:
    sock = writer.get_extra_info("socket")
    if sock is not None:
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass


async def pre_resolve_targets(
    host: str, port: int, timeout: float = 5.0
) -> tuple[TargetEndpoint, ...]:
    """Resolve all unique IP endpoints for DNS round-robin distribution."""
    loop = asyncio.get_running_loop()
    async with timeout_ctx(timeout):
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not infos:
        raise OSError(f"Cannot resolve host: {host}")
    endpoints: list[TargetEndpoint] = []
    seen: set[tuple[int, str]] = set()
    for family, _, _, _, sockaddr in infos:
        ip = str(sockaddr[0])
        key = (family, ip)
        if key not in seen:
            seen.add(key)
            endpoints.append(TargetEndpoint(host=host, port=port, ip=ip, family=family))
    return tuple(endpoints)


async def pre_resolve_target(host: str, port: int, timeout: float = 5.0) -> TargetEndpoint:
    eps = await pre_resolve_targets(host, port, timeout)
    return eps[0]


async def open_direct_tcp(
    host: str,
    port: int,
    timeout: float,
    endpoint: Optional[TargetEndpoint] = None,
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    target_host = endpoint.ip if endpoint is not None else host
    target_port = endpoint.port if endpoint is not None else port
    family = endpoint.family if endpoint is not None else 0

    async with timeout_ctx(timeout):
        reader, writer = await asyncio.open_connection(
            target_host, target_port, family=family
        )
    _tune_socket(writer)
    return reader, writer


async def open_socks5(
    proxy: str, host: str, port: int, timeout: float
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    phost, pport = proxy.rsplit(":", 1)
    async with timeout_ctx(timeout):
        reader, writer = await asyncio.open_connection(phost, int(pport))
        _tune_socket(writer)
        try:
            writer.write(b"\x05\x01\x00")
            await writer.drain()
            if await reader.readexactly(2) != b"\x05\x00":
                raise ConnectionError("socks5: no-auth refused")

            hb = host.encode("utf-8")
            writer.write(
                b"\x05\x01\x00\x03"
                + bytes([len(hb)])
                + hb
                + int(port).to_bytes(2, "big")
            )
            await writer.drain()

            head = await reader.readexactly(4)
            if head[1] != 0:
                raise ConnectionError(f"socks5: connect error {head[1]}")
            atyp = head[3]
            if atyp == 1:
                await reader.readexactly(6)
            elif atyp == 3:
                ln = (await reader.readexactly(1))[0]
                await reader.readexactly(ln + 2)
            elif atyp == 4:
                await reader.readexactly(18)
            else:
                await reader.readexactly(2)
            return reader, writer
        except Exception:
            writer.close()
            raise


async def open_conn(
    host: str,
    port: int,
    timeout: float,
    proxies: Optional[list[str]] = None,
    endpoint: Optional[TargetEndpoint] = None,
    proxy_pool: Optional[AdaptiveProxyPool] = None,
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    if proxy_pool is not None:
        idx, px = proxy_pool.pick()
        try:
            rw = await open_socks5(px, host, port, timeout)
            proxy_pool.report_ok(idx)
            return rw
        except Exception:
            proxy_pool.report_fail(idx)
            raise
    if proxies:
        return await open_socks5(random.choice(proxies), host, port, timeout)
    return await open_direct_tcp(host, port, timeout, endpoint=endpoint)
