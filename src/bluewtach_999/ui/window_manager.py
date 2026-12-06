"""Tracks and shows the set of top-level Bluewatch windows.

Keeping a central registry means (a) each QMainWindow instance stays alive
as long as the WindowManager does (Qt garbage-collects orphaned widgets),
and (b) toggle actions on the Dispatch Console can raise/lower any sibling
window without wiring N:1 signals by hand.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from PyQt6.QtWidgets import QMainWindow

from ..app.application import Application
from .call_window import CallWindow
from .custody_panel import CustodyPanel
from .hospital_panel import HospitalPanel
from .log_window import LogWindow
from .map_window import MapWindow
from .mission_queue import MissionQueueWindow
from .resources_window import ResourcesWindow
from .vehicle_pool_window import VehiclePoolWindow
from .welcome_window import WelcomeWindow


@dataclass
class WindowManager:
    app: Application
    map: MapWindow | None = None
    resources: ResourcesWindow | None = None
    log: LogWindow | None = None
    call: CallWindow | None = None
    hospitals_window: HospitalPanel | None = None
    custody_window: CustodyPanel | None = None
    mission_queue_window: MissionQueueWindow | None = None
    vehicle_pool_window: VehiclePoolWindow | None = None
    welcome: WelcomeWindow | None = None
    _incident_detail: dict[str, Any] = field(default_factory=dict)

    def ensure_map(self) -> MapWindow:
        if self.map is None:
            self.map = MapWindow(app=self.app)
        return self.map

    def ensure_resources(self) -> ResourcesWindow:
        if self.resources is None:
            self.resources = ResourcesWindow(app=self.app)
        return self.resources

    def ensure_log(self) -> LogWindow:
        if self.log is None:
            self.log = LogWindow(app=self.app)
        return self.log

    def ensure_call(self) -> CallWindow:
        if self.call is None:
            self.call = CallWindow(app=self.app)
        return self.call

    def ensure_hospitals(self) -> HospitalPanel:
        if self.hospitals_window is None:
            self.hospitals_window = HospitalPanel(app=self.app)
        return self.hospitals_window

    def ensure_custody(self) -> CustodyPanel:
        if self.custody_window is None:
            self.custody_window = CustodyPanel(app=self.app)
        return self.custody_window

    def ensure_mission_queue(self) -> MissionQueueWindow:
        if self.mission_queue_window is None:
            self.mission_queue_window = MissionQueueWindow(app=self.app)
        return self.mission_queue_window

    def ensure_vehicle_pool(self) -> VehiclePoolWindow:
        if self.vehicle_pool_window is None:
            self.vehicle_pool_window = VehiclePoolWindow(app=self.app)
        return self.vehicle_pool_window

    def ensure_welcome(self) -> WelcomeWindow:
        if self.welcome is None:
            self.welcome = WelcomeWindow(app=self.app)
        return self.welcome

    def show_all(self) -> None:
        for w in (
            self.ensure_map(),
            self.ensure_resources(),
            self.ensure_log(),
            self.ensure_call(),
        ):
            w.show()
            w.raise_()

    def toggle(self, window: QMainWindow) -> None:
        if window.isVisible():
            window.hide()
        else:
            window.show()
            window.raise_()
            window.activateWindow()

    def open_incident_detail(self, incident_id: str) -> QMainWindow:
        from .incident_detail import IncidentDetailWindow

        win = self._incident_detail.get(incident_id)
        if win is None:
            win = IncidentDetailWindow(app=self.app, incident_id=incident_id)
            self._incident_detail[incident_id] = win
        win.show()
        win.raise_()
        win.activateWindow()
        return win
