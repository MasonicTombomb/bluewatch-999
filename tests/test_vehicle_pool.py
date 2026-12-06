"""Phase 17 polish — vehicle-pool smoke tests.

Instantiates :class:`VehiclePoolWindow` headlessly and confirms:

- rows are populated from the registered units,
- the service filter narrows the grid,
- picking a target incident + selecting rows + clicking Dispatch
  actually assigns through :meth:`DispatchService.assign_units`.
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


def _unit(uid: str, svc: Service, category: str) -> Unit:
    return Unit(
        unit_id=uid,
        service=svc,
        vehicle_profile=VehicleProfile(
            vehicle_profile=uid,
            service=svc,
            category=category,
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


def _stack() -> tuple[Application, UnitService, IncidentService, DispatchService]:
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
    return app, units, incidents, dispatch


def test_vehicle_pool_lists_and_filters(qt_app: QApplication) -> None:
    from bluewtach_999.ui.vehicle_pool_window import VehiclePoolWindow

    app, units, _incidents, _dispatch = _stack()
    units.register(_unit("dca-1", Service.AMBULANCE, "double_crewed_ambulance"))
    units.register(_unit("wrl-1", Service.FIRE_RESCUE, "heavy_fire_appliance"))
    units.register(_unit("rrc-1", Service.POLICE, "response_car"))

    pool = VehiclePoolWindow(app=app)
    qt_app.processEvents()
    assert pool._table.rowCount() == 3

    # Narrow to ambulance.
    idx = pool._service_filter.findData("ambulance")
    pool._service_filter.setCurrentIndex(idx)
    qt_app.processEvents()
    assert pool._table.rowCount() == 1
    assert pool._table.item(0, 0).text() == "dca-1"


def test_vehicle_pool_dispatch_batch_assigns(qt_app: QApplication) -> None:
    from bluewtach_999.ui.vehicle_pool_window import VehiclePoolWindow

    app, units, incidents, _dispatch = _stack()
    units.register(_unit("wrl-1", Service.FIRE_RESCUE, "heavy_fire_appliance"))
    units.register(_unit("wrl-2", Service.FIRE_RESCUE, "heavy_fire_appliance"))
    inc = incidents.create(
        Service.FIRE_RESCUE,
        LatLon(lat=53.96, lon=-1.08),
        "test",
        priority=Priority.P1,
    )

    pool = VehiclePoolWindow(app=app)
    qt_app.processEvents()

    target_idx = pool._incident_combo.findData(inc.incident_id)
    assert target_idx > 0
    pool._incident_combo.setCurrentIndex(target_idx)
    pool._table.selectAll()
    qt_app.processEvents()
    pool._dispatch_selection()
    qt_app.processEvents()

    assigned = incidents.get(inc.incident_id).assigned_units
    assert set(assigned) == {"wrl-1", "wrl-2"}
