"""Minecraft Server Status Banner Card with rounded 64x64 Favicon, Ping Bars & Rich MOTD."""
from __future__ import annotations

import base64
from typing import Optional

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from ...models import ServerStatusResult


class PingSignalWidget(QWidget):
    """5-bar Minecraft multiplayer signal indicator colored by ping RTT."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._online: Optional[bool] = None
        self._ms: Optional[float] = None
        self.setFixedSize(34, 22)

    def set_ping(self, online: Optional[bool], ms: Optional[float]) -> None:
        self._online = online
        self._ms = ms
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._online is False:
            pen = QPen(QColor("#EF4444"), 2.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(8, 5, 24, 17)
            painter.drawLine(24, 5, 8, 17)
            painter.end()
            return

        if self._online is None:
            active_bars = 0
            bar_color = QColor("#475569")
        else:
            ms = self._ms if self._ms is not None else 999.0
            if ms < 60:
                active_bars, bar_color = 5, QColor("#10B981")
            elif ms < 120:
                active_bars, bar_color = 4, QColor("#22C55E")
            elif ms < 200:
                active_bars, bar_color = 3, QColor("#F59E0B")
            elif ms < 350:
                active_bars, bar_color = 2, QColor("#FB923C")
            else:
                active_bars, bar_color = 1, QColor("#EF4444")

        inactive = QColor("#23304A")
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(5):
            bh = 5 + i * 3
            bx = 3 + i * 6
            by = self.height() - bh - 2
            painter.setBrush(bar_color if i < active_bars else inactive)
            painter.drawRoundedRect(QRectF(bx, by, 4.2, bh), 1.5, 1.5)
        painter.end()


def _make_rounded_pixmap(src: QPixmap, size: int = 64, radius: float = 10.0) -> QPixmap:
    scaled = src.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, scaled)
    painter.end()
    return out


def _make_fallback_icon(state: str = "idle", size: int = 64) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), 10.0, 10.0)
    painter.setClipPath(path)

    if state == "online":
        top_c, dirt_c = QColor("#10B981"), QColor("#78350F")
    elif state == "offline":
        top_c, dirt_c = QColor("#EF4444"), QColor("#450A0A")
    else:
        top_c, dirt_c = QColor("#38BDF8"), QColor("#1E293B")

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(dirt_c)
    painter.drawRect(0, 0, size, size)
    painter.setBrush(top_c)
    painter.drawRect(0, 0, size, 20)
    for x in range(0, size, 8):
        drop = 26 if (x // 8) % 2 == 0 else 20
        painter.drawRect(x, 18, 8, drop - 18)

    painter.setPen(QColor("#F8FAFC"))
    font = painter.font()
    font.setFamily("Consolas")
    font.setPointSize(14)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(QRectF(0, 22, size, size - 22), Qt.AlignmentFlag.AlignCenter, "MC")
    painter.end()
    return pm


class MotdBannerWidget(QFrame):
    """Rich Minecraft Server status banner showing favicon, status badge, ping bars, MOTD & players."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setProperty("card", True)

        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(16, 14, 16, 14)
        root_layout.setSpacing(16)

        # Left: 64x64 rounded favicon
        self._icon_lbl = QLabel()
        self._icon_lbl.setFixedSize(68, 68)
        self._icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_lbl.setStyleSheet(
            "background-color: #090E19; border: 1px solid #263552; border-radius: 12px;"
        )
        self._icon_lbl.setPixmap(_make_fallback_icon("idle", 64))
        root_layout.addWidget(self._icon_lbl, alignment=Qt.AlignmentFlag.AlignTop)

        # Right: info stack
        right = QVBoxLayout()
        right.setSpacing(8)
        root_layout.addLayout(right, stretch=1)

        # Top bar: badge + resolved address + ping bars
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        self._status_badge = QLabel("NOT CHECKED")
        self._status_badge.setStyleSheet(
            "background-color: #1E293B; color: #94A3B8; border-radius: 6px; "
            "padding: 3px 10px; font-size: 11px; font-weight: 700;"
        )
        top_row.addWidget(self._status_badge)

        self._addr_lbl = QLabel("Enter a Minecraft server IP or domain to check status")
        self._addr_lbl.setStyleSheet(
            'color: #E2E8F0; font-family: "Cascadia Mono", "Consolas", monospace; '
            "font-size: 13px; font-weight: 600;"
        )
        top_row.addWidget(self._addr_lbl)

        self._tags_lbl = QLabel("")
        self._tags_lbl.setStyleSheet("color: #38BDF8; font-size: 11px; font-weight: 600;")
        top_row.addWidget(self._tags_lbl)

        top_row.addStretch(1)

        self._ping_text = QLabel("— ms")
        self._ping_text.setStyleSheet(
            'color: #94A3B8; font-family: "Cascadia Mono", "Consolas", monospace; '
            "font-size: 12px; font-weight: 700;"
        )
        top_row.addWidget(self._ping_text)

        self._signal_widget = PingSignalWidget()
        top_row.addWidget(self._signal_widget)
        right.addLayout(top_row)

        # Middle: MOTD box
        self._motd_frame = QFrame()
        self._motd_frame.setStyleSheet(
            "background-color: #080C15; border: 1px solid #1E293B; border-radius: 8px;"
        )
        motd_lay = QVBoxLayout(self._motd_frame)
        motd_lay.setContentsMargins(12, 9, 12, 9)

        self._motd_lbl = QLabel('<span style="color:#64748B;">Server MOTD will render here with full Minecraft colors...</span>')
        self._motd_lbl.setTextFormat(Qt.TextFormat.RichText)
        self._motd_lbl.setWordWrap(True)
        self._motd_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._motd_lbl.setStyleSheet(
            'font-family: "Cascadia Mono", "Consolas", monospace; font-size: 13px; line-height: 1.4;'
        )
        motd_lay.addWidget(self._motd_lbl)
        right.addWidget(self._motd_frame)

        # Bottom: Version + Players + Progress Bar
        bot_row = QHBoxLayout()
        bot_row.setSpacing(14)

        self._ver_lbl = QLabel("Version: —")
        self._ver_lbl.setStyleSheet("color: #CBD5E1; font-size: 12px; font-weight: 600;")
        bot_row.addWidget(self._ver_lbl)

        self._extra_lbl = QLabel("")
        self._extra_lbl.setStyleSheet("color: #94A3B8; font-size: 11px;")
        bot_row.addWidget(self._extra_lbl)

        bot_row.addStretch(1)

        self._players_lbl = QLabel("Players: 0 / 0")
        self._players_lbl.setStyleSheet(
            'color: #E2E8F0; font-family: "Cascadia Mono", "Consolas", monospace; '
            "font-size: 12px; font-weight: 700;"
        )
        bot_row.addWidget(self._players_lbl)

        self._player_bar = QProgressBar()
        self._player_bar.setRange(0, 100)
        self._player_bar.setValue(0)
        self._player_bar.setFixedWidth(150)
        bot_row.addWidget(self._player_bar)
        right.addLayout(bot_row)

    def set_checking(self, target: str) -> None:
        self._status_badge.setText("● CHECKING...")
        self._status_badge.setStyleSheet(
            "background-color: rgba(245, 158, 11, 0.2); color: #FBBF24; "
            "border: 1px solid rgba(245, 158, 11, 0.45); border-radius: 6px; "
            "padding: 3px 10px; font-size: 11px; font-weight: 700;"
        )
        self._addr_lbl.setText(target)
        self._ping_text.setText("...")
        self._signal_widget.set_ping(None, None)

    def update_result(self, res: ServerStatusResult) -> None:
        ip_str = f" [{res.resolved_ip}]" if res.resolved_ip else ""
        self._addr_lbl.setText(f"{res.resolved_host}:{res.resolved_port}{ip_str}")

        tags: list[str] = [res.edition.upper()]
        if res.srv_used:
            tags.append("DNS SRV")
        if res.legacy_fallback:
            tags.append("LEGACY")
        if res.mod_info:
            tags.append(res.mod_info)
        self._tags_lbl.setText(" • ".join(tags))

        # Favicon
        pm: Optional[QPixmap] = None
        if res.favicon_b64:
            try:
                raw = base64.b64decode(res.favicon_b64)
                img = QImage.fromData(raw, "PNG")
                if not img.isNull():
                    pm = _make_rounded_pixmap(QPixmap.fromImage(img), 64, 10.0)
            except Exception:
                pm = None
        if pm is None:
            pm = _make_fallback_icon("online" if res.online else "offline", 64)
        self._icon_lbl.setPixmap(pm)

        if res.online:
            self._status_badge.setText("● ONLINE")
            self._status_badge.setStyleSheet(
                "background-color: rgba(16, 185, 129, 0.18); color: #34D399; "
                "border: 1px solid rgba(16, 185, 129, 0.45); border-radius: 6px; "
                "padding: 3px 10px; font-size: 11px; font-weight: 700;"
            )
            ping_ms = res.ping_latency_ms
            tcp_ms = res.tcp_latency_ms
            if ping_ms is not None:
                p_color = "#34D399" if ping_ms < 120 else ("#FBBF24" if ping_ms < 250 else "#F87171")
                tcp_note = f" (TCP {tcp_ms:.0f}ms)" if tcp_ms is not None and abs(tcp_ms - ping_ms) > 1 else ""
                self._ping_text.setText(f"{ping_ms:.1f} ms{tcp_note}")
                self._ping_text.setStyleSheet(
                    f'color: {p_color}; font-family: "Cascadia Mono", "Consolas", monospace; '
                    "font-size: 12px; font-weight: 700;"
                )
            self._signal_widget.set_ping(True, ping_ms)

            proto_s = f" (Protocol {res.protocol})" if res.protocol is not None else ""
            self._ver_lbl.setText(f"Version: {res.version_name}{proto_s}")

            extras = []
            if res.gamemode:
                extras.append(f"Gamemode: {res.gamemode}")
            if res.enforces_secure_chat is not None:
                extras.append("SecureChat: ON" if res.enforces_secure_chat else "SecureChat: OFF")
            self._extra_lbl.setText("  |  ".join(extras))

            self._players_lbl.setText(f"Players: {res.players_online:,} / {res.players_max:,}")
            pct = int(round(res.players_online / res.players_max * 100)) if res.players_max > 0 else 0
            self._player_bar.setValue(max(0, min(100, pct)))

            self._motd_lbl.setText(res.motd_html or '<span style="color:#94A3B8;">(No MOTD)</span>')
        else:
            self._status_badge.setText("● OFFLINE")
            self._status_badge.setStyleSheet(
                "background-color: rgba(239, 68, 68, 0.2); color: #F87171; "
                "border: 1px solid rgba(239, 68, 68, 0.45); border-radius: 6px; "
                "padding: 3px 10px; font-size: 11px; font-weight: 700;"
            )
            self._ping_text.setText("OFFLINE")
            self._ping_text.setStyleSheet(
                'color: #F87171; font-family: "Cascadia Mono", "Consolas", monospace; '
                "font-size: 12px; font-weight: 700;"
            )
            self._signal_widget.set_ping(False, None)
            self._ver_lbl.setText("Version: —")
            self._extra_lbl.setText("")
            self._players_lbl.setText("Players: 0 / 0")
            self._player_bar.setValue(0)
            err = res.error or "Unable to connect to server"
            self._motd_lbl.setText(f'<span style="color:#F87171;">{err}</span>')
