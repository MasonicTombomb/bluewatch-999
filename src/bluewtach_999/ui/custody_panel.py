"""Custody capacity panel (Phase 12 UI deferral).

Read-only observability of police custody suites. Refreshes on
``custody.booked`` and ``custody.released``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QHeaderView,
    QLabel,
    QMainWindow,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


_TOPICS = ("custody.booked", "custody.released")


class CustodyPanel(QMainWindow):
    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self.setWindowTitle("Custody")
        self.resize(640, 420)

        root = QWidget(self)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        title = QLabel("Custody capacity")
        f = QFont()
        f.setPointSize(14)
        f.setWeight(QFont.Weight.Bold)
        title.setFont(f)
        lay.addWidget(title)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(
            ["Facility", "Suite", "Capacity", "Occupancy"]
        )
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        lay.addWidget(self._table, 1)
        self.setCentralWidget(root)

        if app.event_bus is not None:
            for topic in _TOPICS:
                app.event_bus.subscribe(topic, self._on_change, deliver=_qt_deliver)
        self._refresh()

    def _on_change(self, _payload: Any) -> None:
        self._refresh()

    def _refresh(self) -> None:
        self._table.setRowCount(0)
        if self.app.custody_svc is None:
            return
        for facility in self.app.custody_svc.all():
            for suite in facility.suites:
                row = self._table.rowCount()
                self._table.insertRow(row)
                self._table.setItem(row, 0, QTableWidgetItem(facility.name))
                self._table.setItem(
                    row,
                    1,
                    QTableWidgetItem(
                        suite.facility_type.value.replace("_", " ")
                    ),
                )
                cap = QTableWidgetItem(str(suite.capacity))
                cap.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self._table.setItem(row, 2, cap)
                occ = QTableWidgetItem(
                    f"{suite.occupancy} / {suite.capacity}"
                )
                occ.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self._table.setItem(row, 3, occ)
