"""Minecraft packet builders with pre-framed coalescing support."""
from __future__ import annotations

import hashlib
import random
import string
import struct

from ..models import DEFAULT_PROTOCOL
from .varint import encode_varint, frame

_ALPHABET = string.ascii_letters + string.digits + "_"
_STATUS_REQUEST_FRAME = frame(b"\x00")


def build_handshake(host: str, port: int, next_state: int, protocol: int) -> bytes:
    h = host.encode("utf-8")
    return (
        b"\x00"
        + encode_varint(protocol)
        + encode_varint(len(h))
        + h
        + int(port).to_bytes(2, "big")
        + encode_varint(next_state)
    )


def build_status_request() -> bytes:
    return b"\x00"


def build_status_burst(host: str, port: int, protocol: int) -> bytes:
    """Pre-built coalesced frame: Handshake(status) + StatusRequest in 1 buffer."""
    return frame(build_handshake(host, port, 1, protocol)) + _STATUS_REQUEST_FRAME


def build_ping(payload_int: int) -> bytes:
    return b"\x01" + struct.pack(">q", payload_int)


def offline_player_uuid_bytes(name: str) -> bytes:
    raw = bytearray(hashlib.md5(f"OfflinePlayer:{name}".encode("utf-8")).digest())
    raw[6] = (raw[6] & 0x0F) | 0x30  # UUID v3
    raw[8] = (raw[8] & 0x3F) | 0x80  # RFC 4122 variant
    return bytes(raw)


def build_login_start(name: str, protocol: int = DEFAULT_PROTOCOL) -> bytes:
    clean_name = name[:16]
    n = clean_name.encode("utf-8")
    base = b"\x00" + encode_varint(len(n)) + n
    if protocol >= 764:        # 1.20.2 - 1.21.x
        return base + offline_player_uuid_bytes(clean_name)
    if protocol >= 761:        # 1.19.3 - 1.20.1
        return base + b"\x01" + offline_player_uuid_bytes(clean_name)
    if protocol == 760:        # 1.19.1 - 1.19.2
        return base + b"\x00\x01" + offline_player_uuid_bytes(clean_name)
    if protocol == 759:        # 1.19
        return base + b"\x00"
    return base                # <= 1.18.2


def random_name(length: int = 10) -> str:
    length = max(3, min(16, length))
    return "".join(random.choices(_ALPHABET, k=length))
