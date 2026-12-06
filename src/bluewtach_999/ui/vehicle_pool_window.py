"""Vehicle pool — flat grid of every unit with batch-dispatch (Phase 17).

Sim-dispatch-style borrow, not a copy: the operator sees every vehicle
in one scroll, filters by service / status / station, multi-selects
rows, picks a target incident from the combo at the top and hits
"Dispatch selection". A context menu on any row offers quick status
changes (available / returning / out of service / refuelling) without
having to drill into the unit detail pane.

Kept read/write light:

- Reads straight from :class:`UnitService` and :class:`IncidentService`.
- Writes go through :meth:`DispatchService.assign_units` (batch) and
  :meth:`UnitService.set_status` (direct transitions).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QBrush, QColor, QFont
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application
from ..app.logging_manager import get_logger
from ..core.enums import IncidentStatus, UnitStatus
from ..core.events import (
    TOPIC_DISPATCH_ASSIGNED,
    TOPIC_INCIDENT_CREATED,
    TOPIC_INCIDENT_UPDATED,
    TOPIC_UNIT_POSITION,
    TOPIC_UNIT_STATUS_CHANGED,
)
from ..core.models import LatLon
from . import theme

_log = get_logger(__name__)
_EARTH_RADIUS_M = 6_371_000.0


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


def _great_circle_m(a: LatLon, b: LatLon) -> float:
    phi1 = math.radians(a.lat)
    phi2 = math.radians(b.lat)
    dphi = math.radians(b.lat - a.lat)
    dlam = math.radians(b.lon - a.lon)
    h = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    )
    return 2 * _EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


_STATUS_COLOUR: dict[UnitStatus, str] = {
    UnitStatus.AVAILABLE: theme.STATUS_OK,
    UnitStatus.ASSIGNED: theme.STATUS_ACTIVE,
    UnitStatus.MOBILISING: theme.STATUS_ACTIVE,
    UnitStatus.EN_ROUTE: theme.STATUS_ACTIVE,
    UnitStatus.ON_SCENE: theme.STATUS_SCENE,
    UnitStatus.TREATING: theme.STATUS_SCENE,
    UnitStatus.PACKAGED: theme.STATUS_SCENE,
    UnitStatus.EN_ROUTE_HOSPITAL: theme.STATUS_ACTIVE,
    UnitStatus.AT_HOSPITAL: theme.STATUS_SCENE,
    UnitStatus.HANDOVER: theme.STATUS_SCENE,
    UnitStatus.RETURNING: theme.TEXT_SUBTLE,
    UnitStatus.UNAVAILABLE: theme.STATUS_WARN,
    UnitStatus.OUT_OF_SERVICE: theme.STATUS_WARN,
}

_COLUMNS = [
    "Unit",
    "Service",
    "Category",
    "Status",
    "Station",
    "On incident",
    "Dist →",
]


class VehiclePoolWindow(QMainWindow):
    """Flat multi-select pool of every unit in the sim."""

    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self.setWindowTitle("Bluewatch: 999 — Vehicle pool")
        self.resize(900, 620)

        root = QWidget()
        root_lay = QVBoxLayout(root)
        root_lay.setContentsMargins(10, 10, 10, 10)
        root_lay.setSpacing(6)

        # --- top strip: filters + target incident + batch dispatch -----
        top = QHBoxLayout()
        top.setSpacing(6)

        self._service_filter = QComboBox()
        self._service_filter.addItem("All services", userData=None)
        for svc in ("ambulance", "fire_rescue", "police"):
            self._service_filter.addItem(
                svc.replace("_", "/").upper(), userData=svc
            )
        self._service_filter.currentIndexChanged.connect(self._refresh)
        top.addWidget(QLabel("Service"))
        top.addWidget(self._service_filter)

        self._status_filter = QComboBox()
        self._status_filter.addItem("Any status", userData=None)
        self._status_filter.addItem("Available only", userData="available")
        self._status_filter.addItem("Busy only", userData="busy")
        self._status_filter.currentIndexChanged.connect(self._refresh)
        top.addWidget(self._status_filter)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Filter by unit id / category / station")
        self._search.textChanged.connect(self._refresh)
        top.addWidget(self._search, 1)

        top.addSpacing(16)
        top.addWidget(QLabel("Target"))
        self._incident_combo = QComboBox()
        self._incident_combo.setMinimumWidth(240)
        top.addWidget(self._incident_combo, 1)
        self._incident_combo.currentIndexChanged.connect(self._refresh_dist_only)

        self._dispatch_btn = QPushButton("Dispatch selection →")
        self._dispatch_btn.setToolTip(
            "Assign every ticked unit to the target incident in one go."
        )
        self._dispatch_btn.clicked.connect(self._dispatch_selection)
        top.addWidget(self._dispatch_btn)

        root_lay.addLayout(top)

        # --- table ------------------------------------------------------
        self._table = QTableWidget(0, len(_COLUMNS))
        self._table.setHorizontalHeaderLabels(_COLUMNS)
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(
            self._table.SelectionBehavior.SelectRows
        )
        self._table.setSelectionMode(
            self._table.SelectionMode.ExtendedSelection
        )
        self._table.setEditTriggers(self._table.EditTrigger.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.setShowGrid(False)
        self._table.setSortingEnabled(True)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._open_context_menu)
        root_lay.addWidget(self._table, 1)

        self._summary = QLabel("")
        self._summary.setStyleSheet(f"color: {theme.TEXT_SUBTLE};")
        root_lay.addWidget(self._summary)

        self.setCentralWidget(root)

        bus = app.event_bus
        bus.subscribe(
            TOPIC_UNIT_STATUS_CHANGED, self._on_change, deliver=_qt_deliver
        )
        bus.subscribe(TOPIC_UNIT_POSITION, self._on_pos, deliver=_qt_deliver)
        bus.subscribe(
            TOPIC_INCIDENT_CREATED, self._on_change, deliver=_qt_deliver
        )
        bus.subscribe(
            TOPIC_INCIDENT_UPDATED, self._on_change, deliver=_qt_deliver
        )
        bus.subscribe(
            TOPIC_DISPATCH_ASSIGNED, self._on_change, deliver=_qt_deliver
        )

        # Debounce position updates — otherwise a fleet in motion would
        # redraw the whole grid on every tick.
        self._pos_timer = QTimer(self)
        self._pos_timer.setSingleShot(True)
        self._pos_timer.setInterval(500)
        self._pos_timer.timeout.connect(self._refresh_dist_only)

        self._refresh_incident_combo()
        self._refresh()

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _on_change(self, _payload: Any) -> None:
        self._refresh_incident_combo()
        self._refresh()

    def _on_pos(self, _payload: Any) -> None:
        self._pos_timer.start()

    # ------------------------------------------------------------------
    # Redraw
    # ------------------------------------------------------------------

    def _refresh_incident_combo(self) -> None:
        if self.app.incidents is None:
            return
        current = self._incident_combo.currentData()
        self._incident_combo.blockSignals(True)
        self._incident_combo.clear()
        self._incident_combo.addItem("— no target —", userData=None)
        open_states = {IncidentStatus.OPEN, IncidentStatus.RESOURCED,
                       IncidentStatus.ON_SCENE}
        for inc in self.app.incidents.all():
            if inc.status not in open_states:
                continue
            self._incident_combo.addItem(
                f"{inc.incident_id}  ·  P{inc.priority}  ·  {inc.title}",
                userData=inc.incident_id,
            )
        if current is not None:
            idx = self._incident_combo.findData(current)
            if idx >= 0:
                self._incident_combo.setCurrentIndex(idx)
        self._incident_combo.blockSignals(False)

    def _refresh(self) -> None:
        if self.app.units is None:
            return
        svc_filter = self._service_filter.currentData()
        status_filter = self._status_filter.currentData()
        needle = self._search.text().strip().lower()

        self._table.setSortingEnabled(False)
        self._table.setRowCount(0)

        target_inc = None
        target_id = self._incident_combo.currentData()
        if target_id and self.app.incidents is not None:
            try:
                target_inc = self.app.incidents.get(target_id)
            except Exception:
                target_inc = None

        for unit in self.app.units.all():
            if svc_filter and unit.service.value != svc_filter:
                continue
            avail = unit.effective_status == UnitStatus.AVAILABLE
            if status_filter == "available" and not avail:
                continue
            if status_filter == "busy" and avail:
                continue
            if needle:
                blob = " ".join(
                    (
                        unit.unit_id,
                        unit.vehicle_profile.category,
                        unit.home_station,
                        unit.status.value,
                    )
                ).lower()
                if needle not in blob:
                    continue
            self._append_row(unit, target_inc)

        self._table.setSortingEnabled(True)
        total = self._table.rowCount()
        self._summary.setText(
            f"{total} unit(s) shown · "
            f"{len(self._selected_unit_ids())} selected"
        )
        self._table.itemSelectionChanged.connect(self._refresh_summary)

    def _refresh_dist_only(self) -> None:
        # Fast path — update just the distance column when positions
        # change or the target changes.
        target_inc = None
        target_id = self._incident_combo.currentData()
        if target_id and self.app.incidents is not None:
            try:
                target_inc = self.app.incidents.get(target_id)
            except Exception:
                target_inc = None
        if self.app.units is None:
            return
        for row in range(self._table.rowCount()):
            id_item = self._table.item(row, 0)
            if id_item is None:
                continue
            uid = id_item.text()
            try:
                unit = self.app.units.get(uid)
            except Exception:
                continue
            dist_item = self._table.item(row, 6)
            if dist_item is None:
                continue
            if target_inc is None:
                dist_item.setText("—")
            else:
                dist_m = _great_circle_m(unit.location, target_inc.location)
                dist_item.setText(f"{dist_m / 1000:.1f} km")

    def _refresh_summary(self) -> None:
        total = self._table.rowCount()
        self._summary.setText(
            f"{total} unit(s) shown · "
            f"{len(self._selected_unit_ids())} selected"
        )

    def _append_row(self, unit: Any, target_inc: Any) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)

        unit_item = QTableWidgetItem(unit.unit_id)
        mono = QFont("SF Mono")
        unit_item.setFont(mono)
        self._table.setItem(row, 0, unit_item)

        svc_item = QTableWidgetItem(unit.service.value.upper().replace("_", "/"))
        svc_item.setForeground(
            QBrush(QColor(theme.service_colour(unit.service)))
        )
        self._table.setItem(row, 1, svc_item)

        self._table.setItem(
            row,
            2,
            QTableWidgetItem(unit.vehicle_profile.category.replace("_", " ")),
        )

        status_item = QTableWidgetItem(unit.status.value)
        status_item.setForeground(
            QBrush(QColor(_STATUS_COLOUR.get(unit.status, theme.TEXT_PRIMARY)))
        )
        self._table.setItem(row, 3, status_item)

        self._table.setItem(row, 4, QTableWidgetItem(unit.home_station))

        inc_id = ""
        if self.app.incidents is not None:
            for incident in self.app.incidents.all():
                if unit.unit_id in incident.assigned_units:
                    inc_id = incident.incident_id
                    break
        self._table.setItem(row, 5, QTableWidgetItem(inc_id or "—"))

        if target_inc is not None:
            dist_m = _great_circle_m(unit.location, target_inc.location)
            dist_text = f"{dist_m / 1000:.1f} km"
        else:
            dist_text = "—"
        self._table.setItem(row, 6, QTableWidgetItem(dist_text))

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _selected_unit_ids(self) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for item in self._table.selectedItems():
            if item.column() != 0:
                continue
            uid = item.text()
            if uid in seen:
                continue
            seen.add(uid)
            out.append(uid)
        return out

    def _dispatch_selection(self) -> None:
        target_id = self._incident_combo.currentData()
        if not target_id:
            QMessageBox.information(
                self,
                "No target incident",
                "Pick a target incident from the dropdown first.",
            )
            return
        ids = self._selected_unit_ids()
        if not ids:
            QMessageBox.information(
                self,
                "No selection",
                "Tick one or more units in the list first.",
            )
            return
        if self.app.dispatch is None:
            return
        try:
            assigned = self.app.dispatch.assign_units(target_id, ids)
        except Exception as err:
            _log.warning(
                "pool_dispatch_failed",
                incident_id=target_id,
                error=str(err),
            )
            return
        _log.info(
            "pool_dispatch",
            incident_id=target_id,
            assigned=[u.unit_id for u in assigned],
        )
        self._refresh()

    def _open_context_menu(self, pos: Any) -> None:
        if self.app.units is None:
            return
        ids = self._selected_unit_ids()
        if not ids:
            return
        menu = QMenu(self)
        transitions = (
            ("Set available", UnitStatus.AVAILABLE),
            ("Send returning", UnitStatus.RETURNING),
            ("Out of service", UnitStatus.OUT_OF_SERVICE),
            ("Unavailable", UnitStatus.UNAVAILABLE),
        )
        for label, target in transitions:
            act = QAction(label, self)
            act.triggered.connect(
                lambda _checked=False, t=target: self._apply_status(ids, t)
            )
            menu.addAction(act)
        menu.exec(self._table.viewport().mapToGlobal(pos))

    def _apply_status(self, unit_ids: list[str], target: UnitStatus) -> None:
        if self.app.units is None:
            return
        for uid in unit_ids:
            try:
                self.app.units.set_status(uid, target)
            except Exception as err:
                _log.info(
                    "pool_status_skip",
                    unit_id=uid,
                    target=target.value,
                    error=str(err),
                )
        self._refresh()
