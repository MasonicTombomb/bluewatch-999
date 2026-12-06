"""Phase 17 — Attendance panel smoke test.

Instantiates the panel against a hand-wired stack (fake GIS) and
confirms that the Apply-PDA button toggles enable state in step with
the incident's attendance-card lifecycle.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

try:
    from PyQt6.QtWidgets import QApplication
except ModuleNotFoundError:  # pragma: no cover
    pytest.skip("PyQt6 unavailable", allow_module_level=True)

from bluewtach_999.app.application import Application
from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import Priority, Service, UnitStatus
from bluewtach_999.core.models import LatLon, Route, RouteSegment, Unit
from bluewtach_999.core.models.vehicle import (
    CrewRequirement,
    VehicleDimensions,
    VehicleMass,
    VehiclePerformance,
    VehicleProfile,
)
from bluewtach_999.core.models.vehicle import EquipmentItem as VehicleEquipment
from bluewtach_999.modules.dispatch.attendance import AttendanceService
from bluewtach_999.modules.dispatch.service import DispatchService
from bluewtach_999.modules.incidents.service import IncidentService
from bluewtach_999.modules.stations.service import StationService
from bluewtach_999.modules.vehicles.units import UnitService


@pytest.fixture
def qt_app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _data_root() -> Path:
    return Path(__file__).resolve().parents[1] / "data"


@dataclass
class _FakeGIS:
    def calculate_route(self, **kw: object) -> Route:
        origin = kw["origin"]  # type: ignore[index]
        dest = kw["destination"]  # type: ignore[index]
        assert isinstance(origin, LatLon) and isinstance(dest, LatLon)
        return Route(
            segments=[
                RouteSegment(
                    edge_key=(0, 1, 0),
                    geometry=[origin, dest],
                    distance_m=100.0,
                    estimated_speed_mps=10.0,
                    highway="service",
                )
            ]
        )


def _wrl(unit_id: str) -> Unit:
    return Unit(
        unit_id=unit_id,
        service=Service.FIRE_RESCUE,
        vehicle_profile=VehicleProfile(
            vehicle_profile=unit_id,
            service=Service.FIRE_RESCUE,
            category="heavy_fire_appliance",
            performance=VehiclePerformance(
                maximum_speed_kmh=120.0,
                acceleration_mps2=3.0,
                deceleration_mps2=5.0,
                turning_factor=0.7,
            ),
            dimensions=VehicleDimensions(length_m=7.5, width_m=2.4, height_m=3.3),
            mass=VehicleMass(tonnes=12.0),
            crew_requirements=CrewRequirement(),
            equipment=[VehicleEquipment(item="breathing_apparatus_scott")],
        ),
        home_station=f"station-{unit_id}",
        location=LatLon(lat=53.96, lon=-1.08),
        status=UnitStatus.AVAILABLE,
    )


def test_attendance_panel_apply_pda_toggles(qt_app: QApplication) -> None:
    from bluewtach_999.ui.attendance_panel import AttendancePanel

    # Hand-wired stack sharing the attendance service across app + dispatch.
    bus = EventBus()
    units = UnitService(event_bus=bus)
    incidents = IncidentService(event_bus=bus)
    config = ConfigManager(roots=[_data_root()])
    stations = StationService(config=config, event_bus=bus, unit_service=units)
    attendance = AttendanceService(config=config, units=units, incidents=incidents)
    attendance.load()
    dispatch = DispatchService(
        event_bus=bus,
        gis=_FakeGIS(),
        units=units,
        stations=stations,
        incidents=incidents,
        attendance=attendance,
        config=config,
    )
    dispatch.load_catalogues()

    app = Application(event_bus=bus, config=config)
    app.units = units
    app.incidents = incidents
    app.attendance = attendance
    app.dispatch = dispatch

    for uid in ("wrl-1", "wrl-2"):
        units.register(_wrl(uid))

    inc = incidents.create(
        Service.FIRE_RESCUE,
        LatLon(lat=53.96, lon=-1.08),
        "small fire",
        priority=Priority.P3,
        code="FIRE YELLOW",
    )

    panel = AttendancePanel(app=app)
    panel.set_incident(inc.incident_id)
    qt_app.processEvents()
    assert panel._apply_btn.isEnabled() is True
    assert panel._apply_btn.text() == "Apply PDA"

    dispatch.apply_attendance_card(inc.incident_id)
    panel.set_incident(inc.incident_id)
    qt_app.processEvents()
    assert panel._apply_btn.isEnabled() is False
    assert panel._apply_btn.text() == "PDA applied"
