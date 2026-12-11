"""Modern icon-based stepper spinboxes with crisp vector +/- buttons and zero text overlap."""
from __future__ import annotations

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QSpinBox,
    QToolButton,
)


class _VectorStepButton(QToolButton):
    """Crisp antialiased vector icon button ('minus' or 'plus') with auto-repeat."""

    def __init__(self, kind: str, side: str, parent=None) -> None:
        super().__init__(parent)
        self._kind = kind  # "minus" | "plus"
        self._side = side  # "left" | "right"
        self._hovered = False
        self._pressed = False
        self.setFixedSize(26, 30)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoRepeat(True)
        self.setAutoRepeatDelay(320)
        self.setAutoRepeatInterval(55)
        self.setToolTip("Decrease value" if kind == "minus" else "Increase value")

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        self._pressed = True
        self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = float(self.width())
        h = float(self.height())

        # Subtle background highlight on hover/press
        if not self.isEnabled():
            bg = QColor(0, 0, 0, 0)
            stroke = QColor("#334155")
        elif self._pressed:
            bg = QColor(56, 189, 248, 55)
            stroke = QColor("#7DD3FC")
        elif self._hovered:
            bg = QColor(56, 189, 248, 28)
            stroke = QColor("#38BDF8")
        else:
            bg = QColor(255, 255, 255, 6)
            stroke = QColor("#94A3B8")

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(QRectF(2.0, 2.0, w - 4.0, h - 4.0), 5.0, 5.0)

        # Subtle separator line between button and value field
        sep_pen = QPen(QColor("#1E2C45"), 1.0)
        painter.setPen(sep_pen)
        if self._side == "left":
            painter.drawLine(QPointF(w - 0.5, 5.0), QPointF(w - 0.5, h - 5.0))
        else:
            painter.drawLine(QPointF(0.5, 5.0), QPointF(0.5, h - 5.0))

        # Draw crisp minus / plus vector glyph
        cx = w * 0.5
        cy = h * 0.5
        half = 4.2
        pen = QPen(stroke, 1.9)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(QPointF(cx - half, cy), QPointF(cx + half, cy))
        if self._kind == "plus":
            painter.drawLine(QPointF(cx, cy - half), QPointF(cx, cy + half))

        painter.end()


class _StepperBase(QFrame):
    """Styled frame wrapping an inner buttonless spinbox flanked by vector - / + icons."""

    def __init__(self, inner: QAbstractSpinBox, parent=None) -> None:
        super().__init__(parent)
        self._inner = inner
        self._focused = False

        self.setObjectName("StepperFrame")
        self.setFixedHeight(34)
        self._apply_frame_style(False)

        self._inner.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self._inner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._inner.setFrame(False)
        self._inner.setStyleSheet(
            """
            QSpinBox, QDoubleSpinBox {
                background-color: transparent;
                border: none;
                padding: 0px 4px;
                margin: 0px;
                color: #F1F5F9;
                font-family: "Cascadia Mono", "Consolas", monospace;
                font-size: 13px;
                font-weight: 600;
                selection-background-color: #0284C7;
            }
            """
        )
        self._inner.installEventFilter(self)

        self._btn_minus = _VectorStepButton("minus", "left", self)
        self._btn_plus = _VectorStepButton("plus", "right", self)
        self._btn_minus.clicked.connect(self._inner.stepDown)
        self._btn_plus.clicked.connect(self._inner.stepUp)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 1, 2, 1)
        lay.setSpacing(0)
        lay.addWidget(self._btn_minus)
        lay.addWidget(self._inner, stretch=1)
        lay.addWidget(self._btn_plus)

    def _apply_frame_style(self, focused: bool) -> None:
        border = "#38BDF8" if focused else "#263552"
        bg = "#0E1627" if focused else "#0C1220"
        self.setStyleSheet(
            f"""
            QFrame#StepperFrame {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 8px;
            }}
            """
        )

    def eventFilter(self, obj, event) -> bool:
        if obj is self._inner:
            if event.type() == QEvent.Type.FocusIn:
                self._apply_frame_style(True)
            elif event.type() == QEvent.Type.FocusOut:
                self._apply_frame_style(False)
        return super().eventFilter(obj, event)

    def setSuffix(self, suffix: str) -> None:
        self._inner.setSuffix(suffix)

    def setSingleStep(self, step) -> None:
        self._inner.setSingleStep(step)

    def setToolTip(self, tip: str) -> None:
        super().setToolTip(tip)
        self._inner.setToolTip(tip)


class ModernSpinBox(_StepperBase):
    """Drop-in replacement for QSpinBox with crisp - / + vector icon buttons."""

    valueChanged = pyqtSignal(int)

    def __init__(self, parent=None) -> None:
        spin = QSpinBox()
        super().__init__(spin, parent)
        self._spin: QSpinBox = spin
        self._spin.valueChanged.connect(self.valueChanged.emit)
        self.setMinimumWidth(116)

    def setRange(self, minimum: int, maximum: int) -> None:
        self._spin.setRange(minimum, maximum)

    def setValue(self, val: int) -> None:
        self._spin.setValue(val)

    def value(self) -> int:
        return self._spin.value()


class ModernDoubleSpinBox(_StepperBase):
    """Drop-in replacement for QDoubleSpinBox with crisp - / + vector icon buttons."""

    valueChanged = pyqtSignal(float)

    def __init__(self, parent=None) -> None:
        spin = QDoubleSpinBox()
        super().__init__(spin, parent)
        self._spin: QDoubleSpinBox = spin
        self._spin.valueChanged.connect(self.valueChanged.emit)
        self.setMinimumWidth(116)

    def setRange(self, minimum: float, maximum: float) -> None:
        self._spin.setRange(minimum, maximum)

    def setDecimals(self, prec: int) -> None:
        self._spin.setDecimals(prec)

    def setValue(self, val: float) -> None:
        self._spin.setValue(val)

    def value(self) -> float:
        return self._spin.value()
