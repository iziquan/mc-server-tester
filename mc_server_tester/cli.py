"""Command-line interface for mc-server-tester (100% Python stdlib)."""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
from typing import Optional

from . import __app_name__, __version__
from .core.engine import MODES, run
from .core.stats import Stats
from .core.status_checker import check_server_status
from .models import DEFAULT_PROTOCOL, ServerStatusResult, StressConfig
from .protocol.dns_srv import parse_host_port


def print_status_cli(res: ServerStatusResult, output_path: Optional[str] = None) -> None:
    print("\n" + "=" * 64)
    print(f"MINECRAFT SERVER STATUS ({res.edition.upper()})")
    print("=" * 64)
    print(f"  Target      : {res.input_host}:{res.input_port}")
    srv_tag = " (qua DNS SRV)" if res.srv_used else ""
    ip_tag = f" [{res.resolved_ip}]" if res.resolved_ip else ""
    print(f"  Resolved    : {res.resolved_host}:{res.resolved_port}{ip_tag}{srv_tag}")
    print(f"  Status      : {'ONLINE' if res.online else 'OFFLINE'}")
    if res.online:
        lat_parts = []
        if res.ping_latency_ms is not None:
            lat_parts.append(f"ping={res.ping_latency_ms:.1f} ms")
        if res.tcp_latency_ms is not None:
            lat_parts.append(f"connect={res.tcp_latency_ms:.1f} ms")
        print(f"  Latency     : {', '.join(lat_parts) or 'N/A'}")
        proto_str = f" (protocol {res.protocol})" if res.protocol is not None else ""
        legacy_tag = " [Legacy Fallback]" if res.legacy_fallback else ""
        print(f"  Version     : {res.version_name}{proto_str}{legacy_tag}")
        print(f"  Players     : {res.players_online:,} / {res.players_max:,}")
        if res.gamemode:
            print(f"  Gamemode    : {res.gamemode}")
        if res.mod_info:
            print(f"  Mods        : {res.mod_info}")
        if res.enforces_secure_chat is not None:
            print(f"  Secure Chat : {'Yes' if res.enforces_secure_chat else 'No'}")
        print(f"  Favicon     : {'Có (64x64 PNG)' if res.favicon_b64 else 'Không'}")
        if res.motd_plain:
            print("  MOTD        :")
            for ln in res.motd_plain.splitlines():
                print(f"    {ln}")
        if res.players_sample:
            names = ", ".join(p["name"] for p in res.players_sample[:15])
            print(f"  Sample      : {names}")
    else:
        print(f"  Error       : {res.error or 'Unknown error'}")
    print("=" * 64)

    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(res.to_dict(), f, ensure_ascii=False, indent=2)
        print(f"  Đã ghi kết quả JSON vào {output_path}")


def print_summary(stats: Stats, cfg: StressConfig) -> None:
    el = stats.elapsed()
    p50, p95, p99 = stats.percentiles_triple()
    print("\n" + "=" * 64)
    print("KẾT QUẢ STRESS TEST")
    print("=" * 64)
    print(f"  target      : {cfg.host}:{cfg.port}  mode={cfg.mode}")
    print(f"  concurrency : {cfg.concurrency}   duration: {el:.2f}s")
    print(f"  attempts    : {stats.attempts:,}")
    print(f"  ok / fail   : {stats.ok:,} / {stats.fail:,}")
    if el > 0:
        print(f"  avg rate    : {stats.attempts / el:,.0f} req/s (ok: {stats.ok / el:,.0f}/s)")
    print(
        f"  latency ms  : avg={stats.hist.avg_ms:.1f}  "
        f"p50={p50:.1f}  p95={p95:.1f}  p99={p99:.1f}  max={stats.hist.max_ms:.1f}"
    )
    if stats.errors:
        print("  errors      :")
        for k, v in stats.errors.most_common(10):
            print(f"      {k:<28} {v:,}")
    print("=" * 64)

    if cfg.output:
        with open(cfg.output, "w", encoding="utf-8") as f:
            json.dump(stats.summary_dict(cfg), f, ensure_ascii=False, indent=2)
        print(f"  Đã ghi {cfg.output}")


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mc-server-tester",
        description=f"{__app_name__} v{__version__} - Minecraft Server Status Checker & Load Tester (chỉ dùng cho server được phép).",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--gui", action="store_true", help="mở giao diện đồ họa PyQt6 hiện đại")
    p.add_argument("--check", action="store_true", help="kiểm tra trạng thái Minecraft Server")
    p.add_argument("--bedrock", action="store_true", help="dùng giao thức Bedrock RakNet UDP khi --check")
    p.add_argument("--no-srv", action="store_true", help="tắt tự động tra cứu DNS SRV khi --check")

    p.add_argument("-H", "--host", default=None, help="host/IP server (hoặc host:port)")
    p.add_argument("-p", "--port", type=int, default=None, help="port server (mặc định 25565 Java / 19132 Bedrock)")
    p.add_argument("-c", "--concurrency", type=int, default=100, help="số kết nối song song")
    p.add_argument("-d", "--duration", type=float, default=30, help="giây (0 = vô hạn)")
    p.add_argument("-m", "--mode", choices=list(MODES), default="status")
    p.add_argument("--rate", type=float, default=0, help="giới hạn req/s toàn cục (0 = không giới hạn)")
    p.add_argument("--ramp", type=float, default=0, help="giây để tăng dần tới full concurrency")
    p.add_argument("--timeout", type=float, default=5.0, help="timeout mỗi thao tác (giây)")
    p.add_argument("--protocol", type=int, default=DEFAULT_PROTOCOL, help="protocol version (-1 = unknown)")
    p.add_argument("--fake-host", default=None, help="hostname gửi trong handshake (mặc định = host)")
    p.add_argument("--name-len", type=int, default=10, help="độ dài tên random khi login")
    p.add_argument("--hold", type=float, default=0, help="mode tcp: giữ kết nối N giây")
    p.add_argument("--junk", type=int, default=0, help="mode tcp: gửi N byte random")
    p.add_argument("--ping", action="store_true", help="mode status: gửi thêm ping/pong")
    p.add_argument("--proxy-file", default=None, help="file SOCKS5, mỗi dòng host:port")
    p.add_argument("--interval", type=float, default=2.0, help="chu kỳ in thống kê (giây)")
    p.add_argument("--output", default=None, help="ghi kết quả JSON")
    return p


def _load_proxies(proxy_file: Optional[str], parser: argparse.ArgumentParser) -> list[str]:
    if not proxy_file:
        return []
    with open(proxy_file, encoding="utf-8") as f:
        proxies = [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
    if not proxies:
        parser.error("--proxy-file rỗng")
    return proxies


def main(argv: Optional[list[str]] = None) -> int:
    raw_args = sys.argv[1:] if argv is None else argv
    if not raw_args:
        from .gui import launch_gui

        return launch_gui()

    parser = build_arg_parser()
    args = parser.parse_args(raw_args)

    if args.gui:
        from .gui import launch_gui

        return launch_gui()

    if not args.host:
        parser.error("Cần truyền -H/--host (hoặc chạy không tham số / --gui để mở giao diện)")

    proxies = _load_proxies(args.proxy_file, parser)

    if args.check:
        edition = "bedrock" if args.bedrock else "java"
        proxy = random.choice(proxies) if proxies else None
        res = asyncio.run(
            check_server_status(
                address=args.host,
                port=args.port,
                edition=edition,
                timeout=args.timeout,
                protocol=args.protocol,
                resolve_srv=not args.no_srv,
                proxy=proxy,
            )
        )
        print_status_cli(res, args.output)
        return 0 if res.online else 1

    default_p = args.port if args.port is not None else 25565
    host, parsed_port, explicit = parse_host_port(args.host, default_p)
    final_port = parsed_port if explicit else default_p

    if args.concurrency < 1:
        parser.error("--concurrency phải >= 1")

    cfg = StressConfig(
        host=host,
        port=final_port,
        concurrency=args.concurrency,
        duration=args.duration,
        mode=args.mode,
        rate=args.rate,
        ramp=args.ramp,
        timeout=args.timeout,
        protocol=args.protocol,
        fake_host=args.fake_host or host,
        name_len=args.name_len,
        hold=args.hold,
        junk=args.junk,
        ping=args.ping,
        proxies=proxies,
        interval=args.interval,
        output=args.output,
    )

    print(
        f"{__app_name__} v{__version__} -> {cfg.host}:{cfg.port} | mode={cfg.mode} | "
        f"c={cfg.concurrency} | d={cfg.duration}s | rate={cfg.rate or 'unlimited'}"
    )
    try:
        stats = asyncio.run(run(cfg))
        print_summary(stats, cfg)
    except KeyboardInterrupt:
        pass
    return 0
