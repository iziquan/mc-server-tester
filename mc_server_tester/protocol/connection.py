"""High-performance buffered Minecraft packet stream reader/writer."""
from __future__ import annotations

import asyncio
import zlib
from contextlib import asynccontextmanager

from .varint import decode_varint, encode_varint, frame

_HAS_ASYNCIO_TIMEOUT = hasattr(asyncio, "timeout")


@asynccontextmanager
async def timeout_ctx(seconds: float):
    """Zero-overhead asyncio.timeout on Python 3.11+, safe fallback on older versions."""
    if _HAS_ASYNCIO_TIMEOUT:
        async with asyncio.timeout(seconds):
            yield
    else:
        yield


class BufferedMinecraftConn:
    """
    Buffered async Minecraft packet connection.

    Eliminates per-byte readexactly(1) + wait_for() overhead by reading chunks
    into an internal bytearray buffer and parsing VarInts directly in memory.
    """

    __slots__ = ("reader", "writer", "timeout", "threshold", "_buf", "_pos")

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        timeout: float,
    ) -> None:
        self.reader = reader
        self.writer = writer
        self.timeout = timeout
        self.threshold = -1  # -1 = compression disabled
        self._buf = bytearray()
        self._pos = 0

    def _compact(self) -> None:
        if self._pos >= len(self._buf):
            self._buf.clear()
            self._pos = 0
        elif self._pos > 4096:
            del self._buf[:self._pos]
            self._pos = 0

    async def _fill(self) -> None:
        chunk = await self.reader.read(4096)
        if not chunk:
            raise EOFError("connection closed by peer")
        self._buf.extend(chunk)

    async def _read_varint(self) -> int:
        num = 0
        shift = 0
        while True:
            if self._pos >= len(self._buf):
                self._buf.clear()
                self._pos = 0
                await self._fill()
            b = self._buf[self._pos]
            self._pos += 1
            num |= (b & 0x7F) << shift
            if not (b & 0x80):
                if num & 0x80000000:
                    num -= 0x100000000
                return num
            shift += 7
            if shift > 35:
                raise ValueError("varint too big")

    async def _read_exact(self, length: int) -> bytes:
        avail = len(self._buf) - self._pos
        if avail >= length:
            start = self._pos
            self._pos = start + length
            out = bytes(self._buf[start:self._pos])
            self._compact()
            return out

        while len(self._buf) - self._pos < length:
            await self._fill()
        start = self._pos
        self._pos = start + length
        out = bytes(self._buf[start:self._pos])
        self._compact()
        return out

    async def send_raw(self, raw_frames: bytes) -> None:
        """Write pre-framed / coalesced packet bytes in a single syscall."""
        self.writer.write(raw_frames)
        if _HAS_ASYNCIO_TIMEOUT:
            async with asyncio.timeout(self.timeout):
                await self.writer.drain()
        else:
            await asyncio.wait_for(self.writer.drain(), self.timeout)

    async def send(self, payload: bytes) -> None:
        if self.threshold >= 0:
            if len(payload) >= self.threshold:
                body = encode_varint(len(payload)) + zlib.compress(payload)
            else:
                body = b"\x00" + payload
        else:
            body = payload
        await self.send_raw(frame(body))

    async def recv(self) -> tuple[int, bytes]:
        async def _recv_inner() -> tuple[int, bytes]:
            length = await self._read_varint()
            if length <= 0 or length > (1 << 22):
                raise ValueError(f"bad packet length {length}")
            data = await self._read_exact(length)
            if self.threshold >= 0:
                dlen, off = decode_varint(data)
                data = data[off:] if dlen == 0 else zlib.decompress(data[off:])
            pid, off = decode_varint(data)
            return pid, data[off:]

        if _HAS_ASYNCIO_TIMEOUT:
            async with asyncio.timeout(self.timeout):
                return await _recv_inner()
        return await asyncio.wait_for(_recv_inner(), self.timeout)

    def close(self) -> None:
        try:
            self.writer.close()
        except Exception:
            pass
