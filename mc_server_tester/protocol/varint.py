"""Fast Minecraft VarInt encoding, decoding, and packet framing."""
from __future__ import annotations

# Pre-encoded 1-byte VarInts for common small lengths/IDs (0..127)
_SMALL_VARINTS: tuple[bytes, ...] = tuple(bytes([i]) for i in range(128))


def encode_varint(value: int) -> bytes:
    if 0 <= value < 128:
        return _SMALL_VARINTS[value]
    value &= 0xFFFFFFFF
    out = bytearray()
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def decode_varint(buf: bytes | bytearray | memoryview, offset: int = 0) -> tuple[int, int]:
    num = 0
    shift = 0
    i = offset
    n = len(buf)
    while True:
        if i >= n:
            raise ValueError("truncated varint")
        b = buf[i]
        i += 1
        num |= (b & 0x7F) << shift
        if not (b & 0x80):
            if num & 0x80000000:
                num -= 0x100000000
            return num, i
        shift += 7
        if shift > 35:
            raise ValueError("varint too big")


def frame(payload: bytes) -> bytes:
    return encode_varint(len(payload)) + payload
