"""Left-hand station tree: Stations → Units with live status.

Each station is a top-level item with its service as its colour accent.
Each child item is a unit; the status column updates live from the
``unit.status_changed`` event stream.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem

from ..app.application import Application
from ..core.enums import Service, UnitStatus
from ..core.events import TOPIC_UNIT_STATUS_CHANGED, UnitStatusChanged


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


_SERVICE_COLOUR = {
    Service.POLICE: QColor("#2c6ef2"),
    Service.FIRE_RESCUE: QColor("#d9534f"),
    Service.AMBULANCE: QColor("#4EA12F"),
}

_STATUS_COLOUR = {
    UnitStatus.AVAILABLE: QColor("#4caf50"),
    UnitStatus.ASSIGNED: QColor("#f39c12"),
    UnitStatus.MOBILISING: QColor("#f39c12"),
    UnitStatus.EN_ROUTE: QColor("#3bb4ff"),
    UnitStatus.ON_SCENE: QColor("#e66"),
    UnitStatus.RETURNING: QColor("#777"),
    UnitStatus.UNAVAILABLE: QColor("#444"),
    UnitStatus.OUT_OF_SERVICE: QColor("#444"),
}


class StationPanel(QTreeWidget):
    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self.setHeaderLabels(["Call sign / Unit", "Status", "Vehicle"])
        self.setColumnWidth(0, 180)
        self.setColumnWidth(1, 95)
        self.setRootIsDecorated(True)
        self.setAlternatingRowColors(True)

        self._unit_items: dict[str, QTreeWidgetItem] = {}

        if app.stations is not None:
            self._populate()

        app.event_bus.subscribe(
            TOPIC_UNIT_STATUS_CHANGED, self._on_status, deliver=_qt_deliver
        )

    def _populate(self) -> None:
        stations = self.app.stations
        assert stations is not None
        for station in stations.all():
            parent = QTreeWidgetItem(self, [station.name, "", station.service.value])
            parent.setForeground(0, QBrush(_SERVICE_COLOUR.get(station.service, QColor("white"))))
            for unit in stations.get_station_units(station.station_id):
                label = f"{unit.unit_id}"
                child = QTreeWidgetItem(parent, [label, unit.status.value, unit.vehicle_profile.category])
                child.setForeground(1, QBrush(_STATUS_COLOUR.get(unit.status, QColor("white"))))
                self._unit_items[unit.unit_id] = child
            parent.setExpanded(True)

    def _on_status(self, payload: Any) -> None:
        if not isinstance(payload, UnitStatusChanged):
            return
        item = self._unit_items.get(payload.unit_id)
        if item is None:
            return
        item.setText(1, payload.current.value)
        item.setForeground(
            1, QBrush(_STATUS_COLOUR.get(payload.current, QColor("white")))
        )
