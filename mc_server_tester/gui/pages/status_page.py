"""Minecraft Server Status Inspector + Parallel Batch Watchlist Page."""
from __future__ import annotations

import json
from typing import Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...models import ServerStatusResult
from ...protocol.dns_srv import parse_host_port
from ..widgets.motd_banner import MotdBannerWidget
from ..widgets.stepper_input import ModernDoubleSpinBox, ModernSpinBox
from ..workers import BatchStatusWorker, StatusCheckWorker


DEFAULT_WATCHLIST: list[tuple[str, int, str]] = [
    ("mc.hypixel.net", 25565, "java"),
    ("play.cubecraft.net", 25565, "java"),
    ("play.lbsg.net", 19132, "bedrock"),
    ("127.0.0.1", 25565, "java"),
]


class StatusPage(QWidget):
    # (host, port, fake_host, protocol_or_None)
    transfer_to_stress = pyqtSignal(str, int, str, object)
    status_message = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._worker: Optional[StatusCheckWorker] = None
        self._batch_worker: Optional[BatchStatusWorker] = None
        self._last_result: Optional[ServerStatusResult] = None
        self._watchlist: list[tuple[str, int, str]] = list(DEFAULT_WATCHLIST)
        self._watchlist_results: dict[int, ServerStatusResult] = {}

        self._auto_timer = QTimer(self)
        self._auto_timer.setInterval(5000)
        self._auto_timer.timeout.connect(self._on_auto_refresh)

        self._build_ui()
        self._refresh_watchlist_table()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(14)

        # Page header
        hdr = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        t = QLabel("Minecraft Server Status Inspector")
        t.setProperty("role", "page_title")
        s = QLabel("Inspect Java (Modern + Legacy), Bedrock (RakNet UDP), DNS SRV Cache & Parallel Watchlist")
        s.setProperty("role", "page_sub")
        title_box.addWidget(t)
        title_box.addWidget(s)
        hdr.addLayout(title_box)
        hdr.addStretch(1)

        self._btn_to_stress = QPushButton("Send to Stress Test →")
        self._btn_to_stress.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_to_stress.clicked.connect(self._emit_transfer_to_stress)
        hdr.addWidget(self._btn_to_stress)
        root.addLayout(hdr)

        # Query Card
        qcard = QFrame()
        qcard.setProperty("card", True)
        qlay = QVBoxLayout(qcard)
        qlay.setContentsMargins(14, 12, 14, 12)
        qlay.setSpacing(10)

        r0 = QHBoxLayout()
        r0.setSpacing(14)
        lbl_ed = QLabel("Edition:")
        lbl_ed.setProperty("role", "muted")
        r0.addWidget(lbl_ed)

        self._rb_java = QRadioButton("Java Edition")
        self._rb_java.setChecked(True)
        self._rb_java.toggled.connect(self._on_edition_toggled)
        r0.addWidget(self._rb_java)

        self._rb_bedrock = QRadioButton("Bedrock Edition (UDP)")
        r0.addWidget(self._rb_bedrock)

        self._chk_srv = QCheckBox("Auto-resolve DNS SRV")
        self._chk_srv.setToolTip("Automatically resolve _minecraft._tcp.<domain> SRV records (with TTL cache)")
        self._chk_srv.setChecked(True)
        r0.addWidget(self._chk_srv)

        self._chk_auto = QCheckBox("Auto Refresh (5s)")
        self._chk_auto.toggled.connect(self._on_auto_toggled)
        r0.addWidget(self._chk_auto)

        r0.addStretch(1)
        qlay.addLayout(r0)

        r1 = QHBoxLayout()
        r1.setSpacing(10)

        self._host_combo = QComboBox()
        self._host_combo.setEditable(True)
        self._host_combo.addItems(
            ["mc.hypixel.net", "play.cubecraft.net", "127.0.0.1", "localhost:25565"]
        )
        self._host_combo.setMinimumWidth(170)
        self._host_combo.setFixedHeight(34)
        if self._host_combo.lineEdit() is not None:
            self._host_combo.lineEdit().setPlaceholderText("Enter server IP or domain (e.g. mc.hypixel.net)")
            self._host_combo.lineEdit().returnPressed.connect(self.trigger_check)
        r1.addWidget(self._host_combo, stretch=3)

        lbl_port = QLabel("Port:")
        lbl_port.setProperty("role", "muted")
        r1.addWidget(lbl_port)

        self._port_spin = ModernSpinBox()
        self._port_spin.setRange(1, 65535)
        self._port_spin.setValue(25565)
        self._port_spin.setFixedWidth(134)
        r1.addWidget(self._port_spin)

        lbl_to = QLabel("Timeout:")
        lbl_to.setProperty("role", "muted")
        r1.addWidget(lbl_to)

        self._timeout_spin = ModernDoubleSpinBox()
        self._timeout_spin.setRange(0.5, 30.0)
        self._timeout_spin.setDecimals(1)
        self._timeout_spin.setSingleStep(0.5)
        self._timeout_spin.setValue(5.0)
        self._timeout_spin.setSuffix(" s")
        self._timeout_spin.setFixedWidth(124)
        r1.addWidget(self._timeout_spin)

        self._btn_check = QPushButton("Check Status")
        self._btn_check.setFixedHeight(34)
        self._btn_check.setProperty("variant", "primary")
        self._btn_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_check.clicked.connect(self.trigger_check)
        r1.addWidget(self._btn_check)

        self._btn_add_wl = QPushButton("+ Watchlist")
        self._btn_add_wl.setFixedHeight(34)
        self._btn_add_wl.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_add_wl.clicked.connect(self._add_current_to_watchlist)
        r1.addWidget(self._btn_add_wl)

        qlay.addLayout(r1)
        root.addWidget(qcard)

        # Rich Minecraft Server Banner
        self._banner = MotdBannerWidget()
        root.addWidget(self._banner)

        # Sub-tabs: Watchlist vs Players & JSON
        self._subtabs = QTabWidget()
        root.addWidget(self._subtabs, stretch=1)

        # Sub-tab 1: Watchlist
        wl_tab = QWidget()
        wl_lay = QVBoxLayout(wl_tab)
        wl_lay.setContentsMargins(12, 10, 12, 12)
        wl_lay.setSpacing(8)

        wl_bar = QHBoxLayout()
        wl_hint = QLabel("Double-click any server row to inspect full MOTD & JSON details.")
        wl_hint.setProperty("role", "muted")
        wl_bar.addWidget(wl_hint)
        wl_bar.addStretch(1)

        self._btn_ping_all = QPushButton("▶ Ping All Parallel")
        self._btn_ping_all.setProperty("variant", "success")
        self._btn_ping_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_ping_all.clicked.connect(self.trigger_batch_check)
        wl_bar.addWidget(self._btn_ping_all)

        btn_remove_wl = QPushButton("Remove Selected")
        btn_remove_wl.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_remove_wl.clicked.connect(self._remove_selected_watchlist)
        wl_bar.addWidget(btn_remove_wl)
        wl_lay.addLayout(wl_bar)

        self._wl_table = QTableWidget(0, 6)
        self._wl_table.setHorizontalHeaderLabels(
            ["Server", "Edition", "Status", "Ping", "Players", "Version / Error"]
        )
        self._wl_table.setAlternatingRowColors(True)
        self._wl_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._wl_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._wl_table.verticalHeader().setVisible(False)
        hdr_wl = self._wl_table.horizontalHeader()
        hdr_wl.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr_wl.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr_wl.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr_wl.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr_wl.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr_wl.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self._wl_table.cellDoubleClicked.connect(self._on_watchlist_double_click)
        wl_lay.addWidget(self._wl_table, stretch=1)

        self._subtabs.addTab(wl_tab, "Watchlist (Batch Ping)")

        # Sub-tab 2: Player Sample & Raw JSON
        detail_tab = QWidget()
        det_lay = QVBoxLayout(detail_tab)
        det_lay.setContentsMargins(12, 10, 12, 12)
        det_lay.setSpacing(8)

        det_bar = QHBoxLayout()
        det_lbl = QLabel("Player Sample & Raw JSON Response")
        det_lbl.setProperty("role", "muted")
        det_bar.addWidget(det_lbl)
        det_bar.addStretch(1)

        btn_copy = QPushButton("Copy JSON")
        btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_copy.clicked.connect(self._copy_json)
        det_bar.addWidget(btn_copy)

        btn_save = QPushButton("Save JSON...")
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.clicked.connect(self._save_json)
        det_bar.addWidget(btn_save)
        det_lay.addLayout(det_bar)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        self._players_table = QTableWidget(0, 2)
        self._players_table.setHorizontalHeaderLabels(["Player Name", "UUID"])
        self._players_table.setAlternatingRowColors(True)
        self._players_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._players_table.verticalHeader().setVisible(False)
        self._players_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._players_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        splitter.addWidget(self._players_table)

        self._json_view = QPlainTextEdit()
        self._json_view.setReadOnly(True)
        self._json_view.setPlaceholderText("Full raw JSON response will appear here...")
        splitter.addWidget(self._json_view)
        splitter.setSizes([300, 560])
        det_lay.addWidget(splitter, stretch=1)

        self._subtabs.addTab(detail_tab, "Player Sample && JSON Details")

    def _on_edition_toggled(self) -> None:
        if self._rb_bedrock.isChecked() and self._port_spin.value() == 25565:
            self._port_spin.setValue(19132)
        elif self._rb_java.isChecked() and self._port_spin.value() == 19132:
            self._port_spin.setValue(25565)

    def _on_auto_toggled(self, enabled: bool) -> None:
        if enabled:
            self._auto_timer.start()
            self.trigger_check()
        else:
            self._auto_timer.stop()

    def _on_auto_refresh(self) -> None:
        if self._worker is None or not self._worker.isRunning():
            self.trigger_check()

    def trigger_check(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        addr = self._host_combo.currentText().strip()
        if not addr:
            QMessageBox.warning(self, "Missing Address", "Please enter a server IP or domain.")
            return

        if self._host_combo.findText(addr) == -1:
            self._host_combo.insertItem(0, addr)

        edition = "bedrock" if self._rb_bedrock.isChecked() else "java"
        port = self._port_spin.value()
        timeout = self._timeout_spin.value()
        use_srv = self._chk_srv.isChecked()

        self._btn_check.setEnabled(False)
        self._btn_check.setText("Checking...")
        self._banner.set_checking(f"{addr}:{port} ({edition.upper()})")
        self.status_message.emit(f"Pinging {addr}:{port} ({edition.upper()})...")

        worker = StatusCheckWorker(addr, port, edition, timeout, use_srv, parent=self)
        worker.finished_result.connect(self._on_status_done)
        worker.finished.connect(worker.deleteLater)
        self._worker = worker
        worker.start()

    def _on_status_done(self, res: ServerStatusResult) -> None:
        self._worker = None
        self._last_result = res
        self._btn_check.setEnabled(True)
        self._btn_check.setText("Check Status")

        self._banner.update_result(res)
        self._populate_details(res)

        if res.online:
            ms = f"{res.ping_latency_ms:.1f}ms" if res.ping_latency_ms is not None else "N/A"
            self.status_message.emit(
                f"ONLINE: {res.resolved_host}:{res.resolved_port} — {res.players_online}/{res.players_max} players ({ms})"
            )
        else:
            self.status_message.emit(f"OFFLINE: {res.input_host}:{res.input_port} — {res.error}")

    def _populate_details(self, res: ServerStatusResult) -> None:
        self._players_table.setRowCount(len(res.players_sample))
        for r, p in enumerate(res.players_sample):
            self._players_table.setItem(r, 0, QTableWidgetItem(p["name"]))
            self._players_table.setItem(r, 1, QTableWidgetItem(p["id"]))
        self._json_view.setPlainText(json.dumps(res.to_dict(), ensure_ascii=False, indent=2))

    # --- Watchlist ---
    def _refresh_watchlist_table(self) -> None:
        self._wl_table.setRowCount(len(self._watchlist))
        for row, (host, port, edition) in enumerate(self._watchlist):
            self._wl_table.setItem(row, 0, QTableWidgetItem(f"{host}:{port}"))
            self._wl_table.setItem(row, 1, QTableWidgetItem(edition.upper()))
            res = self._watchlist_results.get(row)
            if res is None:
                self._wl_table.setItem(row, 2, QTableWidgetItem("Not checked"))
                self._wl_table.setItem(row, 3, QTableWidgetItem("—"))
                self._wl_table.setItem(row, 4, QTableWidgetItem("—"))
                self._wl_table.setItem(row, 5, QTableWidgetItem("—"))
            else:
                st_item = QTableWidgetItem("● ONLINE" if res.online else "● OFFLINE")
                st_item.setForeground(QColor("#34D399" if res.online else "#F87171"))
                self._wl_table.setItem(row, 2, st_item)
                ping_s = f"{res.ping_latency_ms:.1f} ms" if res.ping_latency_ms is not None else "—"
                self._wl_table.setItem(row, 3, QTableWidgetItem(ping_s))
                pl_s = f"{res.players_online:,} / {res.players_max:,}" if res.online else "0 / 0"
                self._wl_table.setItem(row, 4, QTableWidgetItem(pl_s))
                info_s = res.version_name if res.online else (res.error or "Offline")
                self._wl_table.setItem(row, 5, QTableWidgetItem(info_s))

    def _add_current_to_watchlist(self) -> None:
        raw = self._host_combo.currentText().strip()
        if not raw:
            return
        edition = "bedrock" if self._rb_bedrock.isChecked() else "java"
        try:
            h, p, explicit = parse_host_port(raw, self._port_spin.value())
            final_p = p if explicit else self._port_spin.value()
        except ValueError:
            return
        entry = (h, final_p, edition)
        if entry not in self._watchlist:
            self._watchlist.append(entry)
            self._refresh_watchlist_table()
            self.status_message.emit(f"Added {h}:{final_p} ({edition}) to Watchlist.")

    def _remove_selected_watchlist(self) -> None:
        rows = sorted({idx.row() for idx in self._wl_table.selectedIndexes()}, reverse=True)
        if not rows:
            return
        for r in rows:
            if 0 <= r < len(self._watchlist):
                self._watchlist.pop(r)
        self._watchlist_results.clear()
        self._refresh_watchlist_table()

    def trigger_batch_check(self) -> None:
        if self._batch_worker is not None and self._batch_worker.isRunning():
            return
        if not self._watchlist:
            return
        self._btn_ping_all.setEnabled(False)
        self._btn_ping_all.setText("Pinging...")
        self.status_message.emit(f"Pinging {len(self._watchlist)} servers in parallel...")

        targets = [(h, p, ed) for h, p, ed in self._watchlist]
        worker = BatchStatusWorker(
            targets,
            timeout=self._timeout_spin.value(),
            resolve_srv=self._chk_srv.isChecked(),
            parent=self,
        )
        worker.finished_batch.connect(self._on_batch_done)
        worker.finished.connect(worker.deleteLater)
        self._batch_worker = worker
        worker.start()

    def _on_batch_done(self, results: list[ServerStatusResult]) -> None:
        self._batch_worker = None
        self._btn_ping_all.setEnabled(True)
        self._btn_ping_all.setText("▶ Ping All Parallel")
        self._watchlist_results = {i: r for i, r in enumerate(results)}
        self._refresh_watchlist_table()
        online_cnt = sum(1 for r in results if r.online)
        self.status_message.emit(f"Watchlist complete: {online_cnt}/{len(results)} servers ONLINE.")

    def _on_watchlist_double_click(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._watchlist):
            h, p, ed = self._watchlist[row]
            self._host_combo.setCurrentText(h)
            self._port_spin.setValue(p)
            self._rb_bedrock.setChecked(ed == "bedrock")
            self._rb_java.setChecked(ed == "java")
            res = self._watchlist_results.get(row)
            if res is not None:
                self._last_result = res
                self._banner.update_result(res)
                self._populate_details(res)
                self._subtabs.setCurrentIndex(1)
            else:
                self.trigger_check()

    # --- Export & Transfer ---
    def _copy_json(self) -> None:
        if not self._last_result:
            return
        QApplication.clipboard().setText(
            json.dumps(self._last_result.to_dict(), ensure_ascii=False, indent=2)
        )
        self.status_message.emit("Copied status JSON to clipboard.")

    def _save_json(self) -> None:
        if not self._last_result:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Server Status JSON",
            f"status_{self._last_result.input_host.replace(':', '_')}.json",
            "JSON Files (*.json)",
        )
        if path:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self._last_result.to_dict(), f, ensure_ascii=False, indent=2)
            self.status_message.emit(f"Saved status JSON to {path}")

    def _emit_transfer_to_stress(self) -> None:
        res = self._last_result
        if res and res.resolved_host:
            fake = res.input_host if res.input_host != res.resolved_host else ""
            self.transfer_to_stress.emit(res.resolved_host, res.resolved_port, fake, res.protocol)
        else:
            raw = self._host_combo.currentText().strip() or "127.0.0.1"
            try:
                h, p, exp = parse_host_port(raw, self._port_spin.value())
                self.transfer_to_stress.emit(h, p if exp else self._port_spin.value(), "", None)
            except ValueError:
                self.transfer_to_stress.emit("127.0.0.1", 25565, "", None)

    def cleanup(self) -> None:
        self._auto_timer.stop()
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(800)
        if self._batch_worker is not None and self._batch_worker.isRunning():
            self._batch_worker.wait(800)
