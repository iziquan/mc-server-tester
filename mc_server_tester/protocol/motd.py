"""Minecraft Chat Component & legacy section-code MOTD parser (Plain + Rich HTML)."""
from __future__ import annotations

import html
import re
import string
from typing import Any

from ..models import MotdSegment

MC_COLOR_MAP: dict[str, str] = {
    "0": "#000000",
    "1": "#0000AA",
    "2": "#00AA00",
    "3": "#00AAAA",
    "4": "#AA0000",
    "5": "#AA00AA",
    "6": "#FFAA00",
    "7": "#AAAAAA",
    "8": "#555555",
    "9": "#5555FF",
    "a": "#55FF55",
    "b": "#55FFFF",
    "c": "#FF5555",
    "d": "#FF55FF",
    "e": "#FFFF55",
    "f": "#FFFFFF",
}

MC_NAMED_COLORS: dict[str, str] = {
    "black": "#000000",
    "dark_blue": "#0000AA",
    "dark_green": "#00AA00",
    "dark_aqua": "#00AAAA",
    "dark_red": "#AA0000",
    "dark_purple": "#AA00AA",
    "gold": "#FFAA00",
    "gray": "#AAAAAA",
    "dark_gray": "#555555",
    "blue": "#5555FF",
    "green": "#55FF55",
    "aqua": "#55FFFF",
    "red": "#FF5555",
    "light_purple": "#FF55FF",
    "yellow": "#FFFF55",
    "white": "#FFFFFF",
}

_HEX_DIGITS = frozenset(string.hexdigits)
_TRAILING_WS = re.compile(r"[ \t]+$")


def parse_legacy_section_text(
    text: str,
    base_color: str = "#E2E8F0",
    bold: bool = False,
    italic: bool = False,
    underline: bool = False,
    strikethrough: bool = False,
) -> list[MotdSegment]:
    segments: list[MotdSegment] = []
    cur_color = base_color
    cur_bold = bold
    cur_italic = italic
    cur_under = underline
    cur_strike = strikethrough
    buf: list[str] = []

    def flush() -> None:
        if buf:
            segments.append(
                MotdSegment(
                    "".join(buf),
                    cur_color,
                    cur_bold,
                    cur_italic,
                    cur_under,
                    cur_strike,
                )
            )
            buf.clear()

    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "§" and i + 1 < n:
            code = text[i + 1].lower()
            # BungeeCord RGB format: §x§R§R§G§G§B§B (14 chars)
            if code == "x" and i + 13 < n and all(text[i + 2 + k * 2] == "§" for k in range(6)):
                hex_chars = "".join(text[i + 3 + k * 2] for k in range(6))
                if all(c in _HEX_DIGITS for c in hex_chars):
                    flush()
                    cur_color = f"#{hex_chars.upper()}"
                    cur_bold = cur_italic = cur_under = cur_strike = False
                    i += 14
                    continue
            if code in MC_COLOR_MAP:
                flush()
                cur_color = MC_COLOR_MAP[code]
                cur_bold = cur_italic = cur_under = cur_strike = False
                i += 2
                continue
            if code == "l":
                flush()
                cur_bold = True
                i += 2
                continue
            if code == "o":
                flush()
                cur_italic = True
                i += 2
                continue
            if code == "n":
                flush()
                cur_under = True
                i += 2
                continue
            if code == "m":
                flush()
                cur_strike = True
                i += 2
                continue
            if code == "r":
                flush()
                cur_color = "#E2E8F0"
                cur_bold = cur_italic = cur_under = cur_strike = False
                i += 2
                continue
            if code == "k":
                i += 2
                continue
        buf.append(ch)
        i += 1

    flush()
    return segments


def parse_motd_component(
    comp: Any,
    inherited_color: str = "#E2E8F0",
    bold: bool = False,
    italic: bool = False,
    underline: bool = False,
    strikethrough: bool = False,
) -> list[MotdSegment]:
    if comp is None:
        return []
    if isinstance(comp, str):
        return parse_legacy_section_text(
            comp, inherited_color, bold, italic, underline, strikethrough
        )
    if isinstance(comp, list):
        out: list[MotdSegment] = []
        for item in comp:
            out.extend(
                parse_motd_component(
                    item, inherited_color, bold, italic, underline, strikethrough
                )
            )
        return out
    if isinstance(comp, dict):
        color = inherited_color
        raw_c = comp.get("color")
        if isinstance(raw_c, str):
            if raw_c.startswith("#") and len(raw_c) == 7:
                color = raw_c
            elif raw_c.lower() in MC_NAMED_COLORS:
                color = MC_NAMED_COLORS[raw_c.lower()]
        b = comp.get("bold", bold) if isinstance(comp.get("bold"), bool) else bold
        it = comp.get("italic", italic) if isinstance(comp.get("italic"), bool) else italic
        un = (
            comp.get("underlined", underline)
            if isinstance(comp.get("underlined"), bool)
            else underline
        )
        st = (
            comp.get("strikethrough", strikethrough)
            if isinstance(comp.get("strikethrough"), bool)
            else strikethrough
        )

        out = []
        txt = comp.get("text")
        if isinstance(txt, str) and txt:
            out.extend(parse_legacy_section_text(txt, color, b, it, un, st))
        elif isinstance(comp.get("translate"), str):
            out.extend(parse_legacy_section_text(comp["translate"], color, b, it, un, st))

        extra = comp.get("extra")
        if isinstance(extra, list):
            for child in extra:
                out.extend(parse_motd_component(child, color, b, it, un, st))
        return out
    return parse_legacy_section_text(
        str(comp), inherited_color, bold, italic, underline, strikethrough
    )


def segments_to_plain(segments: list[MotdSegment]) -> str:
    raw = "".join(s.text for s in segments)
    lines = [_TRAILING_WS.sub("", ln) for ln in raw.splitlines()]
    return "\n".join(lines).strip()


def segments_to_html(segments: list[MotdSegment]) -> str:
    """Render Minecraft MOTD segments as rich inline HTML for Qt QLabel/QTextBrowser."""
    if not segments:
        return '<span style="color:#94A3B8;">(No MOTD)</span>'
    parts: list[str] = []
    for seg in segments:
        escaped = html.escape(seg.text).replace("\n", "<br/>").replace("  ", "&nbsp;&nbsp;")
        styles = [f"color:{seg.color}"]
        if seg.bold:
            styles.append("font-weight:700")
        if seg.italic:
            styles.append("font-style:italic")
        decor = []
        if seg.underline:
            decor.append("underline")
        if seg.strikethrough:
            decor.append("line-through")
        if decor:
            styles.append(f"text-decoration:{' '.join(decor)}")
        parts.append(f'<span style="{";".join(styles)};">{escaped}</span>')
    return "".join(parts)
