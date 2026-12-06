"""Mission queue sidebar window (Phase 18 UI deferral).

A standalone window holding a compact priority-sorted view of every
open incident. Thin wrapper over :class:`IncidentQueue` so the Dispatch
Console can keep its own in-line queue and still show a dedicated
"mission queue" window when operators want one always-on-top.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QLabel,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application
from ..core.events import TOPIC_INCIDENT_CREATED, TOPIC_INCIDENT_UPDATED
from . import theme
from .incident_queue import IncidentQueue


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


class MissionQueueWindow(QMainWindow):
    """Live mission queue, priority-sorted, flashing on new incidents."""

    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self.setWindowTitle("Mission queue")
        self.resize(520, 540)
        self.setObjectName("MissionQueueWindow")

        root = QWidget(self)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)

        title = QLabel("Mission queue")
        f = QFont()
        f.setPointSize(13)
        f.setWeight(QFont.Weight.Bold)
        title.setFont(f)
        lay.addWidget(title)

        self._counter = QLabel("0 open")
        self._counter.setStyleSheet(f"color: {theme.TEXT_MUTED};")
        lay.addWidget(self._counter)

        self.queue = IncidentQueue(app=app)
        lay.addWidget(self.queue, 1)
        self.setCentralWidget(root)

        self._flash_on = False
        self._flash_timer = QTimer(self)
        self._flash_timer.setInterval(500)
        self._flash_timer.timeout.connect(self._flash_tick)
        self._flash_remaining_s = 0.0

        app.event_bus.subscribe(
            TOPIC_INCIDENT_CREATED, self._on_created, deliver=_qt_deliver
        )
        app.event_bus.subscribe(
            TOPIC_INCIDENT_UPDATED, self._on_updated, deliver=_qt_deliver
        )
        self._refresh_counter()

    # ------------------------------------------------------------------

    def _on_created(self, _payload: Any) -> None:
        self._refresh_counter()
        self._trigger_flash(seconds=4.0)

    def _on_updated(self, _payload: Any) -> None:
        self._refresh_counter()

    def _refresh_counter(self) -> None:
        if self.app.incidents is None:
            self._counter.setText("—")
            return
        open_count = sum(
            1 for i in self.app.incidents.all() if not i.resolved_at
        )
        self._counter.setText(f"{open_count} open")

    def _trigger_flash(self, *, seconds: float) -> None:
        self._flash_remaining_s = seconds
        self._flash_on = True
        self._apply_flash()
        if not self._flash_timer.isActive():
            self._flash_timer.start()

    def _flash_tick(self) -> None:
        self._flash_remaining_s -= self._flash_timer.interval() / 1000.0
        if self._flash_remaining_s <= 0:
            self._flash_on = False
            self._apply_flash()
            self._flash_timer.stop()
            return
        self._flash_on = not self._flash_on
        self._apply_flash()

    def _apply_flash(self) -> None:
        if self._flash_on:
            self._counter.setStyleSheet(
                f"color: {theme.STATUS_WARN}; font-weight: bold;"
            )
        else:
            self._counter.setStyleSheet(f"color: {theme.TEXT_MUTED};")
