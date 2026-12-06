"""Personnel roster window (Phase 7).

A filterable table of every person in the simulation. Filter by
service, home station, duty status and crew role. Double-clicking
a row toggles their on-duty flag, which goes through
``PersonnelService.set_on_duty`` and re-crews any unit they were on.
"""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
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

_COLUMNS = ("ID", "Name", "Service", "Rank", "Role", "Station", "On duty", "Unit")


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


class PersonnelWindow(QMainWindow):
    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self.setWindowTitle("Personnel roster")
        self.resize(820, 520)

        root = QWidget(self)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        filter_row.addWidget(QLabel("Service"))
        self._service_filter = QComboBox()
        self._service_filter.addItems(["(all)", "police", "fire_rescue", "ambulance"])
        self._service_filter.currentIndexChanged.connect(self._refresh)
        filter_row.addWidget(self._service_filter)

        filter_row.addWidget(QLabel("Station"))
        self._station_filter = QComboBox()
        self._station_filter.addItem("(all)")
        self._station_filter.currentIndexChanged.connect(self._refresh)
        filter_row.addWidget(self._station_filter, 1)

        filter_row.addWidget(QLabel("Duty"))
        self._duty_filter = QComboBox()
        self._duty_filter.addItems(["(all)", "on duty", "off duty"])
        self._duty_filter.currentIndexChanged.connect(self._refresh)
        filter_row.addWidget(self._duty_filter)
        lay.addLayout(filter_row)

        self._table = QTableWidget()
        self._table.setColumnCount(len(_COLUMNS))
        self._table.setHorizontalHeaderLabels(list(_COLUMNS))
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hdr.setStretchLastSection(True)
        self._table.cellDoubleClicked.connect(self._toggle_duty)
        lay.addWidget(self._table, 1)

        self.setCentralWidget(root)

        self._populate_station_options()
        self._refresh()

        # Rebuild on roster changes (tests rarely need this, UI yes).
        app.event_bus.subscribe("unit.status_changed", lambda _p: self._refresh(), deliver=_qt_deliver)

    # ------------------------------------------------------------------

    def _populate_station_options(self) -> None:
        if self.app.stations is None:
            return
        for s in self.app.stations.all():
            self._station_filter.addItem(s.station_id)

    def _refresh(self) -> None:
        if self.app.personnel is None:
            return
        service = self._service_filter.currentText()
        station = self._station_filter.currentText()
        duty = self._duty_filter.currentText()

        people = self.app.personnel.all()
        if service != "(all)":
            people = [p for p in people if p.service.value == service]
        if station != "(all)":
            people = [p for p in people if p.home_station == station]
        if duty == "on duty":
            people = [p for p in people if p.on_duty]
        elif duty == "off duty":
            people = [p for p in people if not p.on_duty]

        self._table.setRowCount(len(people))
        for row, p in enumerate(people):
            values = (
                p.person_id,
                p.display_name,
                p.service.value,
                p.rank,
                p.crew_role,
                p.home_station,
                "yes" if p.on_duty else "no",
                p.assigned_unit_id or "—",
            )
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                if col == 2:
                    item.setForeground(QColor(theme.service_colour(p.service)))
                if col == 6 and not p.on_duty:
                    item.setForeground(QColor(theme.TEXT_SUBTLE))
                item.setData(Qt.ItemDataRole.UserRole, p.person_id)
                self._table.setItem(row, col, item)

    def _toggle_duty(self, row: int, _col: int) -> None:
        if self.app.personnel is None:
            return
        item = self._table.item(row, 0)
        if item is None:
            return
        person_id = item.text()
        try:
            person = self.app.personnel.get(person_id)
        except Exception:
            return
        self.app.personnel.set_on_duty(person_id, not person.on_duty)
        self._refresh()
