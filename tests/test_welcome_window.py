"""Phase 17 polish — welcome dashboard smoke test."""

from __future__ import annotations

import pytest

try:
    from PyQt6.QtWidgets import QApplication
except ModuleNotFoundError:  # pragma: no cover
    pytest.skip("PyQt6 unavailable", allow_module_level=True)

from bluewtach_999.app.application import Application
from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import Priority, Service, UnitStatus
from bluewtach_999.core.models import LatLon, Unit
from bluewtach_999.core.models.vehicle import (
    CrewRequirement,
    VehicleDimensions,
    VehicleMass,
    VehiclePerformance,
    VehicleProfile,
)
from bluewtach_999.modules.incidents.service import IncidentService
from bluewtach_999.modules.vehicles.units import UnitService


@pytest.fixture
def qt_app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _unit(uid: str, svc: Service) -> Unit:
    return Unit(
        unit_id=uid,
        service=svc,
        vehicle_profile=VehicleProfile(
            vehicle_profile=uid,
            service=svc,
            category="generic",
            performance=VehiclePerformance(
                maximum_speed_kmh=120.0,
                acceleration_mps2=3.0,
                deceleration_mps2=5.0,
                turning_factor=0.7,
            ),
            dimensions=VehicleDimensions(length_m=7.0, width_m=2.4, height_m=3.0),
            mass=VehicleMass(tonnes=5.0),
            crew_requirements=CrewRequirement(),
        ),
        home_station=f"station-{uid}",
        location=LatLon(lat=53.96, lon=-1.08),
        status=UnitStatus.AVAILABLE,
    )


def test_welcome_window_reflects_live_counts(qt_app: QApplication) -> None:
    from bluewtach_999.ui.welcome_window import WelcomeWindow

    bus = EventBus()
    config = ConfigManager(roots=[])
    app = Application(event_bus=bus, config=config)
    app.units = UnitService(event_bus=bus)
    app.incidents = IncidentService(event_bus=bus)

    app.units.register(_unit("dca-1", Service.AMBULANCE))
    app.units.register(_unit("rrc-1", Service.POLICE))
    app.units.register(_unit("rrc-2", Service.POLICE))
    app.incidents.create(
        Service.POLICE,
        LatLon(lat=53.96, lon=-1.08),
        "test",
        priority=Priority.P1,
    )

    win = WelcomeWindow(app=app)
    qt_app.processEvents()
    assert win._tile_open._value.text() == "1"
    assert win._tile_p1._value.text() == "1"
    assert win._tile_amb._value.text() == "1"
    assert win._tile_police._value.text() == "2"
