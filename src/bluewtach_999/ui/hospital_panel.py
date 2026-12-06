"""Hospital capacity panel (Phase 12 UI deferral).

Read-only observability window: one table per hospital, rows per
facility type, columns for occupancy/capacity, utilisation and divert
flag. Refreshes on ``hospital.admitted``, ``hospital.discharged`` and
``hospital.divert`` events.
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
from . import theme


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


_TOPICS = (
    "hospital.admitted",
    "hospital.discharged",
    "hospital.divert",
)


class HospitalPanel(QMainWindow):
    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self.setWindowTitle("Hospitals")
        self.resize(640, 480)

        root = QWidget(self)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        title = QLabel("Hospital capacity")
        f = QFont()
        f.setPointSize(14)
        f.setWeight(QFont.Weight.Bold)
        title.setFont(f)
        lay.addWidget(title)

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(
            ["Hospital", "Facility", "Capacity", "Occupancy", "Status"]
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

    # ------------------------------------------------------------------

    def _on_change(self, _payload: Any) -> None:
        self._refresh()

    def _refresh(self) -> None:
        self._table.setRowCount(0)
        if self.app.hospitals is None:
            return
        for hospital in self.app.hospitals.all():
            for fac in hospital.facilities:
                row = self._table.rowCount()
                self._table.insertRow(row)
                self._table.setItem(row, 0, QTableWidgetItem(hospital.name))
                self._table.setItem(
                    row,
                    1,
                    QTableWidgetItem(fac.facility_type.value.replace("_", " ")),
                )
                cap_item = QTableWidgetItem(str(fac.capacity))
                cap_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self._table.setItem(row, 2, cap_item)
                occ_item = QTableWidgetItem(
                    f"{fac.occupancy} ({int(fac.utilisation * 100)}%)"
                )
                occ_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self._table.setItem(row, 3, occ_item)
                status_text = "DIVERT" if fac.divert else "accepting"
                status_item = QTableWidgetItem(status_text)
                if fac.divert:
                    status_item.setForeground(_qcolor(theme.STATUS_WARN))
                else:
                    status_item.setForeground(_qcolor(theme.STATUS_OK))
                self._table.setItem(row, 4, status_item)


def _qcolor(hex_str: str) -> Any:
    from PyQt6.QtGui import QColor

    return QColor(hex_str)
