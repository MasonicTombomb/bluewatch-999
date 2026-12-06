"""Incident queue table — the heart of the dispatch console.

Each incident is one row. Columns:

    #    Priority  Time   Service   Status   Units   Title

Rows are colour-coded by priority down the left edge; the status column
follows the unit-status palette. The widget listens on the event bus and
patches cells in place, so the table is the single live view of every
incident currently in play.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QBrush, QColor
from PyQt6.QtWidgets import (
    QHeaderView,
    QLabel,
    QMenu,
    QTableWidget,
    QTableWidgetItem,
)

from ..app.application import Application
from ..core.enums import IncidentStatus, UnitStatus
from ..core.events import (
    TOPIC_DISPATCH_ASSIGNED,
    TOPIC_INCIDENT_CREATED,
    TOPIC_INCIDENT_UPDATED,
    DispatchAssigned,
    IncidentCreated,
    IncidentUpdated,
)
from . import theme


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


_COLUMNS = ["ID", "P", "Code", "Time", "Service", "Status", "Units", "Title"]


class IncidentQueue(QTableWidget):
    incidentActivated = pyqtSignal(str)  # incident_id

    def __init__(self, app: Application) -> None:
        super().__init__(0, len(_COLUMNS))
        self.app = app
        self.setHorizontalHeaderLabels(_COLUMNS)
        self.verticalHeader().setVisible(False)
        self.setSelectionBehavior(self.SelectionBehavior.SelectRows)
        self.setSelectionMode(self.SelectionMode.SingleSelection)
        self.setEditTriggers(self.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setSortingEnabled(False)

        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        for col, mode in [
            (0, QHeaderView.ResizeMode.ResizeToContents),  # ID
            (1, QHeaderView.ResizeMode.Fixed),             # P
            (2, QHeaderView.ResizeMode.ResizeToContents),  # Code
            (3, QHeaderView.ResizeMode.ResizeToContents),  # Time
            (4, QHeaderView.ResizeMode.ResizeToContents),  # Service
            (5, QHeaderView.ResizeMode.ResizeToContents),  # Status
            (6, QHeaderView.ResizeMode.ResizeToContents),  # Units
        ]:
            header.setSectionResizeMode(col, mode)
        self.setColumnWidth(1, 28)

        self._row_by_id: dict[str, int] = {}
        bus = app.event_bus
        bus.subscribe(TOPIC_INCIDENT_CREATED, self._on_created, deliver=_qt_deliver)
        bus.subscribe(TOPIC_INCIDENT_UPDATED, self._on_updated, deliver=_qt_deliver)
        bus.subscribe(TOPIC_DISPATCH_ASSIGNED, self._on_dispatch, deliver=_qt_deliver)

        self.itemActivated.connect(self._emit_activated)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._open_context_menu)

        # Empty state overlay — floats above the table when no rows.
        self._empty = QLabel(self.viewport())
        self._empty.setText(
            "No incidents yet.\n"
            "Take a call (Ctrl+N) or wait for the mission generator "
            "(Simulation → Mission generator)."
        )
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setStyleSheet(
            f"color: {theme.TEXT_MUTED};"
            " font-size: 13px; padding: 24px;"
        )
        self._empty.setWordWrap(True)
        self._empty.show()
        self._reposition_empty()

        # Periodic refresh keeps the Time column (open-duration) ticking.
        self._tick_timer = QTimer(self)
        self._tick_timer.timeout.connect(self._refresh_times)
        self._tick_timer.start(1000)

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _reposition_empty(self) -> None:
        if not hasattr(self, "_empty"):
            return
        vp = self.viewport().rect()
        self._empty.setGeometry(vp)
        self._empty.setVisible(self.rowCount() == 0)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._reposition_empty()

    def _on_created(self, payload: Any) -> None:
        if not isinstance(payload, IncidentCreated):
            return
        row = self.rowCount()
        self.insertRow(row)
        self._row_by_id[payload.incident_id] = row
        self._reposition_empty()

        id_item = QTableWidgetItem(payload.incident_id)
        id_item.setForeground(QBrush(QColor(theme.TEXT_PRIMARY)))
        id_item.setFont(_mono_font(id_item))
        self.setItem(row, 0, id_item)

        prio = QTableWidgetItem(payload.priority)
        prio.setBackground(QBrush(QColor(theme.priority_colour(payload.priority))))
        prio.setForeground(QBrush(QColor("#000")))
        prio.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setItem(row, 1, prio)

        self.setItem(row, 2, self._code_item(payload.incident_id))
        self.setItem(row, 3, _mono_item("0:00"))

        svc = QTableWidgetItem(payload.service.value.upper().replace("_", "/"))
        svc.setForeground(QBrush(QColor(theme.service_colour(payload.service))))
        self.setItem(row, 4, svc)

        status_item = QTableWidgetItem(IncidentStatus.OPEN.value)
        status_item.setForeground(QBrush(QColor(theme.STATUS_OK)))
        self.setItem(row, 5, status_item)

        self.setItem(row, 6, QTableWidgetItem("0"))
        self.setItem(row, 7, QTableWidgetItem(payload.title))

        self.scrollToItem(id_item)

    def _on_updated(self, payload: Any) -> None:
        if not isinstance(payload, IncidentUpdated):
            return
        row = self._row_by_id.get(payload.incident_id)
        if row is None:
            return
        colour = {
            IncidentStatus.OPEN: theme.STATUS_OK,
            IncidentStatus.RESOURCED: theme.STATUS_ACTIVE,
            IncidentStatus.ON_SCENE: theme.STATUS_SCENE,
            IncidentStatus.STAND_DOWN: theme.TEXT_MUTED,
            IncidentStatus.CLOSED: theme.TEXT_SUBTLE,
        }.get(payload.status, theme.TEXT_PRIMARY)
        status_item = self.item(row, 5)
        if status_item is not None:
            status_item.setText(payload.status.value)
            status_item.setForeground(QBrush(QColor(colour)))
        self._refresh_code(row, payload.incident_id)

    def _on_dispatch(self, payload: Any) -> None:
        if not isinstance(payload, DispatchAssigned):
            return
        row = self._row_by_id.get(payload.incident_id)
        if row is None or self.app.incidents is None:
            return
        try:
            incident = self.app.incidents.get(payload.incident_id)
        except Exception:
            return
        count_item = self.item(row, 6)
        if count_item is not None:
            count_item.setText(str(len(incident.assigned_units)))

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _refresh_times(self) -> None:
        now = datetime.now(UTC)
        if self.app.incidents is None:
            return
        for incident_id, row in list(self._row_by_id.items()):
            try:
                inc = self.app.incidents.get(incident_id)
            except Exception:
                continue
            delta = now - inc.created_at
            seconds = int(delta.total_seconds())
            m, s = divmod(seconds, 60)
            item = self.item(row, 3)
            if item is None:
                continue
            item.setText(f"{m:d}:{s:02d}")
            # Colour by priority-band target: green within target, orange
            # ≥80%, red once past target. Keeps the queue scannable at
            # a glance so a late P1 jumps out.
            target_s = self._priority_target_s(inc.priority)
            if target_s <= 0 or inc.status in {
                IncidentStatus.CLOSED,
                IncidentStatus.STAND_DOWN,
            }:
                item.setForeground(QBrush(QColor(theme.TEXT_PRIMARY)))
            elif seconds >= target_s:
                item.setForeground(QBrush(QColor(theme.STATUS_WARN)))
            elif seconds >= target_s * 0.8:
                item.setForeground(QBrush(QColor(theme.STATUS_ACTIVE)))
            else:
                item.setForeground(QBrush(QColor(theme.STATUS_OK)))

    def _priority_target_s(self, priority: Any) -> int:
        if self.app.dispatch is None:
            return 0
        try:
            cat = self.app.dispatch.priorities()
        except Exception:
            return 0
        if cat is None:
            return 0
        try:
            band = cat.band(priority)
        except Exception:
            return 0
        return int(band.target_response_seconds)

    def _code_item(self, incident_id: str) -> QTableWidgetItem:
        item = QTableWidgetItem("")
        self._apply_code_to_item(item, incident_id)
        return item

    def _refresh_code(self, row: int, incident_id: str) -> None:
        item = self.item(row, 2)
        if item is None:
            return
        self._apply_code_to_item(item, incident_id)

    def _apply_code_to_item(self, item: QTableWidgetItem, incident_id: str) -> None:
        if self.app.incidents is None:
            return
        try:
            inc = self.app.incidents.get(incident_id)
        except Exception:
            return
        code = inc.code or ""
        item.setText(code)
        if code:
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setToolTip(
                "Bluewatch classification — not a real UK dispatch code."
            )
            code_obj = None
            if self.app.dispatch is not None:
                code_obj = self.app.dispatch.get_code(code)
            if code_obj is not None:
                bg = _code_bg(code_obj.colour)
                item.setBackground(QBrush(QColor(bg)))
                fg = "#101316" if code_obj.colour in {"yellow", "green"} else "#ffffff"
                item.setForeground(QBrush(QColor(fg)))

    def _emit_activated(self, item: QTableWidgetItem) -> None:
        incident_id_item = self.item(item.row(), 0)
        if incident_id_item is not None:
            self.incidentActivated.emit(incident_id_item.text())

    def _open_context_menu(self, pos: Any) -> None:
        index = self.indexAt(pos)
        if not index.isValid():
            return
        row = index.row()
        id_item = self.item(row, 0)
        if id_item is None:
            return
        incident_id = id_item.text()
        try:
            incident = (
                self.app.incidents.get(incident_id)
                if self.app.incidents is not None
                else None
            )
        except Exception:
            incident = None
        menu = QMenu(self)

        open_act = QAction("Open incident…", self)
        open_act.triggered.connect(
            lambda _c=False, iid=incident_id: self.incidentActivated.emit(iid)
        )
        menu.addAction(open_act)

        pda_act = QAction("Apply PDA / review", self)
        pda_act.setEnabled(
            self.app.dispatch is not None
            and self.app.attendance is not None
            and incident is not None
            and not incident.attendance_card_id
            and incident.code is not None
        )
        pda_act.triggered.connect(
            lambda _c=False, iid=incident_id: self._open_pda(iid)
        )
        menu.addAction(pda_act)

        clear_act = QAction("Stand down units", self)
        clear_act.setEnabled(
            incident is not None and bool(incident.assigned_units)
        )
        clear_act.triggered.connect(
            lambda _c=False, iid=incident_id: self._stand_down_units(iid)
        )
        menu.addAction(clear_act)

        menu.addSeparator()

        close_act = QAction("Close incident", self)
        close_act.setEnabled(
            incident is not None
            and incident.status not in {IncidentStatus.CLOSED}
        )
        close_act.triggered.connect(
            lambda _c=False, iid=incident_id: self._close_incident(iid)
        )
        menu.addAction(close_act)

        menu.exec(self.viewport().mapToGlobal(pos))

    def _open_pda(self, incident_id: str) -> None:
        if (
            self.app.dispatch is None
            or self.app.attendance is None
            or self.app.incidents is None
        ):
            return
        try:
            incident = self.app.incidents.get(incident_id)
        except Exception:
            return
        if not incident.code:
            return
        card = self.app.attendance.for_code(
            incident.service, incident.code, incident.priority
        )
        if card is None:
            return
        from .attendance_dispatch_dialog import AttendanceDispatchDialog

        dialog = AttendanceDispatchDialog(
            self.app, incident_id=incident_id, card=card, parent=self
        )
        dialog.show()

    def _stand_down_units(self, incident_id: str) -> None:
        if self.app.incidents is None or self.app.units is None:
            return
        try:
            incident = self.app.incidents.get(incident_id)
        except Exception:
            return
        for uid in list(incident.assigned_units):
            try:
                self.app.units.set_status(uid, UnitStatus.RETURNING)
            except Exception:
                continue

    def _close_incident(self, incident_id: str) -> None:
        if self.app.incidents is None:
            return
        try:
            self.app.incidents.set_status(incident_id, IncidentStatus.CLOSED)
        except Exception:
            return


def _code_bg(colour: str) -> str:
    return {
        "red": "#e65050",
        "orange": "#f08a3e",
        "yellow": "#e5c82c",
        "green": "#4EA12F",
        "purple": "#9b59d4",
        "blue": "#3bb4ff",
    }.get(colour, "#3b3f4a")


def _mono_item(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFont(_mono_font(item))
    return item


def _mono_font(item: QTableWidgetItem) -> Any:
    f = item.font()
    f.setFamily("SF Mono")
    return f
