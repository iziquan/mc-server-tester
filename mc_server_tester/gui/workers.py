"""Background QThread workers bridging asyncio core logic with PyQt6 signals."""
from __future__ import annotations

import asyncio
from typing import Optional

from PyQt6.QtCore import QThread, pyqtSignal

from ..core.engine import run as run_stress_engine
from ..core.status_checker import check_server_status, check_servers_batch
from ..models import ServerStatusResult, StressConfig, TickSnapshot


class StatusCheckWorker(QThread):
    finished_result = pyqtSignal(object)

    def __init__(
        self,
        address: str,
        port: Optional[int],
        edition: str,
        timeout: float,
        resolve_srv: bool,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._address = address
        self._port = port
        self._edition = edition
        self._timeout = timeout
        self._resolve_srv = resolve_srv

    def run(self) -> None:
        try:
            res = asyncio.run(
                check_server_status(
                    address=self._address,
                    port=self._port,
                    edition=self._edition,
                    timeout=self._timeout,
                    resolve_srv=self._resolve_srv,
                )
            )
        except Exception as e:
            res = ServerStatusResult(
                online=False,
                edition=self._edition,
                input_host=self._address,
                input_port=self._port or (19132 if self._edition == "bedrock" else 25565),
                error=f"{type(e).__name__}: {e}",
            )
        self.finished_result.emit(res)


class BatchStatusWorker(QThread):
    finished_batch = pyqtSignal(list)

    def __init__(
        self,
        targets: list[tuple[str, Optional[int], str]],
        timeout: float = 4.0,
        resolve_srv: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._targets = targets
        self._timeout = timeout
        self._resolve_srv = resolve_srv

    def run(self) -> None:
        try:
            results = asyncio.run(
                check_servers_batch(
                    self._targets, timeout=self._timeout, resolve_srv=self._resolve_srv
                )
            )
        except Exception:
            results = []
        self.finished_batch.emit(results)


class StressTestWorker(QThread):
    tick = pyqtSignal(object)
    finished_summary = pyqtSignal(dict)
    error_occurred = pyqtSignal(str)

    def __init__(self, cfg: StressConfig, parent=None) -> None:
        super().__init__(parent)
        self._cfg = cfg
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._stop_event: Optional[asyncio.Event] = None
        self._stop_requested = False

    def request_stop(self) -> None:
        self._stop_requested = True
        loop = self._loop
        ev = self._stop_event
        if loop is not None and ev is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(ev.set)
            except RuntimeError:
                pass

    def _on_ready(self, loop: asyncio.AbstractEventLoop, stop_ev: asyncio.Event) -> None:
        self._loop = loop
        self._stop_event = stop_ev
        if self._stop_requested:
            stop_ev.set()

    def _on_tick(self, snap: TickSnapshot) -> None:
        self.tick.emit(snap)

    def run(self) -> None:
        try:
            stats = asyncio.run(
                run_stress_engine(
                    self._cfg,
                    on_tick=self._on_tick,
                    on_ready=self._on_ready,
                    install_signals=False,
                )
            )
            self.finished_summary.emit(stats.summary_dict(self._cfg))
        except Exception as e:
            self.error_occurred.emit(f"{type(e).__name__}: {e}")
        finally:
            self._loop = None
            self._stop_event = None
