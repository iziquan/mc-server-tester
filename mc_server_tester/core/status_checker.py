"""Minecraft Java (Modern + Legacy) & Bedrock (RakNet UDP) server status checker."""
from __future__ import annotations

import asyncio
import json
import random
import socket
import struct
import time
from typing import Any, Optional

from ..models import DEFAULT_PROTOCOL, RAKNET_MAGIC, ServerStatusResult
from ..net.connector import open_direct_tcp, open_socks5
from ..protocol.connection import BufferedMinecraftConn, timeout_ctx
from ..protocol.dns_srv import parse_host_port, resolve_minecraft_srv_sync
from ..protocol.motd import (
    parse_legacy_section_text,
    parse_motd_component,
    segments_to_html,
    segments_to_plain,
)
from ..protocol.packets import build_ping, build_status_burst
from ..protocol.varint import decode_varint


def _parse_legacy_status_bytes(data: bytes) -> dict[str, Any]:
    if not data or data[0] != 0xFF:
        raise ValueError("Invalid legacy kick packet")
    text = data[3:].decode("utf-16-be", errors="replace")
    if text.startswith("§1\x00"):
        parts = text.split("\x00")
        if len(parts) >= 6:
            return {
                "version": {
                    "protocol": int(parts[1]) if parts[1].lstrip("-").isdigit() else None,
                    "name": parts[2],
                },
                "description": parts[3],
                "players": {
                    "online": int(parts[4]) if parts[4].isdigit() else 0,
                    "max": int(parts[5]) if parts[5].isdigit() else 0,
                },
            }
    parts = text.split("§")
    if len(parts) >= 3:
        return {
            "version": {"name": "Legacy (<=1.5)", "protocol": None},
            "description": "§".join(parts[:-2]),
            "players": {
                "online": int(parts[-2]) if parts[-2].isdigit() else 0,
                "max": int(parts[-1]) if parts[-1].isdigit() else 0,
            },
        }
    raise ValueError("Unrecognized legacy ping format")


def _populate_java_result(res: ServerStatusResult, data: dict[str, Any]) -> None:
    res.online = True
    res.raw_json = data

    ver = data.get("version") or {}
    if isinstance(ver, dict):
        res.version_name = str(ver.get("name", "Unknown"))
        proto = ver.get("protocol")
        if isinstance(proto, int):
            res.protocol = proto

    players = data.get("players") or {}
    if isinstance(players, dict):
        res.players_online = int(players.get("online", 0) or 0)
        res.players_max = int(players.get("max", 0) or 0)
        sample = players.get("sample")
        if isinstance(sample, list):
            for entry in sample:
                if isinstance(entry, dict) and "name" in entry:
                    clean_p = segments_to_plain(
                        parse_legacy_section_text(str(entry.get("name", "")))
                    )
                    res.players_sample.append(
                        {
                            "name": clean_p or str(entry.get("name", "")),
                            "id": str(entry.get("id", "")),
                        }
                    )

    desc = data.get("description", "")
    res.motd_segments = parse_motd_component(desc)
    res.motd_plain = segments_to_plain(res.motd_segments)
    res.motd_html = segments_to_html(res.motd_segments)

    fav = data.get("favicon")
    if isinstance(fav, str) and "base64," in fav:
        res.favicon_b64 = fav.split("base64,", 1)[1].strip().replace("\n", "")

    if isinstance(data.get("enforcesSecureChat"), bool):
        res.enforces_secure_chat = data["enforcesSecureChat"]

    if "forgeData" in data and isinstance(data["forgeData"], dict):
        mods = data["forgeData"].get("mods", [])
        res.mod_info = f"Forge ({len(mods)} mods)" if isinstance(mods, list) else "Forge"
    elif "modinfo" in data and isinstance(data["modinfo"], dict):
        mtype = data["modinfo"].get("type", "Modded")
        mlist = data["modinfo"].get("modList", [])
        res.mod_info = (
            f"{mtype} ({len(mlist)} mods)" if isinstance(mlist, list) else str(mtype)
        )


async def check_java_server_status(
    host: str,
    port: int = 25565,
    timeout: float = 5.0,
    protocol: int = DEFAULT_PROTOCOL,
    resolve_srv: bool = True,
    proxy: Optional[str] = None,
) -> ServerStatusResult:
    res = ServerStatusResult(
        online=False,
        edition="java",
        input_host=host,
        input_port=port,
        resolved_host=host,
        resolved_port=port,
    )
    loop = asyncio.get_running_loop()

    # 1. Cached DNS SRV lookup for default port
    if resolve_srv and port == 25565 and not proxy:
        srv = await loop.run_in_executor(
            None, resolve_minecraft_srv_sync, host, min(timeout, 1.5), True
        )
        if srv:
            res.resolved_host, res.resolved_port = srv
            res.srv_used = True

    if not proxy:
        try:
            async with timeout_ctx(timeout):
                infos = await loop.getaddrinfo(
                    res.resolved_host, res.resolved_port, type=socket.SOCK_STREAM
                )
            if infos:
                res.resolved_ip = str(infos[0][4][0])
        except Exception as e:
            res.error = f"DNS Error: {e}"
            return res

    # 2. Modern 1.7+ SLP with coalesced Handshake+StatusRequest write
    try:
        t0 = time.perf_counter()
        if proxy:
            reader, writer = await open_socks5(
                proxy, res.resolved_host, res.resolved_port, timeout
            )
        else:
            reader, writer = await open_direct_tcp(
                res.resolved_host, res.resolved_port, timeout
            )
        res.tcp_latency_ms = (time.perf_counter() - t0) * 1000.0
        peer = writer.get_extra_info("peername")
        if peer and not res.resolved_ip:
            res.resolved_ip = str(peer[0])

        conn = BufferedMinecraftConn(reader, writer, timeout)
        try:
            burst = build_status_burst(host, res.resolved_port, protocol)
            await conn.send_raw(burst)
            pid, payload = await conn.recv()
            if pid != 0x00:
                raise ValueError(f"Unexpected status packet ID 0x{pid:02x}")
            str_len, off = decode_varint(payload)
            json_str = payload[off:off + str_len].decode("utf-8", errors="replace")
            data = json.loads(json_str)

            # Ping / Pong RTT
            try:
                nonce = random.getrandbits(63)
                tp0 = time.perf_counter()
                await conn.send(build_ping(nonce))
                ppid, _ = await conn.recv()
                if ppid == 0x01:
                    res.ping_latency_ms = (time.perf_counter() - tp0) * 1000.0
                else:
                    res.ping_latency_ms = res.tcp_latency_ms
            except Exception:
                res.ping_latency_ms = res.tcp_latency_ms

            _populate_java_result(res, data)
            return res
        finally:
            conn.close()
    except Exception as modern_err:
        # 3. Automatic Legacy 1.6 Ping fallback
        try:
            t0 = time.perf_counter()
            if proxy:
                reader, writer = await open_socks5(
                    proxy, res.resolved_host, res.resolved_port, timeout
                )
            else:
                reader, writer = await open_direct_tcp(
                    res.resolved_host, res.resolved_port, timeout
                )
            res.tcp_latency_ms = (time.perf_counter() - t0) * 1000.0
            try:
                async with timeout_ctx(timeout):
                    writer.write(b"\xFE\x01")
                    await writer.drain()
                    raw = await reader.read(4096)
                data = _parse_legacy_status_bytes(raw)
                res.ping_latency_ms = res.tcp_latency_ms
                res.legacy_fallback = True
                _populate_java_result(res, data)
                return res
            finally:
                writer.close()
        except Exception:
            res.error = f"{type(modern_err).__name__}: {modern_err}"
            return res


def _check_bedrock_sync(host: str, port: int, timeout: float) -> ServerStatusResult:
    res = ServerStatusResult(
        online=False,
        edition="bedrock",
        input_host=host,
        input_port=port,
        resolved_host=host,
        resolved_port=port,
    )
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)
        if not infos:
            res.error = "Unable to resolve host address"
            return res
        af, socktype, proto, _, sockaddr = infos[0]
        res.resolved_ip = str(sockaddr[0])

        guid = random.getrandbits(64)
        ts_ms = int(time.monotonic() * 1000) & 0x7FFFFFFFFFFFFFFF
        pkt = b"\x01" + struct.pack(">q", ts_ms) + RAKNET_MAGIC + struct.pack(">Q", guid)

        with socket.socket(af, socktype, proto) as sock:
            sock.settimeout(timeout)
            t0 = time.perf_counter()
            sock.sendto(pkt, sockaddr)
            resp, _ = sock.recvfrom(4096)
            rtt = (time.perf_counter() - t0) * 1000.0

        if len(resp) < 35 or resp[0] != 0x1C:
            res.error = "Invalid RakNet response"
            return res
        str_len = struct.unpack(">H", resp[33:35])[0]
        payload = resp[35:35 + str_len].decode("utf-8", errors="replace")
        parts = payload.split(";")

        res.online = True
        res.ping_latency_ms = rtt
        res.tcp_latency_ms = rtt
        edition_tag = parts[0] if len(parts) > 0 else "MCPE"
        motd1 = parts[1] if len(parts) > 1 else ""
        res.protocol = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else None
        ver_str = parts[3] if len(parts) > 3 else "Unknown"
        res.version_name = f"{edition_tag} {ver_str}".strip()
        res.players_online = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0
        res.players_max = int(parts[5]) if len(parts) > 5 and parts[5].isdigit() else 0
        motd2 = parts[7] if len(parts) > 7 else ""
        res.gamemode = parts[8] if len(parts) > 8 and parts[8] else None
        full_motd = f"{motd1}\n§7{motd2}".strip() if motd2 else motd1
        res.motd_segments = parse_motd_component(full_motd)
        res.motd_plain = segments_to_plain(res.motd_segments)
        res.motd_html = segments_to_html(res.motd_segments)
        res.raw_json = {"raw_pong": payload, "fields": parts}
        return res
    except Exception as e:
        res.error = f"{type(e).__name__}: {e}"
        return res


async def check_bedrock_server_status(
    host: str, port: int = 19132, timeout: float = 5.0
) -> ServerStatusResult:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _check_bedrock_sync, host, port, timeout)


async def check_server_status(
    address: str,
    port: Optional[int] = None,
    edition: str = "java",
    timeout: float = 5.0,
    protocol: int = DEFAULT_PROTOCOL,
    resolve_srv: bool = True,
    proxy: Optional[str] = None,
) -> ServerStatusResult:
    default_p = 19132 if edition == "bedrock" else 25565
    host, parsed_port, explicit = parse_host_port(address, port or default_p)
    final_port = parsed_port if explicit else (port or default_p)

    if edition == "bedrock":
        return await check_bedrock_server_status(host, final_port, timeout)

    return await check_java_server_status(
        host=host,
        port=final_port,
        timeout=timeout,
        protocol=protocol,
        resolve_srv=resolve_srv and not explicit,
        proxy=proxy,
    )


async def check_servers_batch(
    targets: list[tuple[str, Optional[int], str]],
    timeout: float = 4.0,
    resolve_srv: bool = True,
) -> list[ServerStatusResult]:
    """Ping multiple Minecraft servers concurrently (used by Watchlist)."""
    coros = [
        check_server_status(
            address=addr,
            port=port,
            edition=edition,
            timeout=timeout,
            resolve_srv=resolve_srv,
        )
        for addr, port, edition in targets
    ]
    return list(await asyncio.gather(*coros))
