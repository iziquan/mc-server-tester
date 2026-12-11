"""Minecraft protocol utilities."""

from .connection import BufferedMinecraftConn
from .dns_srv import parse_host_port, resolve_minecraft_srv_sync
from .motd import parse_motd_component, segments_to_html, segments_to_plain
from .packets import (
    build_handshake,
    build_login_start,
    build_ping,
    build_status_burst,
    build_status_request,
    offline_player_uuid_bytes,
    random_name,
)
from .varint import decode_varint, encode_varint, frame

__all__ = [
    "BufferedMinecraftConn",
    "build_handshake",
    "build_login_start",
    "build_ping",
    "build_status_burst",
    "build_status_request",
    "decode_varint",
    "encode_varint",
    "frame",
    "offline_player_uuid_bytes",
    "parse_host_port",
    "parse_motd_component",
    "random_name",
    "resolve_minecraft_srv_sync",
    "segments_to_html",
    "segments_to_plain",
]
