"""Data models and protocol constants shared across protocol, core, CLI, and GUI."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any, Optional

DEFAULT_PROTOCOL = 767  # Minecraft 1.21
RAKNET_MAGIC = bytes.fromhex("00ffff00fefefefefdfdfdfd12345678")
DEFAULT_THREADS = min(4, max(1, (os.cpu_count() or 2) // 2))

PROTOCOL_PRESETS: list[tuple[str, int]] = [
    ("1.21.4 (769)", 769),
    ("1.21.2-1.21.3 (768)", 768),
    ("Auto / 1.21 (767)", 767),
    ("1.20.5-1.20.6 (766)", 766),
    ("1.20.3-1.20.4 (765)", 765),
    ("1.20.2 (764)", 764),
    ("1.20-1.20.1 (763)", 763),
    ("1.19.4 (762)", 762),
    ("1.18.2 (758)", 758),
    ("1.16.5 (754)", 754),
    ("1.12.2 (340)", 340),
    ("1.8.9 (47)", 47),
    ("Unknown (-1, Status only)", -1),
]

STRESS_MODES: tuple[str, ...] = ("status", "login", "tcp", "legacy")
LOAD_PROFILES: tuple[str, ...] = ("constant", "step", "spike", "wave")


@dataclass(slots=True)
class MotdSegment:
    text: str
    color: str = "#E2E8F0"
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strikethrough: bool = False


@dataclass(slots=True)
class StressConfig:
    host: str = "127.0.0.1"
    port: int = 25565
    concurrency: int = 100
    duration: float = 30.0
    mode: str = "status"
    profile: str = "constant"
    threads: int = 1
    rate: float = 0.0
    ramp: float = 0.0
    timeout: float = 5.0
    protocol: int = DEFAULT_PROTOCOL
    fake_host: str = ""
    name_len: int = 10
    hold: float = 0.0
    junk: int = 0
    ping: bool = False
    proxies: list[str] = field(default_factory=list)
    interval: float = 0.5
    output: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.fake_host:
            self.fake_host = self.host
        if self.threads < 1:
            self.threads = 1
        if self.profile not in LOAD_PROFILES:
            self.profile = "constant"


@dataclass(slots=True)
class TickSnapshot:
    elapsed: float
    rps: float
    ok_rps: float
    attempts: int
    ok: int
    fail: int
    p50: float
    p95: float
    p99: float
    avg_ms: float
    active_workers: int
    phase: str
    errors: dict[str, int]
    line: str


@dataclass
class ServerStatusResult:
    online: bool
    edition: str = "java"  # "java" | "bedrock"
    input_host: str = ""
    input_port: int = 25565
    resolved_host: str = ""
    resolved_ip: str = ""
    resolved_port: int = 25565
    srv_used: bool = False
    legacy_fallback: bool = False
    tcp_latency_ms: Optional[float] = None
    ping_latency_ms: Optional[float] = None
    version_name: str = ""
    protocol: Optional[int] = None
    players_online: int = 0
    players_max: int = 0
    players_sample: list[dict[str, str]] = field(default_factory=list)
    motd_plain: str = ""
    motd_html: str = ""
    motd_segments: list[MotdSegment] = field(default_factory=list)
    favicon_b64: Optional[str] = None
    enforces_secure_chat: Optional[bool] = None
    mod_info: Optional[str] = None
    gamemode: Optional[str] = None
    raw_json: dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    checked_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "online": self.online,
            "edition": self.edition,
            "target": f"{self.input_host}:{self.input_port}",
            "resolved": {
                "host": self.resolved_host,
                "ip": self.resolved_ip,
                "port": self.resolved_port,
                "srv": self.srv_used,
                "legacy_fallback": self.legacy_fallback,
            },
            "latency_ms": {
                "connect": round(self.tcp_latency_ms, 2) if self.tcp_latency_ms is not None else None,
                "ping": round(self.ping_latency_ms, 2) if self.ping_latency_ms is not None else None,
            },
            "version": {
                "name": self.version_name,
                "protocol": self.protocol,
            },
            "players": {
                "online": self.players_online,
                "max": self.players_max,
                "sample": self.players_sample,
            },
            "motd": self.motd_plain,
            "enforces_secure_chat": self.enforces_secure_chat,
            "mod_info": self.mod_info,
            "gamemode": self.gamemode,
            "has_favicon": bool(self.favicon_b64),
            "error": self.error,
            "raw": self.raw_json,
        }
