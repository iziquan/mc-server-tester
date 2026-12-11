"""Pure-stdlib DNS SRV resolver (_minecraft._tcp.<host>) with TTL cache & Windows DNS detection."""
from __future__ import annotations

import ipaddress
import os
import random
import socket
import struct
import sys
import threading
import time
from typing import Optional

_SRV_CACHE_LOCK = threading.Lock()
_SRV_CACHE: dict[str, tuple[float, Optional[tuple[str, int]]]] = {}
_DNS_SERVERS_CACHE: Optional[list[str]] = None


def parse_host_port(address: str, default_port: int = 25565) -> tuple[str, int, bool]:
    """Parse host or host:port into (host, port, explicit_port)."""
    addr = address.strip()
    if not addr:
        raise ValueError("Host cannot be empty")
    if addr.startswith("[") and "]" in addr:
        end = addr.index("]")
        host = addr[1:end]
        rest = addr[end + 1:]
        if rest.startswith(":") and rest[1:].isdigit():
            return host, int(rest[1:]), True
        return host, default_port, False
    if addr.count(":") == 1:
        h, p = addr.rsplit(":", 1)
        if p.isdigit():
            return h.strip(), int(p), True
    return addr, default_port, False


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _detect_system_dns_servers() -> list[str]:
    global _DNS_SERVERS_CACHE
    if _DNS_SERVERS_CACHE is not None:
        return _DNS_SERVERS_CACHE

    servers: list[str] = []
    if sys.platform == "win32":
        try:
            import winreg

            base_key = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_key) as root:
                count = winreg.QueryInfoKey(root)[0]
                for idx in range(count):
                    sub_name = winreg.EnumKey(root, idx)
                    with winreg.OpenKey(root, sub_name) as sub:
                        for val_name in ("NameServer", "DhcpNameServer"):
                            try:
                                raw, _ = winreg.QueryValueEx(sub, val_name)
                                if isinstance(raw, str) and raw.strip():
                                    for token in raw.replace(",", " ").split():
                                        if _is_ip_literal(token) and ":" not in token and token not in servers:
                                            servers.append(token)
                            except OSError:
                                continue
        except Exception:
            pass
    elif os.path.exists("/etc/resolv.conf"):
        try:
            with open("/etc/resolv.conf", encoding="utf-8", errors="ignore") as f:
                for ln in f:
                    if ln.strip().startswith("nameserver"):
                        parts = ln.split()
                        if len(parts) >= 2 and _is_ip_literal(parts[1]) and ":" not in parts[1]:
                            if parts[1] not in servers:
                                servers.append(parts[1])
        except OSError:
            pass

    for fallback in ("1.1.1.1", "8.8.8.8"):
        if fallback not in servers:
            servers.append(fallback)
    _DNS_SERVERS_CACHE = servers[:3]
    return _DNS_SERVERS_CACHE


def _decode_dns_name(packet: bytes, offset: int) -> tuple[str, int]:
    labels: list[str] = []
    jumped = False
    orig_offset = offset
    hops = 0
    while True:
        if offset >= len(packet) or hops > 32:
            break
        length = packet[offset]
        if length == 0:
            offset += 1
            if not jumped:
                orig_offset = offset
            break
        if (length & 0xC0) == 0xC0:
            if offset + 1 >= len(packet):
                break
            ptr = ((length & 0x3F) << 8) | packet[offset + 1]
            if not jumped:
                orig_offset = offset + 2
                jumped = True
            offset = ptr
            hops += 1
            continue
        offset += 1
        labels.append(packet[offset:offset + length].decode("ascii", errors="ignore"))
        offset += length
    return ".".join(labels), orig_offset


def resolve_minecraft_srv_sync(
    host: str, timeout: float = 1.5, use_cache: bool = True
) -> Optional[tuple[str, int]]:
    """Resolve _minecraft._tcp.<host> SRV record with TTL caching."""
    clean_host = host.strip().rstrip(".").lower()
    if not clean_host or clean_host == "localhost" or _is_ip_literal(clean_host):
        return None

    now = time.monotonic()
    if use_cache:
        with _SRV_CACHE_LOCK:
            cached = _SRV_CACHE.get(clean_host)
            if cached and cached[0] > now:
                return cached[1]

    qname_str = f"_minecraft._tcp.{clean_host}"
    qname = bytearray()
    for part in qname_str.split("."):
        if not part or len(part) > 63:
            return None
        enc = part.encode("idna")
        qname.append(len(enc))
        qname.extend(enc)
    qname.append(0)

    txid = random.randint(0, 0xFFFF)
    query = (
        struct.pack(">HHHHHH", txid, 0x0100, 1, 0, 0, 0)
        + bytes(qname)
        + struct.pack(">HH", 33, 1)
    )

    result: Optional[tuple[str, int]] = None
    ttl = 60.0

    for ns in _detect_system_dns_servers():
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(timeout)
                sock.sendto(query, (ns, 53))
                resp, _ = sock.recvfrom(2048)
            if len(resp) < 12:
                continue
            rid, flags, qdcount, ancount, _, _ = struct.unpack(">HHHHHH", resp[:12])
            if rid != txid or (flags & 0x000F) != 0:
                break
            if ancount == 0:
                break
            off = 12
            for _ in range(qdcount):
                _, off = _decode_dns_name(resp, off)
                off += 4
            best: Optional[tuple[int, int, str, int, int]] = None
            for _ in range(ancount):
                _, off = _decode_dns_name(resp, off)
                if off + 10 > len(resp):
                    break
                rtype, _, rttl, rdlen = struct.unpack(">HHIH", resp[off:off + 10])
                off += 10
                rdata_end = off + rdlen
                if rtype == 33 and off + 6 <= rdata_end:
                    prio, weight, port = struct.unpack(">HHH", resp[off:off + 6])
                    target, _ = _decode_dns_name(resp, off + 6)
                    target = target.rstrip(".")
                    if target and target != ".":
                        cand = (prio, -weight, target, port, max(15, min(300, rttl)))
                        if best is None or cand < best:
                            best = cand
                off = rdata_end
            if best:
                result = (best[2], best[3])
                ttl = float(best[4])
            break
        except OSError:
            continue

    if use_cache:
        with _SRV_CACHE_LOCK:
            _SRV_CACHE[clean_host] = (time.monotonic() + ttl, result)
    return result
