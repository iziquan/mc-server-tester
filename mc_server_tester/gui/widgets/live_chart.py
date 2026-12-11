"""Antialiased QPainter dual-series Spline/Area chart with hover crosshair & gradient fill."""
from __future__ import annotations

from collections import deque
from typing import Optional

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt6.QtWidgets import QWidget


class LiveThroughputChart(QWidget):
    def __init__(self, max_points: int = 80, parent=None) -> None:
        super().__init__(parent)
        self._max_points = max_points
        self._rps: deque[float] = deque(maxlen=max_points)
        self._ok_rps: deque[float] = deque(maxlen=max_points)
        self._elapsed: deque[float] = deque(maxlen=max_points)
        self._hover_idx: Optional[int] = None

        self.setMinimumHeight(175)
        self.setMouseTracking(True)

    def clear(self) -> None:
        self._rps.clear()
        self._ok_rps.clear()
        self._elapsed.clear()
        self._hover_idx = None
        self.update()

    def append_point(self, elapsed: float, rps: float, ok_rps: float) -> None:
        self._elapsed.append(elapsed)
        self._rps.append(rps)
        self._ok_rps.append(ok_rps)
        self.update()

    def _plot_rect(self) -> QRectF:
        return QRectF(56.0, 26.0, max(20.0, self.width() - 72.0), max(20.0, self.height() - 50.0))

    def mouseMoveEvent(self, event) -> None:
        n = len(self._rps)
        if n < 2:
            self._hover_idx = None
            return
        rect = self._plot_rect()
        mx = event.position().x()
        if rect.left() <= mx <= rect.right():
            denom = max(1, n - 1)
            rel = (mx - rect.left()) / rect.width()
            self._hover_idx = max(0, min(n - 1, int(round(rel * denom))))
        else:
            self._hover_idx = None
        self.update()

    def leaveEvent(self, event) -> None:
        self._hover_idx = None
        self.update()

    @staticmethod
    def _build_smooth_path(points: list[QPointF]) -> QPainterPath:
        path = QPainterPath(points[0])
        for i in range(1, len(points)):
            p0 = points[i - 1]
            p1 = points[i]
            mid_x = (p0.x() + p1.x()) * 0.5
            path.cubicTo(QPointF(mid_x, p0.y()), QPointF(mid_x, p1.y()), p1)
        return path

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Background
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#0A0F1A"))
        painter.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 10.0, 10.0)

        rect = self._plot_rect()

        # Legend at top
        legend_font = QFont("Segoe UI", 9)
        legend_font.setBold(True)
        painter.setFont(legend_font)
        painter.setPen(QColor("#94A3B8"))
        painter.drawText(QRectF(14, 4, 240, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "THROUGHPUT REALTIME")

        # Legend indicators on right
        rx = self.width() - 18
        painter.setPen(QColor("#10B981"))
        painter.drawText(QRectF(rx - 68, 4, 68, 20), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "● OK/s")
        painter.setPen(QColor("#38BDF8"))
        painter.drawText(QRectF(rx - 150, 4, 78, 20), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "● Total/s")

        rps_list = list(self._rps)
        ok_list = list(self._ok_rps)
        max_val = max([10.0] + rps_list) * 1.12

        # Gridlines & Y labels
        grid_pen = QPen(QColor("#1B263B"), 1.0, Qt.PenStyle.DashLine)
        label_font = QFont("Consolas", 8)
        painter.setFont(label_font)
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            y = rect.bottom() - frac * rect.height()
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            painter.setPen(QColor("#64748B"))
            painter.drawText(
                QRectF(4, y - 8, rect.left() - 10, 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{max_val * frac:,.0f}",
            )

        n = len(rps_list)
        if n < 2:
            painter.setPen(QColor("#475569"))
            painter.setFont(QFont("Segoe UI", 10))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Waiting for throughput data...")
            painter.end()
            return

        def to_points(series: list[float]) -> list[QPointF]:
            denom = max(1, n - 1)
            pts: list[QPointF] = []
            for idx, val in enumerate(series):
                x = rect.left() + (idx / denom) * rect.width()
                y = rect.bottom() - min(1.0, max(0.0, val / max_val)) * rect.height()
                pts.append(QPointF(x, y))
            return pts

        def draw_series(series: list[float], line_hex: str, fill_alpha: int) -> list[QPointF]:
            pts = to_points(series)
            line_path = self._build_smooth_path(pts)

            fill_path = QPainterPath(line_path)
            fill_path.lineTo(QPointF(pts[-1].x(), rect.bottom()))
            fill_path.lineTo(QPointF(pts[0].x(), rect.bottom()))
            fill_path.closeSubpath()

            grad = QLinearGradient(0.0, rect.top(), 0.0, rect.bottom())
            c_top = QColor(line_hex)
            c_top.setAlpha(fill_alpha)
            c_bot = QColor(line_hex)
            c_bot.setAlpha(0)
            grad.setColorAt(0.0, c_top)
            grad.setColorAt(1.0, c_bot)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            painter.drawPath(fill_path)

            pen = QPen(QColor(line_hex), 2.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(line_path)
            return pts

        rps_pts = draw_series(rps_list, "#38BDF8", 68)
        ok_pts = draw_series(ok_list, "#10B981", 52)

        # X-axis start/end timestamps
        painter.setPen(QColor("#64748B"))
        painter.setFont(label_font)
        painter.drawText(
            QRectF(rect.left(), rect.bottom() + 4, 80, 16),
            Qt.AlignmentFlag.AlignLeft,
            f"{self._elapsed[0]:.1f}s",
        )
        painter.drawText(
            QRectF(rect.right() - 80, rect.bottom() + 4, 80, 16),
            Qt.AlignmentFlag.AlignRight,
            f"{self._elapsed[-1]:.1f}s",
        )

        # Hover Crosshair + Floating Tooltip
        if self._hover_idx is not None and 0 <= self._hover_idx < n:
            idx = self._hover_idx
            hx = rps_pts[idx].x()
            painter.setPen(QPen(QColor("#475569"), 1.0, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(hx, rect.top()), QPointF(hx, rect.bottom()))

            painter.setPen(QPen(QColor("#0B101B"), 2.0))
            painter.setBrush(QColor("#38BDF8"))
            painter.drawEllipse(rps_pts[idx], 4.5, 4.5)
            painter.setBrush(QColor("#10B981"))
            painter.drawEllipse(ok_pts[idx], 4.0, 4.0)

            tip_text = (
                f"t={self._elapsed[idx]:.1f}s  |  "
                f"Total: {rps_list[idx]:,.0f}/s  |  OK: {ok_list[idx]:,.0f}/s"
            )
            tip_font = QFont("Consolas", 9)
            fm = QFontMetricsF(tip_font)
            tip_w = fm.horizontalAdvance(tip_text) + 28.0
            tip_h = max(28.0, fm.height() + 12.0)
            max_tx = max(rect.left() + 4.0, rect.right() - tip_w - 4.0)
            tx = min(max(rect.left() + 4.0, hx - tip_w * 0.5), max_tx)
            ty = rect.top() + 4.0
            tip_rect = QRectF(tx, ty, tip_w, tip_h)

            painter.setPen(QPen(QColor("#38BDF8"), 1.0))
            painter.setBrush(QColor(15, 23, 42, 238))
            painter.drawRoundedRect(tip_rect, 7.0, 7.0)
            painter.setFont(tip_font)
            painter.setPen(QColor("#F8FAFC"))
            painter.drawText(tip_rect, Qt.AlignmentFlag.AlignCenter, tip_text)

        painter.end()
