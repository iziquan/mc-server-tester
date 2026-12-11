"""Modern PyQt6 MainWindow with sleek Sidebar Navigation and QStackedWidget."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from .. import __app_name__, __version__
from .pages.status_page import StatusPage
from .pages.stress_page import StressPage


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{__app_name__} v{__version__} — Minecraft Server Status & Load Tester")
        self.resize(1260, 820)
        self.setMinimumSize(1120, 720)

        central = QWidget()
        self.setCentralWidget(central)
        main_lay = QHBoxLayout(central)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # Left Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(226)
        side_lay = QVBoxLayout(sidebar)
        side_lay.setContentsMargins(14, 18, 14, 16)
        side_lay.setSpacing(8)

        # Brand Badge
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo = QLabel("MC")
        logo.setFixedSize(36, 36)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setStyleSheet(
            "background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0EA5E9, stop:1 #10B981); "
            "color: #06121E; font-weight: 900; font-size: 13px; border-radius: 10px;"
        )
        brand_row.addWidget(logo)

        brand_txt = QVBoxLayout()
        brand_txt.setSpacing(0)
        b_name = QLabel(__app_name__)
        b_name.setStyleSheet("color: #F8FAFC; font-size: 14px; font-weight: 800;")
        b_ver = QLabel(f"v{__version__} • PyQt6")
        b_ver.setStyleSheet("color: #38BDF8; font-size: 11px; font-weight: 600;")
        brand_txt.addWidget(b_name)
        brand_txt.addWidget(b_ver)
        brand_row.addLayout(brand_txt)
        brand_row.addStretch(1)
        side_lay.addLayout(brand_row)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background-color: #1E293B; margin: 8px 0;")
        side_lay.addWidget(sep)

        nav_lbl = QLabel("NAVIGATION")
        nav_lbl.setProperty("role", "section")
        nav_lbl.setContentsMargins(6, 4, 0, 2)
        side_lay.addWidget(nav_lbl)

        self._nav_buttons: list[QPushButton] = []

        btn_status = self._make_nav_button("🔍  Status && Watchlist", 0)
        btn_stress = self._make_nav_button("⚡  Stress Benchmark", 1)
        side_lay.addWidget(btn_status)
        side_lay.addWidget(btn_stress)

        side_lay.addStretch(1)

        # Engine info card at bottom of sidebar
        info_card = QFrame()
        info_card.setProperty("subcard", True)
        ic_lay = QVBoxLayout(info_card)
        ic_lay.setContentsMargins(12, 10, 12, 10)
        ic_lay.setSpacing(4)
        ic_hdr = QLabel("ENGINE PERFORMANCE")
        ic_hdr.setStyleSheet("color: #38BDF8; font-size: 10px; font-weight: 700; letter-spacing: 0.5px;")
        ic_body = QLabel(
            "• Multi-Thread Async Shards\n"
            "• 4K Packet Ring Pools O(1)\n"
            "• Step / Spike / Wave Profiles\n"
            "• O(1) Latency Histogram\n"
            "• Adaptive SOCKS5 Pool"
        )
        ic_body.setStyleSheet("color: #94A3B8; font-size: 11px; line-height: 1.4;")
        ic_lay.addWidget(ic_hdr)
        ic_lay.addWidget(ic_body)
        side_lay.addWidget(info_card)

        note = QLabel("Only use against servers you own or have explicit permission to test.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #475569; font-size: 10px; padding: 4px 2px;")
        side_lay.addWidget(note)

        main_lay.addWidget(sidebar)

        # Right Stacked Content
        self._stack = QStackedWidget()
        self._status_page = StatusPage()
        self._stress_page = StressPage()
        self._stack.addWidget(self._status_page)
        self._stack.addWidget(self._stress_page)
        main_lay.addWidget(self._stack, stretch=1)

        # Footer Status Bar
        self._status_bar = QStatusBar()
        self.setStatusBar(self._status_bar)
        self._status_bar.showMessage(f"Ready • {__app_name__} v{__version__} (PyQt6)")

        # Cross-page wiring
        self._status_page.transfer_to_stress.connect(self._handle_transfer_to_stress)
        self._status_page.status_message.connect(self._status_bar.showMessage)
        self._stress_page.status_message.connect(self._status_bar.showMessage)

        self._switch_page(0)

    def _make_nav_button(self, text: str, index: int) -> QPushButton:
        btn = QPushButton(text)
        btn.setProperty("nav", True)
        btn.setProperty("active", False)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda _checked=False, idx=index: self._switch_page(idx))
        self._nav_buttons.append(btn)
        return btn

    def _switch_page(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.setProperty("active", i == index)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _handle_transfer_to_stress(
        self, host: str, port: int, fake_host: str, protocol: object
    ) -> None:
        proto_int = protocol if isinstance(protocol, int) else None
        self._stress_page.load_target(host, port, fake_host, proto_int)
        self._switch_page(1)
        self._status_bar.showMessage(f"Loaded target {host}:{port} into Stress Benchmark.")

    def closeEvent(self, event) -> None:
        self._status_page.cleanup()
        self._stress_page.cleanup()
        super().closeEvent(event)
