"""Modern PyQt6 Stress-Test Dashboard Page with Quick Presets, Antialiased LiveChart & O(1) Stats."""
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
from ...models import PROTOCOL_PRESETS, STRESS_MODES, StressConfig, TickSnapshot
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

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        # Header + Quick Presets
        hdr = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        t = QLabel(f"{__app_name__} — Load Benchmark")
        t.setProperty("role", "page_title")
        s = QLabel("Pre-resolved DNS • Coalesced Frames • O(1) Limiter & Latency Histogram")
        s.setProperty("role", "page_sub")
        title_box.addWidget(t)
        title_box.addWidget(s)
        hdr.addLayout(title_box)
        hdr.addStretch(1)

        presets_box = QHBoxLayout()
        presets_box.setSpacing(6)
        for label, fn in [
            ("Status 200/s", lambda: self._apply_preset("status", 80, 20, 200, 0, True, 0, 0)),
            ("Status Max", lambda: self._apply_preset("status", 250, 30, 0, 3, True, 0, 0)),
            ("Login 1.21", lambda: self._apply_preset("login", 150, 30, 500, 5, False, 0, 0)),
            ("TCP Hold 2s", lambda: self._apply_preset("tcp", 200, 20, 0, 2, False, 2.0, 0)),
        ]:
            btn = QPushButton(label)
            btn.setProperty("variant", "pill")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(fn)
            presets_box.addWidget(btn)
        hdr.addLayout(presets_box)
        root.addLayout(hdr)

        # Config Card
        cfg_card = QFrame()
        cfg_card.setProperty("card", True)
        cfg_lay = QVBoxLayout(cfg_card)
        cfg_lay.setContentsMargins(14, 12, 14, 12)
        cfg_lay.setSpacing(10)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        def add_labeled(row: int, col: int, text: str, widget: QWidget) -> None:
            lbl = QLabel(text)
            lbl.setProperty("role", "muted")
            grid.addWidget(lbl, row, col * 2)
            grid.addWidget(widget, row, col * 2 + 1)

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
        add_labeled(0, 2, "Mode:", self._mode_combo)

        self._proto_combo = QComboBox()
        self._proto_combo.setEditable(True)
        self._proto_combo.setFixedHeight(34)
        self._proto_combo.addItems([p[0] for p in PROTOCOL_PRESETS])
        self._proto_combo.setCurrentIndex(2)  # 767
        add_labeled(0, 3, "Protocol:", self._proto_combo)

        self._conc_spin = ModernSpinBox()
        self._conc_spin.setRange(1, 10000)
        self._conc_spin.setSingleStep(10)
        self._conc_spin.setValue(100)
        add_labeled(1, 0, "Concurrency:", self._conc_spin)

        self._dur_spin = ModernDoubleSpinBox()
        self._dur_spin.setRange(0.0, 86400.0)
        self._dur_spin.setDecimals(1)
        self._dur_spin.setSingleStep(5.0)
        self._dur_spin.setValue(30.0)
        self._dur_spin.setSuffix(" s")
        self._dur_spin.setToolTip("Test duration in seconds (0 = unlimited)")
        add_labeled(1, 1, "Duration:", self._dur_spin)

        self._rate_spin = ModernDoubleSpinBox()
        self._rate_spin.setRange(0.0, 1000000.0)
        self._rate_spin.setDecimals(0)
        self._rate_spin.setSingleStep(50.0)
        self._rate_spin.setValue(0.0)
        self._rate_spin.setSuffix(" /s")
        self._rate_spin.setToolTip("Global req/s rate limit (0 = unlimited)")
        add_labeled(1, 2, "Rate Limit:", self._rate_spin)

        self._ramp_spin = ModernDoubleSpinBox()
        self._ramp_spin.setRange(0.0, 600.0)
        self._ramp_spin.setDecimals(1)
        self._ramp_spin.setSingleStep(1.0)
        self._ramp_spin.setValue(0.0)
        self._ramp_spin.setSuffix(" s")
        add_labeled(1, 3, "Ramp-up:", self._ramp_spin)

        self._fake_host_edit = QLineEdit("")
        self._fake_host_edit.setPlaceholderText("Default = Host")
        self._fake_host_edit.setFixedHeight(34)
        add_labeled(2, 0, "Fake Host:", self._fake_host_edit)

        self._timeout_spin = ModernDoubleSpinBox()
        self._timeout_spin.setRange(0.5, 60.0)
        self._timeout_spin.setDecimals(1)
        self._timeout_spin.setSingleStep(0.5)
        self._timeout_spin.setValue(5.0)
        self._timeout_spin.setSuffix(" s")
        add_labeled(2, 1, "Timeout:", self._timeout_spin)

        self._namelen_spin = ModernSpinBox()
        self._namelen_spin.setRange(3, 16)
        self._namelen_spin.setValue(10)
        add_labeled(2, 2, "Name Len:", self._namelen_spin)

        self._hold_spin = ModernDoubleSpinBox()
        self._hold_spin.setRange(0.0, 300.0)
        self._hold_spin.setDecimals(1)
        self._hold_spin.setSingleStep(0.5)
        self._hold_spin.setValue(0.0)
        self._hold_spin.setSuffix(" s")
        self._hold_spin.setToolTip("TCP mode: connection hold duration (seconds)")
        add_labeled(2, 3, "TCP Hold:", self._hold_spin)

        self._junk_spin = ModernSpinBox()
        self._junk_spin.setRange(0, 65536)
        self._junk_spin.setSingleStep(64)
        self._junk_spin.setValue(0)
        self._junk_spin.setSuffix(" B")
        self._junk_spin.setToolTip("TCP mode: random payload bytes to send")
        add_labeled(3, 0, "TCP Junk:", self._junk_spin)

        px_lbl = QLabel("SOCKS5 File:")
        px_lbl.setProperty("role", "muted")
        grid.addWidget(px_lbl, 3, 2)

        px_wrap = QWidget()
        px_lay = QHBoxLayout(px_wrap)
        px_lay.setContentsMargins(0, 0, 0, 0)
        px_lay.setSpacing(6)
        self._proxy_edit = QLineEdit("")
        self._proxy_edit.setPlaceholderText("Optional: proxies.txt (host:port)")
        self._proxy_edit.setFixedHeight(34)
        btn_browse = QPushButton("Browse...")
        btn_browse.setFixedHeight(34)
        btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_browse.clicked.connect(self._browse_proxy)
        px_lay.addWidget(self._proxy_edit, stretch=1)
        px_lay.addWidget(btn_browse)
        grid.addWidget(px_wrap, 3, 3, 1, 5)

        for c in (1, 3, 5, 7):
            grid.setColumnStretch(c, 1)
        cfg_lay.addLayout(grid)

        # Dedicated action row (clean spacing, never cramped)
        ctrl = QHBoxLayout()
        ctrl.setSpacing(10)

        self._chk_ping = QCheckBox("Send Ping/Pong (status mode)")
        self._chk_ping.setChecked(True)
        ctrl.addWidget(self._chk_ping)
        ctrl.addStretch(1)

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

    def _apply_preset(
        self,
        mode: str,
        conc: int,
        dur: float,
        rate: float,
        ramp: float,
        ping: bool,
        hold: float,
        junk: int,
    ) -> None:
        self._mode_combo.setCurrentText(mode)
        self._conc_spin.setValue(conc)
        self._dur_spin.setValue(dur)
        self._rate_spin.setValue(rate)
        self._ramp_spin.setValue(ramp)
        self._chk_ping.setChecked(ping)
        self._hold_spin.setValue(hold)
        self._junk_spin.setValue(junk)
        self.status_message.emit(f"Applied preset: mode={mode}, c={conc}, rate={rate or 'unlimited'}")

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
            f">>> Starting -> {cfg.host}:{cfg.port} | mode={cfg.mode} | "
            f"c={cfg.concurrency} | d={cfg.duration}s | rate={cfg.rate or 'unlimited'}"
            + (f" | proxies={len(proxies)}" if proxies else "")
        )
        self.status_message.emit(f"Running stress test: {cfg.host}:{cfg.port} ({cfg.mode})...")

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
            self._console.appendPlainText(">>> Sending graceful stop signal...")
            self.status_message.emit("Stopping stress test...")

    def _on_tick(self, snap: TickSnapshot) -> None:
        self._card_rps.set_value(f"{snap.rps:,.0f}", f"OK {snap.ok_rps:,.0f}/s")
        self._card_attempts.set_value(f"{snap.attempts:,}", f"elapsed {snap.elapsed:.1f}s")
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
        self._card_rps.set_value(f"{summary['rate']:,.0f}", "avg req/s")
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
            f"Stress test completed: {summary['ok']:,}/{summary['attempts']:,} OK ({summary['rate']:,.0f} req/s)"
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
