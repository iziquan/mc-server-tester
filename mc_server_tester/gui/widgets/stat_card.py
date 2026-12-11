"""Modern KPI StatCard widget with top accent bar and crisp monospace metric."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QLabel, QVBoxLayout


class StatCard(QFrame):
    def __init__(
        self,
        title: str,
        initial_value: str = "0",
        accent_color: str = "#38BDF8",
        subtitle: str = "",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setProperty("card", True)
        self.setStyleSheet(
            f"""
            QFrame[card="true"] {{
                background-color: #151E30;
                border: 1px solid #23304A;
                border-top: 3px solid {accent_color};
                border-radius: 11px;
            }}
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(3)

        self._title_lbl = QLabel(title.upper())
        self._title_lbl.setStyleSheet(
            "color: #94A3B8; font-size: 10px; font-weight: 700; letter-spacing: 0.6px;"
        )
        layout.addWidget(self._title_lbl)

        self._value_lbl = QLabel(initial_value)
        self._value_lbl.setStyleSheet(
            f'color: {accent_color}; font-family: "Cascadia Mono", "Consolas", monospace; '
            "font-size: 20px; font-weight: 700;"
        )
        self._value_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._value_lbl)

        self._sub_lbl = QLabel(subtitle)
        self._sub_lbl.setStyleSheet("color: #64748B; font-size: 11px;")
        layout.addWidget(self._sub_lbl)

    def set_value(self, value: str, subtitle: str | None = None) -> None:
        self._value_lbl.setText(value)
        if subtitle is not None:
            self._sub_lbl.setText(subtitle)

    def set_value_font_size(self, px: int) -> None:
        cur = self._value_lbl.styleSheet()
        self._value_lbl.setStyleSheet(cur.replace("font-size: 20px;", f"font-size: {px}px;"))
