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
from .models import (
    DEFAULT_PROTOCOL,
    DEFAULT_THREADS,
    LOAD_PROFILES,
    ServerStatusResult,
    StressConfig,
)
from .presets import BENCHMARK_PRESETS, PRESET_BY_KEY, get_preset
from .protocol.dns_srv import parse_host_port


def print_presets_cli() -> None:
    print("\n" + "=" * 86)
    print(f"BUILT-IN BENCHMARK PRESETS ({__app_name__} v{__version__})")
    print("=" * 86)
    for p in BENCHMARK_PRESETS:
        rate_s = f"{p.rate:,.0f}/s" if p.rate > 0 else "max"
        print(
            f"  {p.key:<20} | mode={p.mode:<6} profile={p.profile:<8} "
            f"threads={p.threads} c={p.concurrency:<4} d={p.duration:.0f}s rate={rate_s}"
        )
        print(f"    -> {p.description}")
    print("=" * 86)


def print_status_cli(res: ServerStatusResult, output_path: Optional[str] = None) -> None:
    print("\n" + "=" * 64)
    print(f"MINECRAFT SERVER STATUS ({res.edition.upper()})")
    print("=" * 64)
    print(f"  Target      : {res.input_host}:{res.input_port}")
    srv_tag = " (via DNS SRV)" if res.srv_used else ""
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
        print(f"  Favicon     : {'Yes (64x64 PNG)' if res.favicon_b64 else 'No'}")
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
        print(f"  Saved JSON report to {output_path}")


def print_summary(stats: Stats, cfg: StressConfig) -> None:
    el = stats.elapsed()
    p50, p95, p99 = stats.percentiles_triple()
    print("\n" + "=" * 64)
    print("BENCHMARK SUMMARY")
    print("=" * 64)
    print(f"  target      : {cfg.host}:{cfg.port}  mode={cfg.mode}  profile={cfg.profile}")
    print(f"  workers     : threads={cfg.threads}   concurrency={cfg.concurrency}   duration={el:.2f}s")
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
        print(f"  Saved JSON report to {cfg.output}")


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mc-server-tester",
        description=f"{__app_name__} v{__version__} - Minecraft Server Status Checker & Multi-Core Load Benchmark.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--gui", action="store_true", help="launch the modern PyQt6 GUI")
    p.add_argument("--check", action="store_true", help="check Minecraft server status")
    p.add_argument("--bedrock", action="store_true", help="use Bedrock RakNet UDP when --check is set")
    p.add_argument("--no-srv", action="store_true", help="disable automatic DNS SRV lookup when --check is set")

    p.add_argument(
        "--preset",
        choices=list(PRESET_BY_KEY),
        default=None,
        help="load a built-in benchmark preset (individual CLI flags override preset values)",
    )
    p.add_argument("--list-presets", action="store_true", help="list all built-in benchmark presets and exit")

    p.add_argument("-H", "--host", default=None, help="server host/IP (or host:port)")
    p.add_argument("-p", "--port", type=int, default=None, help="server port (default 25565 Java / 19132 Bedrock)")
    p.add_argument("-c", "--concurrency", type=int, default=None, help="concurrent workers (default 100)")
    p.add_argument("-d", "--duration", type=float, default=None, help="duration in seconds (0 = unlimited, default 30)")
    p.add_argument("-m", "--mode", choices=list(MODES), default=None, help="benchmark mode (default status)")
    p.add_argument(
        "--profile",
        choices=list(LOAD_PROFILES),
        default=None,
        help="load pacing algorithm: constant, step, spike, wave (default constant)",
    )
    p.add_argument("-t", "--threads", type=int, default=None, help=f"parallel asyncio event-loop threads (default {DEFAULT_THREADS})")
    p.add_argument("--rate", type=float, default=None, help="global req/s limit (0 = unlimited)")
    p.add_argument("--ramp", type=float, default=None, help="seconds to ramp up concurrency")
    p.add_argument("--timeout", type=float, default=None, help="per-operation timeout in seconds (default 5.0)")
    p.add_argument("--protocol", type=int, default=DEFAULT_PROTOCOL, help="Minecraft protocol version (-1 = unknown)")
    p.add_argument("--fake-host", default=None, help="hostname sent inside handshake packet (default = host)")
    p.add_argument("--name-len", type=int, default=None, help="random username length in login mode (default 10)")
    p.add_argument("--hold", type=float, default=None, help="tcp mode: hold connection open for N seconds")
    p.add_argument("--junk", type=int, default=None, help="tcp mode: send N random payload bytes")
    p.add_argument("--ping", action="store_true", default=None, help="status mode: follow up with Ping/Pong packet")
    p.add_argument("--proxy-file", default=None, help="SOCKS5 proxy file, one host:port per line")
    p.add_argument("--interval", type=float, default=2.0, help="stats reporting interval in seconds")
    p.add_argument("--output", default=None, help="export JSON report to file path")
    return p


def _load_proxies(proxy_file: Optional[str], parser: argparse.ArgumentParser) -> list[str]:
    if not proxy_file:
        return []
    with open(proxy_file, encoding="utf-8") as f:
        proxies = [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
    if not proxies:
        parser.error("--proxy-file is empty")
    return proxies


def main(argv: Optional[list[str]] = None) -> int:
    raw_args = sys.argv[1:] if argv is None else argv
    if not raw_args:
        from .gui import launch_gui

        return launch_gui()

    parser = build_arg_parser()
    args = parser.parse_args(raw_args)

    if args.list_presets:
        print_presets_cli()
        return 0

    if args.gui:
        from .gui import launch_gui

        return launch_gui()

    if not args.host:
        parser.error("Missing -H/--host (or run with no arguments / --gui to launch the GUI)")

    proxies = _load_proxies(args.proxy_file, parser)

    if args.check:
        edition = "bedrock" if args.bedrock else "java"
        proxy = random.choice(proxies) if proxies else None
        res = asyncio.run(
            check_server_status(
                address=args.host,
                port=args.port,
                edition=edition,
                timeout=args.timeout if args.timeout is not None else 5.0,
                protocol=args.protocol,
                resolve_srv=not args.no_srv,
                proxy=proxy,
            )
        )
        print_status_cli(res, args.output)
        return 0 if res.online else 1

    preset = get_preset(args.preset) if args.preset else None

    default_p = args.port if args.port is not None else 25565
    host, parsed_port, explicit = parse_host_port(args.host, default_p)
    final_port = parsed_port if explicit else default_p

    conc = args.concurrency if args.concurrency is not None else (preset.concurrency if preset else 100)
    if conc < 1:
        parser.error("--concurrency must be >= 1")

    dur = args.duration if args.duration is not None else (preset.duration if preset else 30.0)
    mode = args.mode if args.mode is not None else (preset.mode if preset else "status")
    profile = args.profile if args.profile is not None else (preset.profile if preset else "constant")
    threads = args.threads if args.threads is not None else (preset.threads if preset else DEFAULT_THREADS)
    rate = args.rate if args.rate is not None else (preset.rate if preset else 0.0)
    ramp = args.ramp if args.ramp is not None else (preset.ramp if preset else 0.0)
    timeout = args.timeout if args.timeout is not None else (preset.timeout if preset else 5.0)
    name_len = args.name_len if args.name_len is not None else (preset.name_len if preset else 10)
    hold = args.hold if args.hold is not None else (preset.hold if preset else 0.0)
    junk = args.junk if args.junk is not None else (preset.junk if preset else 0)
    ping = bool(args.ping) if args.ping is not None else (preset.ping if preset else False)

    cfg = StressConfig(
        host=host,
        port=final_port,
        concurrency=conc,
        duration=dur,
        mode=mode,
        profile=profile,
        threads=max(1, threads),
        rate=rate,
        ramp=ramp,
        timeout=timeout,
        protocol=args.protocol,
        fake_host=args.fake_host or host,
        name_len=name_len,
        hold=hold,
        junk=junk,
        ping=ping,
        proxies=proxies,
        interval=args.interval,
        output=args.output,
    )

    preset_tag = f" | preset={preset.key}" if preset else ""
    print(
        f"{__app_name__} v{__version__} -> {cfg.host}:{cfg.port}{preset_tag} | "
        f"mode={cfg.mode} | profile={cfg.profile} | threads={cfg.threads} | "
        f"c={cfg.concurrency} | d={cfg.duration}s | rate={cfg.rate or 'unlimited'}"
    )
    try:
        stats = asyncio.run(run(cfg))
        print_summary(stats, cfg)
    except KeyboardInterrupt:
        pass
    return 0
