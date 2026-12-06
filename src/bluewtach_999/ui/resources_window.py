"""Resources window — stations tree + per-unit detail pane."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application
from ..core.events import (
    TOPIC_UNIT_POSITION,
    TOPIC_UNIT_STATUS_CHANGED,
)
from . import theme
from .station_panel import StationPanel


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


class ResourcesWindow(QMainWindow):
    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self.setWindowTitle("Bluewatch: 999 — Resources")
        self.resize(820, 620)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.station_panel = StationPanel(app=app)
        self.station_panel.itemSelectionChanged.connect(self._on_tree_selection)
        splitter.addWidget(self.station_panel)

        self.detail_pane = _UnitDetailPane(app)
        splitter.addWidget(self.detail_pane)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        self.setCentralWidget(splitter)

        app.event_bus.subscribe(
            TOPIC_UNIT_STATUS_CHANGED, self._on_unit_event, deliver=_qt_deliver
        )
        app.event_bus.subscribe(
            TOPIC_UNIT_POSITION, self._on_unit_event, deliver=_qt_deliver
        )

    # ------------------------------------------------------------------
    # Interaction
    # ------------------------------------------------------------------

    def _on_tree_selection(self) -> None:
        items = self.station_panel.selectedItems()
        if not items:
            return
        item = items[0]
        # Only children carry unit ids; station rows have their name in col 0.
        if item.parent() is None:
            self.detail_pane.show_station(item.text(0))
            return
        unit_id = item.text(0)
        self.detail_pane.show_unit(unit_id)

    def _on_unit_event(self, _payload: Any) -> None:
        self.detail_pane.refresh()


class _UnitDetailPane(QWidget):
    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self._current_unit_id: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        self._title = QLabel("Select a unit")
        f = QFont()
        f.setPointSize(16)
        f.setWeight(QFont.Weight.Bold)
        self._title.setFont(f)
        root.addWidget(self._title)

        self._subtitle = QLabel("")
        self._subtitle.setProperty("role", "section-header")
        root.addWidget(self._subtitle)

        form_container = QWidget()
        self._form = QFormLayout(form_container)
        self._form.setHorizontalSpacing(24)
        self._service = QLabel()
        self._status = QLabel()
        self._station = QLabel()
        self._vehicle = QLabel()
        self._crew = QLabel()
        self._location = QLabel()
        self._incident = QLabel()
        self._eta = QLabel()
        for label, widget in [
            ("Service", self._service),
            ("Status", self._status),
            ("Home station", self._station),
            ("Vehicle", self._vehicle),
            ("Crew", self._crew),
            ("Location", self._location),
            ("Assigned incident", self._incident),
            ("ETA", self._eta),
        ]:
            hdr = QLabel(label)
            hdr.setProperty("role", "section-header")
            self._form.addRow(hdr, widget)
        root.addWidget(form_container)

        # Vehicle performance mini-block
        perf_header = QLabel("VEHICLE PERFORMANCE")
        perf_header.setProperty("role", "section-header")
        root.addWidget(perf_header)
        self._perf_lines = QLabel()
        self._perf_lines.setFont(_mono())
        self._perf_lines.setStyleSheet(f"color: {theme.TEXT_MUTED}")
        root.addWidget(self._perf_lines)

        root.addStretch(1)

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def show_unit(self, unit_id: str) -> None:
        self._current_unit_id = unit_id
        self.refresh()

    def show_station(self, name: str) -> None:
        self._current_unit_id = None
        self._title.setText(name)
        self._subtitle.setText("STATION")
        for widget in (
            self._service, self._status, self._station, self._vehicle,
            self._crew, self._location, self._incident, self._eta, self._perf_lines,
        ):
            widget.setText("")

    def refresh(self) -> None:
        if self._current_unit_id is None:
            return
        if self.app.units is None:
            return
        try:
            unit = self.app.units.get(self._current_unit_id)
        except Exception:
            return
        profile = unit.vehicle_profile
        self._title.setText(profile.display_name or unit.unit_id)
        self._subtitle.setText(f"{unit.unit_id} · {profile.category}")
        self._service.setText(unit.service.value)
        self._service.setStyleSheet(f"color: {theme.service_colour(unit.service)}")
        self._status.setText(unit.status.value)
        self._status.setStyleSheet(f"color: {theme.status_colour(unit.status)}")
        self._station.setText(unit.home_station)
        self._vehicle.setText(
            f"{profile.vehicle.manufacturer or ''} {profile.vehicle.model or profile.vehicle_profile}".strip()
        )
        people_line = ""
        if self.app.personnel is not None:
            people = self.app.personnel.for_unit(unit.unit_id)
            if people:
                people_line = "; ".join(
                    f"{p.rank} {p.display_name}" for p in people
                )
        counts = (
            ", ".join(f"{k}: {v}" for k, v in unit.crew.items()) if unit.crew else "—"
        )
        reason = unit.unavailability_reason
        parts = [counts]
        if people_line:
            parts.append(people_line)
        if reason:
            parts.append(f"<span style='color:{theme.PRIORITY_P1}'>({reason})</span>")
        self._crew.setText(" · ".join(parts))
        self._crew.setTextFormat(Qt.TextFormat.RichText)
        self._location.setText(
            f"{unit.location.lat:.5f}, {unit.location.lon:.5f}"
        )
        self._incident.setText(unit.current_incident or "—")
        eta = unit.remaining_eta.total_seconds()
        self._eta.setText(f"{int(eta // 60)}m {int(eta % 60):02d}s" if eta > 0 else "—")

        perf = profile.performance
        self._perf_lines.setText(
            f"max       {perf.maximum_speed_kmh:.0f} km/h\n"
            f"cruise    {perf.cruise_speed_kmh or 0:.0f} km/h\n"
            f"0-100     {perf.acceleration_0_100_kmh_s or 0:.1f} s\n"
            f"braking   {perf.braking_100_0_m or 0:.0f} m (100-0)\n"
            f"turning   {perf.turning_factor:.2f}\n"
            f"mass      {profile.mass.tonnes:.2f} t\n"
            f"LxWxH     {profile.dimensions.length_m:.2f} x {profile.dimensions.width_m:.2f} x {profile.dimensions.height_m:.2f} m"
        )


def _mono() -> QFont:
    f = QFont("SF Mono")
    f.setStyleHint(QFont.StyleHint.Monospace)
    return f


# Silence lint for unused layout import
_ = QHBoxLayout
