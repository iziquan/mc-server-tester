"""Modern PyQt6 Stress-Test Dashboard Page with Preset Library, Multi-Thread Shards & Load Profiles."""
from __future__ import annotations

import json
import os
import re
from typing import Any, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ... import __app_name__
from ...models import (
    DEFAULT_THREADS,
    LOAD_PROFILES,
    PROTOCOL_PRESETS,
    STRESS_MODES,
    StressConfig,
    TickSnapshot,
)
from ...presets import BENCHMARK_PRESETS, BenchmarkPreset
from ...protocol.dns_srv import parse_host_port
from ..widgets.live_chart import LiveThroughputChart
from ..widgets.stat_card import StatCard
from ..widgets.stepper_input import ModernDoubleSpinBox, ModernSpinBox
from ..workers import StressTestWorker


class StressPage(QWidget):
    status_message = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._worker: Optional[StressTestWorker] = None
        self._last_summary: Optional[dict[str, Any]] = None
        self._target_duration: float = 30.0
        self._err_row_map: dict[str, int] = {}
        self._applying_preset: bool = False

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(10)

        # Header + Featured Quick-Preset Pills
        hdr = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        t = QLabel(f"{__app_name__} — Multi-Core Load Benchmark")
        t.setProperty("role", "page_title")
        s = QLabel("Multi-Thread Async Shards • 4K Packet Ring Pool • Dynamic Load Profiles • O(1) Histogram")
        s.setProperty("role", "page_sub")
        title_box.addWidget(t)
        title_box.addWidget(s)
        hdr.addLayout(title_box)
        hdr.addStretch(1)

        presets_box = QHBoxLayout()
        presets_box.setSpacing(6)
        for idx, preset in enumerate(BENCHMARK_PRESETS):
            if preset.featured:
                btn = QPushButton(preset.short_label)
                btn.setProperty("variant", "pill")
                btn.setToolTip(f"{preset.name}: {preset.description}")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _c=False, i=idx + 1: self._preset_combo.setCurrentIndex(i))
                presets_box.addWidget(btn)
        hdr.addLayout(presets_box)
        root.addLayout(hdr)

        # Config Card
        cfg_card = QFrame()
        cfg_card.setProperty("card", True)
        cfg_lay = QVBoxLayout(cfg_card)
        cfg_lay.setContentsMargins(14, 11, 14, 11)
        cfg_lay.setSpacing(8)

        # Top Preset Selector Row inside Card
        preset_bar = QFrame()
        preset_bar.setProperty("subcard", True)
        pb_lay = QHBoxLayout(preset_bar)
        pb_lay.setContentsMargins(10, 6, 12, 6)
        pb_lay.setSpacing(10)

        pb_lbl = QLabel("PRESET:")
        pb_lbl.setStyleSheet("color: #38BDF8; font-size: 11px; font-weight: 800; letter-spacing: 0.5px;")
        pb_lay.addWidget(pb_lbl)

        self._preset_combo = QComboBox()
        self._preset_combo.setFixedHeight(32)
        self._preset_combo.setMinimumWidth(275)
        self._preset_combo.addItem("Custom Configuration", None)
        for preset in BENCHMARK_PRESETS:
            self._preset_combo.addItem(
                f"{preset.name}  [{preset.mode} • {preset.profile} • c={preset.concurrency}]",
                preset,
            )
        self._preset_combo.currentIndexChanged.connect(self._on_preset_index_changed)
        pb_lay.addWidget(self._preset_combo)

        self._preset_desc_lbl = QLabel(
            "Manual configuration — adjust parameters freely or select a built-in benchmark preset."
        )
        self._preset_desc_lbl.setStyleSheet("color: #94A3B8; font-size: 11px;")
        self._preset_desc_lbl.setWordWrap(False)
        pb_lay.addWidget(self._preset_desc_lbl, stretch=1)
        cfg_lay.addWidget(preset_bar)

        # 4x4 Parameter Grid (every cell holds 1 clean widget)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)

        def add_labeled(row: int, col: int, text: str, widget: QWidget) -> None:
            lbl = QLabel(text)
            lbl.setProperty("role", "muted")
            grid.addWidget(lbl, row, col * 2)
            grid.addWidget(widget, row, col * 2 + 1)

        # Row 0: Target & Protocol
        self._host_edit = QLineEdit("127.0.0.1")
        self._host_edit.setPlaceholderText("IP / Domain")
        self._host_edit.setFixedHeight(34)
        add_labeled(0, 0, "Host:", self._host_edit)

        self._port_spin = ModernSpinBox()
        self._port_spin.setRange(1, 65535)
        self._port_spin.setValue(25565)
        add_labeled(0, 1, "Port:", self._port_spin)

        self._mode_combo = QComboBox()
        self._mode_combo.setFixedHeight(34)
        self._mode_combo.addItems(list(STRESS_MODES))
        self._mode_combo.currentTextChanged.connect(self._mark_custom_if_manual)
        add_labeled(0, 2, "Mode:", self._mode_combo)

        self._proto_combo = QComboBox()
        self._proto_combo.setEditable(True)
        self._proto_combo.setFixedHeight(34)
        self._proto_combo.addItems([p[0] for p in PROTOCOL_PRESETS])
        self._proto_combo.setCurrentIndex(2)  # 767
        add_labeled(0, 3, "Protocol:", self._proto_combo)

        # Row 1: Algorithm Profile, Multi-Core Threads, Concurrency, Duration
        self._profile_combo = QComboBox()
        self._profile_combo.setFixedHeight(34)
        self._profile_combo.addItems(list(LOAD_PROFILES))
        self._profile_combo.setToolTip(
            "constant: steady load | step: 25%->50%->75%->100% stages | "
            "spike: baseline->peak surge->recovery | wave: smooth sine oscillation"
        )
        self._profile_combo.currentTextChanged.connect(self._mark_custom_if_manual)
        add_labeled(1, 0, "Profile:", self._profile_combo)

        self._threads_spin = ModernSpinBox()
        self._threads_spin.setRange(1, 16)
        self._threads_spin.setValue(DEFAULT_THREADS)
        self._threads_spin.setToolTip("Number of parallel asyncio event-loop OS threads (1-16)")
        self._threads_spin.valueChanged.connect(self._mark_custom_if_manual)
        add_labeled(1, 1, "Threads:", self._threads_spin)

        self._conc_spin = ModernSpinBox()
        self._conc_spin.setRange(1, 20000)
        self._conc_spin.setSingleStep(25)
        self._conc_spin.setValue(100)
        self._conc_spin.valueChanged.connect(self._mark_custom_if_manual)
        add_labeled(1, 2, "Concurrency:", self._conc_spin)

        self._dur_spin = ModernDoubleSpinBox()
        self._dur_spin.setRange(0.0, 86400.0)
        self._dur_spin.setDecimals(1)
        self._dur_spin.setSingleStep(5.0)
        self._dur_spin.setValue(30.0)
        self._dur_spin.setSuffix(" s")
        self._dur_spin.setToolTip("Test duration in seconds (0 = unlimited)")
        self._dur_spin.valueChanged.connect(self._mark_custom_if_manual)
        add_labeled(1, 3, "Duration:", self._dur_spin)

        # Row 2: Pacing & Timeouts
        self._rate_spin = ModernDoubleSpinBox()
        self._rate_spin.setRange(0.0, 1000000.0)
        self._rate_spin.setDecimals(0)
        self._rate_spin.setSingleStep(100.0)
        self._rate_spin.setValue(0.0)
        self._rate_spin.setSuffix(" /s")
        self._rate_spin.setToolTip("Global req/s rate limit across all threads (0 = unlimited)")
        self._rate_spin.valueChanged.connect(self._mark_custom_if_manual)
        add_labeled(2, 0, "Rate Limit:", self._rate_spin)

        self._ramp_spin = ModernDoubleSpinBox()
        self._ramp_spin.setRange(0.0, 600.0)
        self._ramp_spin.setDecimals(1)
        self._ramp_spin.setSingleStep(1.0)
        self._ramp_spin.setValue(0.0)
        self._ramp_spin.setSuffix(" s")
        self._ramp_spin.valueChanged.connect(self._mark_custom_if_manual)
        add_labeled(2, 1, "Ramp-up:", self._ramp_spin)

        self._timeout_spin = ModernDoubleSpinBox()
        self._timeout_spin.setRange(0.5, 60.0)
        self._timeout_spin.setDecimals(1)
        self._timeout_spin.setSingleStep(0.5)
        self._timeout_spin.setValue(5.0)
        self._timeout_spin.setSuffix(" s")
        self._timeout_spin.valueChanged.connect(self._mark_custom_if_manual)
        add_labeled(2, 2, "Timeout:", self._timeout_spin)

        self._namelen_spin = ModernSpinBox()
        self._namelen_spin.setRange(3, 16)
        self._namelen_spin.setValue(10)
        self._namelen_spin.valueChanged.connect(self._mark_custom_if_manual)
        add_labeled(2, 3, "Name Len:", self._namelen_spin)

        # Row 3: Mode-specific tweaks
        self._fake_host_edit = QLineEdit("")
        self._fake_host_edit.setPlaceholderText("Default = Host")
        self._fake_host_edit.setFixedHeight(34)
        add_labeled(3, 0, "Fake Host:", self._fake_host_edit)

        self._hold_spin = ModernDoubleSpinBox()
        self._hold_spin.setRange(0.0, 300.0)
        self._hold_spin.setDecimals(1)
        self._hold_spin.setSingleStep(0.5)
        self._hold_spin.setValue(0.0)
        self._hold_spin.setSuffix(" s")
        self._hold_spin.setToolTip("TCP mode: connection hold duration (seconds)")
        self._hold_spin.valueChanged.connect(self._mark_custom_if_manual)
        add_labeled(3, 1, "TCP Hold:", self._hold_spin)

        self._junk_spin = ModernSpinBox()
        self._junk_spin.setRange(0, 65536)
        self._junk_spin.setSingleStep(64)
        self._junk_spin.setValue(0)
        self._junk_spin.setSuffix(" B")
        self._junk_spin.setToolTip("TCP mode: random payload bytes to send")
        self._junk_spin.valueChanged.connect(self._mark_custom_if_manual)
        add_labeled(3, 2, "TCP Junk:", self._junk_spin)

        self._chk_ping = QCheckBox("Send Ping/Pong")
        self._chk_ping.setToolTip("Status mode: follow Status response with Ping/Pong RTT packet")
        self._chk_ping.setChecked(True)
        self._chk_ping.toggled.connect(self._mark_custom_if_manual)
        add_labeled(3, 3, "SLP Ping:", self._chk_ping)

        for c in (1, 3, 5, 7):
            grid.setColumnStretch(c, 1)
        cfg_lay.addLayout(grid)

        # Bottom Action & Proxy Row
        ctrl = QHBoxLayout()
        ctrl.setSpacing(10)

        px_lbl = QLabel("SOCKS5 File:")
        px_lbl.setProperty("role", "muted")
        ctrl.addWidget(px_lbl)

        self._proxy_edit = QLineEdit("")
        self._proxy_edit.setPlaceholderText("Optional: proxies.txt (adaptive health-scored pool)")
        self._proxy_edit.setFixedHeight(34)
        ctrl.addWidget(self._proxy_edit, stretch=1)

        btn_browse = QPushButton("Browse...")
        btn_browse.setFixedHeight(34)
        btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_browse.clicked.connect(self._browse_proxy)
        ctrl.addWidget(btn_browse)

        self._btn_start = QPushButton("▶ Start Test")
        self._btn_start.setFixedHeight(34)
        self._btn_start.setProperty("variant", "success")
        self._btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_start.clicked.connect(self.start_test)
        ctrl.addWidget(self._btn_start)

        self._btn_stop = QPushButton("■ Stop")
        self._btn_stop.setFixedHeight(34)
        self._btn_stop.setProperty("variant", "danger")
        self._btn_stop.setEnabled(False)
        self._btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_stop.clicked.connect(self.stop_test)
        ctrl.addWidget(self._btn_stop)

        self._btn_export = QPushButton("Export JSON")
        self._btn_export.setFixedHeight(34)
        self._btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_export.clicked.connect(self._export_json)
        ctrl.addWidget(self._btn_export)

        cfg_lay.addLayout(ctrl)
        root.addWidget(cfg_card)

        # Progress bar
        self._progress = QProgressBar()
        self._progress.setRange(0, 1000)
        self._progress.setValue(0)
        root.addWidget(self._progress)

        # 5 KPI Cards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self._card_rps = StatCard("Current Rate", "0", "#38BDF8", "req/s")
        self._card_attempts = StatCard("Total Attempts", "0", "#F1F5F9", "elapsed 0.0s")
        self._card_ok = StatCard("Succeeded (OK)", "0", "#10B981", "0.0%")
        self._card_fail = StatCard("Failed", "0", "#EF4444", "0 errors")
        self._card_lat = StatCard("Latency p50 / p95 / p99", "0 / 0 / 0", "#F59E0B", "avg 0.0 ms")
        self._card_lat.set_value_font_size(15)

        for card in (
            self._card_rps,
            self._card_attempts,
            self._card_ok,
            self._card_fail,
            self._card_lat,
        ):
            kpi_row.addWidget(card, stretch=1)
        root.addLayout(kpi_row)

        # Middle/Bottom Split: Chart + Console (left) | Exception Table (right)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter, stretch=1)

        left_box = QWidget()
        left_lay = QVBoxLayout(left_box)
        left_lay.setContentsMargins(0, 0, 6, 0)
        left_lay.setSpacing(10)

        chart_frame = QFrame()
        chart_frame.setProperty("card", True)
        ch_lay = QVBoxLayout(chart_frame)
        ch_lay.setContentsMargins(8, 8, 8, 8)
        self._chart = LiveThroughputChart(max_points=80)
        ch_lay.addWidget(self._chart)
        left_lay.addWidget(chart_frame, stretch=3)

        self._console = QPlainTextEdit()
        self._console.setReadOnly(True)
        self._console.document().setMaximumBlockCount(500)
        self._console.setPlaceholderText("Realtime execution log will appear here...")
        left_lay.addWidget(self._console, stretch=2)
        splitter.addWidget(left_box)

        right_card = QFrame()
        right_card.setProperty("card", True)
        r_lay = QVBoxLayout(right_card)
        r_lay.setContentsMargins(12, 10, 12, 12)
        r_lay.setSpacing(8)
        err_title = QLabel("ERROR BREAKDOWN (EXCEPTIONS)")
        err_title.setProperty("role", "section")
        r_lay.addWidget(err_title)

        self._err_table = QTableWidget(0, 2)
        self._err_table.setHorizontalHeaderLabels(["Exception Type", "Count"])
        self._err_table.setAlternatingRowColors(True)
        self._err_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._err_table.verticalHeader().setVisible(False)
        self._err_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._err_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        r_lay.addWidget(self._err_table, stretch=1)

        splitter.addWidget(right_card)
        splitter.setSizes([660, 290])

    # --- Preset Handling ---
    def _on_preset_index_changed(self, index: int) -> None:
        preset: Optional[BenchmarkPreset] = self._preset_combo.itemData(index)
        if preset is None:
            self._preset_desc_lbl.setText(
                "Manual configuration — adjust parameters freely or select a built-in benchmark preset."
            )
            return
        self.apply_benchmark_preset(preset)

    def apply_benchmark_preset(self, preset: BenchmarkPreset) -> None:
        self._applying_preset = True
        try:
            self._mode_combo.setCurrentText(preset.mode)
            self._profile_combo.setCurrentText(preset.profile)
            self._threads_spin.setValue(preset.threads)
            self._conc_spin.setValue(preset.concurrency)
            self._dur_spin.setValue(preset.duration)
            self._rate_spin.setValue(preset.rate)
            self._ramp_spin.setValue(preset.ramp)
            self._timeout_spin.setValue(preset.timeout)
            self._namelen_spin.setValue(preset.name_len)
            self._chk_ping.setChecked(preset.ping)
            self._hold_spin.setValue(preset.hold)
            self._junk_spin.setValue(preset.junk)
            self._preset_desc_lbl.setText(preset.description)
        finally:
            self._applying_preset = False

        rate_txt = f"{preset.rate:,.0f}/s" if preset.rate > 0 else "unlimited"
        self.status_message.emit(
            f"Loaded preset '{preset.name}': mode={preset.mode}, profile={preset.profile}, "
            f"threads={preset.threads}, c={preset.concurrency}, rate={rate_txt}"
        )

    def _mark_custom_if_manual(self, *_args) -> None:
        if self._applying_preset:
            return
        if self._preset_combo.currentIndex() != 0:
            self._applying_preset = True
            try:
                self._preset_combo.setCurrentIndex(0)
                self._preset_desc_lbl.setText(
                    "Custom (modified) — parameters adjusted manually."
                )
            finally:
                self._applying_preset = False

    # --- Public helper for cross-page target handoff ---
    def load_target(
        self, host: str, port: int, fake_host: str = "", protocol: Optional[int] = None
    ) -> None:
        self._host_edit.setText(host)
        self._port_spin.setValue(port)
        self._fake_host_edit.setText(fake_host)
        if protocol is not None:
            for idx, (_, val) in enumerate(PROTOCOL_PRESETS):
                if val == protocol:
                    self._proto_combo.setCurrentIndex(idx)
                    return
            self._proto_combo.setCurrentText(str(protocol))

    def _browse_proxy(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select SOCKS5 Proxy File (host:port)", "", "Text Files (*.txt);;All Files (*)"
        )
        if path:
            self._proxy_edit.setText(path)

    @staticmethod
    def _parse_protocol(raw: str) -> int:
        s = raw.strip()
        for label, val in PROTOCOL_PRESETS:
            if s == label:
                return val
        m = re.search(r"\((-?\d+)\)", s)
        if m:
            return int(m.group(1))
        return int(s)

    def start_test(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        try:
            raw_h = self._host_edit.text().strip()
            host, parsed_p, explicit = parse_host_port(raw_h, self._port_spin.value())
            port = parsed_p if explicit else self._port_spin.value()
            protocol = self._parse_protocol(self._proto_combo.currentText())
        except ValueError as e:
            QMessageBox.critical(self, "Invalid Configuration", str(e))
            return

        proxies: list[str] = []
        pfile = self._proxy_edit.text().strip()
        if pfile:
            if not os.path.isfile(pfile):
                QMessageBox.critical(self, "File Not Found", f"Proxy file does not exist:\n{pfile}")
                return
            with open(pfile, encoding="utf-8") as f:
                proxies = [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
            if not proxies:
                QMessageBox.critical(self, "Empty Proxy File", "Proxy file contains no host:port entries.")
                return

        cfg = StressConfig(
            host=host,
            port=port,
            concurrency=self._conc_spin.value(),
            duration=self._dur_spin.value(),
            mode=self._mode_combo.currentText(),
            profile=self._profile_combo.currentText(),
            threads=self._threads_spin.value(),
            rate=self._rate_spin.value(),
            ramp=self._ramp_spin.value(),
            timeout=self._timeout_spin.value(),
            protocol=protocol,
            fake_host=self._fake_host_edit.text().strip() or host,
            name_len=self._namelen_spin.value(),
            hold=self._hold_spin.value(),
            junk=self._junk_spin.value(),
            ping=self._chk_ping.isChecked(),
            proxies=proxies,
            interval=0.4,
        )

        self._target_duration = cfg.duration
        self._last_summary = None
        self._chart.clear()
        self._err_table.setRowCount(0)
        self._err_row_map.clear()
        self._progress.setValue(0)
        self._btn_start.setEnabled(False)
        self._btn_stop.setEnabled(True)

        self._console.appendPlainText(
            f">>> Starting -> {cfg.host}:{cfg.port} | mode={cfg.mode} | profile={cfg.profile} | "
            f"threads={cfg.threads} | c={cfg.concurrency} | d={cfg.duration}s | rate={cfg.rate or 'unlimited'}"
            + (f" | proxies={len(proxies)}" if proxies else "")
        )
        self.status_message.emit(
            f"Running benchmark: {cfg.host}:{cfg.port} ({cfg.mode}, {cfg.profile}, {cfg.threads} threads)..."
        )

        worker = StressTestWorker(cfg, parent=self)
        worker.tick.connect(self._on_tick)
        worker.finished_summary.connect(self._on_finished)
        worker.error_occurred.connect(self._on_error)
        worker.finished.connect(worker.deleteLater)
        self._worker = worker
        worker.start()

    def stop_test(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_stop()
            self._console.appendPlainText(">>> Sending graceful stop signal to all worker threads...")
            self.status_message.emit("Stopping benchmark...")

    def _on_tick(self, snap: TickSnapshot) -> None:
        self._card_rps.set_value(f"{snap.rps:,.0f}", f"OK {snap.ok_rps:,.0f}/s • {snap.phase}")
        self._card_attempts.set_value(
            f"{snap.attempts:,}", f"{snap.elapsed:.1f}s • {snap.active_workers} active"
        )
        ok_pct = (snap.ok / snap.attempts * 100.0) if snap.attempts else 0.0
        self._card_ok.set_value(f"{snap.ok:,}", f"{ok_pct:.1f}% success")
        self._card_fail.set_value(f"{snap.fail:,}", f"{len(snap.errors)} error types")
        self._card_lat.set_value(
            f"{snap.p50:.1f} / {snap.p95:.1f} / {snap.p99:.1f}",
            f"avg {snap.avg_ms:.1f} ms",
        )

        self._chart.append_point(snap.elapsed, snap.rps, snap.ok_rps)

        if self._target_duration > 0:
            self._progress.setValue(min(1000, int(snap.elapsed / self._target_duration * 1000)))

        # In-place flicker-free error table updates
        for err_name, cnt in snap.errors.items():
            if err_name in self._err_row_map:
                row = self._err_row_map[err_name]
                self._err_table.item(row, 1).setText(f"{cnt:,}")
            else:
                row = self._err_table.rowCount()
                self._err_table.insertRow(row)
                self._err_row_map[err_name] = row
                self._err_table.setItem(row, 0, QTableWidgetItem(err_name))
                cnt_item = QTableWidgetItem(f"{cnt:,}")
                cnt_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._err_table.setItem(row, 1, cnt_item)

        self._console.appendPlainText(snap.line)

    def _on_finished(self, summary: dict[str, Any]) -> None:
        self._worker = None
        self._last_summary = summary
        self._btn_start.setEnabled(True)
        self._btn_stop.setEnabled(False)
        self._progress.setValue(1000)

        lat = summary["latency_ms"]
        self._card_rps.set_value(
            f"{summary['rate']:,.0f}",
            f"avg req/s ({summary.get('threads', 1)}T • {summary.get('profile', 'constant')})",
        )
        self._card_attempts.set_value(f"{summary['attempts']:,}", f"total {summary['duration']:.2f}s")
        ok_pct = (summary["ok"] / summary["attempts"] * 100.0) if summary["attempts"] else 0.0
        self._card_ok.set_value(f"{summary['ok']:,}", f"{ok_pct:.1f}% success")
        self._card_fail.set_value(f"{summary['fail']:,}", f"{len(summary['errors'])} error types")
        self._card_lat.set_value(
            f"{lat['p50']:.1f} / {lat['p95']:.1f} / {lat['p99']:.1f}",
            f"min {lat['min']:.1f} • avg {lat['avg']:.1f} • max {lat['max']:.1f} ms",
        )

        self._console.appendPlainText(
            f"=== COMPLETED ({summary['duration']:.2f}s) | attempts={summary['attempts']:,} | "
            f"ok={summary['ok']:,} | fail={summary['fail']:,} | avg={summary['rate']:,.0f} req/s | "
            f"p50={lat['p50']:.1f}ms p95={lat['p95']:.1f}ms p99={lat['p99']:.1f}ms ==="
        )
        self.status_message.emit(
            f"Benchmark completed: {summary['ok']:,}/{summary['attempts']:,} OK ({summary['rate']:,.0f} req/s)"
        )

    def _on_error(self, err: str) -> None:
        self._worker = None
        self._btn_start.setEnabled(True)
        self._btn_stop.setEnabled(False)
        self._console.appendPlainText(f"[ERROR] {err}")
        self.status_message.emit(f"Error: {err}")

    def _export_json(self) -> None:
        if not self._last_summary:
            QMessageBox.information(self, "No Data", "Complete a test run before exporting JSON.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Stress Test Report JSON", "mc-server-tester_result.json", "JSON Files (*.json)"
        )
        if path:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self._last_summary, f, ensure_ascii=False, indent=2)
            self.status_message.emit(f"Exported JSON report: {path}")

    def cleanup(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_stop()
            self._worker.wait(1500)
