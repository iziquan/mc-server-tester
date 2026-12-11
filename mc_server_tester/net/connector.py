"""Optimized async TCP and SOCKS5 connectors."""
from __future__ import annotations

import asyncio
import random
import socket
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


def _enable_nodelay(writer: asyncio.StreamWriter) -> None:
    sock = writer.get_extra_info("socket")
    if sock is not None:
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass


async def pre_resolve_target(host: str, port: int, timeout: float = 5.0) -> TargetEndpoint:
    loop = asyncio.get_running_loop()
    async with timeout_ctx(timeout):
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not infos:
        raise OSError(f"Cannot resolve host: {host}")
    family, _, _, _, sockaddr = infos[0]
    return TargetEndpoint(host=host, port=port, ip=str(sockaddr[0]), family=family)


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
    _enable_nodelay(writer)
    return reader, writer


async def open_socks5(
    proxy: str, host: str, port: int, timeout: float
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    phost, pport = proxy.rsplit(":", 1)
    async with timeout_ctx(timeout):
        reader, writer = await asyncio.open_connection(phost, int(pport))
        _enable_nodelay(writer)
        try:
            # Coalesced SOCKS5 greeting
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
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    if proxies:
        return await open_socks5(random.choice(proxies), host, port, timeout)
    return await open_direct_tcp(host, port, timeout, endpoint=endpoint)
