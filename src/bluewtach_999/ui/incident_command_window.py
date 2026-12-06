"""Incident Command window (Phase 6).

Opens from Incident Detail's "Command" button. Shows the commander,
staging-area location, operational sectors as a tree, and a form to
request additional resources — which goes through
``DispatchService.request_additional_resources`` and lands on the ICS
resource-commitment ledger.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application
from ..app.logging_manager import get_logger
from ..core.events import (
    TOPIC_DISPATCH_ADDITIONAL_REQUESTED,
    TOPIC_INCIDENT_COMMAND_DECLARED,
    TOPIC_INCIDENT_COMMANDER_ASSIGNED,
    TOPIC_INCIDENT_UPDATED,
)

_log = get_logger(__name__)


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


class IncidentCommandWindow(QMainWindow):
    def __init__(self, app: Application, incident_id: str) -> None:
        super().__init__()
        self.app = app
        self.incident_id = incident_id
        self.setWindowTitle(f"Command — {incident_id}")
        self.resize(560, 580)

        root = QWidget(self)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(10)

        self._title = QLabel()
        title_font = QFont()
        title_font.setPointSize(15)
        title_font.setWeight(QFont.Weight.Bold)
        self._title.setFont(title_font)
        lay.addWidget(self._title)

        self._subtitle = QLabel()
        self._subtitle.setProperty("role", "section-header")
        lay.addWidget(self._subtitle)

        # Status block
        self._status = QLabel()
        self._status.setWordWrap(True)
        lay.addWidget(self._status)

        # Resource ledger
        ledger_hdr = QLabel("RESOURCE COMMITMENTS")
        ledger_hdr.setProperty("role", "section-header")
        lay.addWidget(ledger_hdr)
        self._ledger = QTreeWidget()
        self._ledger.setColumnCount(3)
        self._ledger.setHeaderLabels(["Time", "Resource", "Qty"])
        hdr = self._ledger.header()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        lay.addWidget(self._ledger, 1)

        # Request form
        form_hdr = QLabel("REQUEST ADDITIONAL RESOURCES")
        form_hdr.setProperty("role", "section-header")
        lay.addWidget(form_hdr)

        form_row = QHBoxLayout()
        form_row.setSpacing(6)
        self._resource_input = QLineEdit()
        self._resource_input.setPlaceholderText("resource type (e.g. heavy_fire_appliance)")
        self._qty_input = QSpinBox()
        self._qty_input.setRange(1, 20)
        self._qty_input.setValue(1)
        self._request_btn = QPushButton("Request")
        self._request_btn.clicked.connect(self._on_request)
        form_row.addWidget(self._resource_input, 1)
        form_row.addWidget(self._qty_input)
        form_row.addWidget(self._request_btn)
        lay.addLayout(form_row)

        self.setCentralWidget(root)

        bus = app.event_bus
        bus.subscribe(TOPIC_INCIDENT_COMMAND_DECLARED, self._on_change, deliver=_qt_deliver)
        bus.subscribe(TOPIC_INCIDENT_COMMANDER_ASSIGNED, self._on_change, deliver=_qt_deliver)
        bus.subscribe(TOPIC_DISPATCH_ADDITIONAL_REQUESTED, self._on_change, deliver=_qt_deliver)
        bus.subscribe(TOPIC_INCIDENT_UPDATED, self._on_change, deliver=_qt_deliver)

        self._refresh()

    # ------------------------------------------------------------------

    def _on_change(self, payload: Any) -> None:
        if getattr(payload, "incident_id", None) != self.incident_id:
            return
        self._refresh()

    def _refresh(self) -> None:
        if self.app.incidents is None or self.app.command is None:
            return
        try:
            incident = self.app.incidents.get(self.incident_id)
        except Exception:
            return
        self._title.setText(incident.title)
        self._subtitle.setText(
            f"{incident.incident_id} · {incident.service.value} · "
            f"{incident.priority} · {incident.status.value}"
        )

        command = self.app.command.for_incident(self.incident_id)
        if command is None:
            self._status.setText(
                "No incident command declared yet. Priority-1 incidents and "
                "major-incident grades spawn ICS automatically."
            )
            self._ledger.clear()
            return

        commander = command.commander_unit_id or "— pending on-scene unit —"
        staging = (
            f"{command.staging.location.lat:.5f}, {command.staging.location.lon:.5f}"
            if command.staging
            else "— not set —"
        )
        self._status.setText(
            f"<b>Command:</b> {command.command_id}<br>"
            f"<b>Commander:</b> {commander}<br>"
            f"<b>Staging:</b> {staging}<br>"
            f"<b>Declared:</b> {command.declared_at:%H:%M:%S}<br>"
            f"<b>Reason:</b> {command.notes}"
        )
        self._ledger.clear()
        for entry in command.commitments:
            item = QTreeWidgetItem(
                [
                    entry.at.strftime("%H:%M:%S"),
                    entry.resource_type + (f" — {entry.note}" if entry.note else ""),
                    str(entry.quantity),
                ]
            )
            item.setTextAlignment(2, Qt.AlignmentFlag.AlignRight)
            self._ledger.addTopLevelItem(item)

    def _on_request(self) -> None:
        resource = self._resource_input.text().strip()
        quantity = self._qty_input.value()
        if not resource:
            QMessageBox.warning(self, "Request", "Enter a resource type.")
            return
        if self.app.dispatch is None or self.app.command is None:
            QMessageBox.warning(self, "Request", "Dispatch service not available.")
            return
        try:
            self.app.dispatch.request_additional_resources(
                self.incident_id,
                resource,
                quantity,
                note=f"requested at {datetime.now():%H:%M:%S}",
            )
        except Exception as err:
            QMessageBox.warning(self, "Request failed", str(err))
            return
        self._resource_input.clear()
        self._qty_input.setValue(1)
