"""Phase 17 polish — batch assignment + candidate ranking."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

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


def _unit(unit_id: str, category: str, *, lat: float, lon: float) -> Unit:
    return Unit(
        unit_id=unit_id,
        service=Service.FIRE_RESCUE,
        vehicle_profile=VehicleProfile(
            vehicle_profile=unit_id,
            service=Service.FIRE_RESCUE,
            category=category,
            performance=VehiclePerformance(
                maximum_speed_kmh=120.0,
                acceleration_mps2=3.0,
                deceleration_mps2=5.0,
                turning_factor=0.7,
            ),
            dimensions=VehicleDimensions(length_m=7.5, width_m=2.4, height_m=3.3),
            mass=VehicleMass(tonnes=12.0),
            crew_requirements=CrewRequirement(),
        ),
        home_station=f"station-{unit_id}",
        location=LatLon(lat=lat, lon=lon),
        status=UnitStatus.AVAILABLE,
    )


@pytest.fixture
def stack() -> tuple[DispatchService, UnitService, IncidentService]:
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
    return dispatch, units, incidents


def test_candidates_for_slot_ranked_by_distance(
    stack: tuple[DispatchService, UnitService, IncidentService],
) -> None:
    dispatch, units, incidents = stack
    units.register(_unit("far", "heavy_fire_appliance", lat=54.0, lon=-1.08))
    units.register(_unit("near", "heavy_fire_appliance", lat=53.9601, lon=-1.08))
    units.register(_unit("mid", "heavy_fire_appliance", lat=53.98, lon=-1.08))

    inc = incidents.create(
        Service.FIRE_RESCUE,
        LatLon(lat=53.96, lon=-1.08),
        "test",
        priority=Priority.P1,
    )
    cands = dispatch.candidates_for_slot(
        inc.incident_id, ["heavy_fire_appliance"]
    )
    assert [u.unit_id for u in cands] == ["near", "mid", "far"]
    # Exclude filters out a specific id.
    cands2 = dispatch.candidates_for_slot(
        inc.incident_id, ["heavy_fire_appliance"], excluded={"near"}
    )
    assert [u.unit_id for u in cands2] == ["mid", "far"]


def test_assign_units_assigns_many_in_one_call(
    stack: tuple[DispatchService, UnitService, IncidentService],
) -> None:
    dispatch, units, incidents = stack
    units.register(_unit("a", "heavy_fire_appliance", lat=53.961, lon=-1.08))
    units.register(_unit("b", "heavy_fire_appliance", lat=53.962, lon=-1.08))
    units.register(_unit("c", "aerial_appliance", lat=53.963, lon=-1.08))

    inc = incidents.create(
        Service.FIRE_RESCUE,
        LatLon(lat=53.96, lon=-1.08),
        "test",
        priority=Priority.P1,
    )
    assigned = dispatch.assign_units(inc.incident_id, ["a", "b", "c"])
    assert [u.unit_id for u in assigned] == ["a", "b", "c"]
    # Status flipped away from AVAILABLE via the real assign path.
    for uid in ("a", "b", "c"):
        assert units.get(uid).status != UnitStatus.AVAILABLE


def test_assign_units_skips_unavailable_without_crashing(
    stack: tuple[DispatchService, UnitService, IncidentService],
) -> None:
    dispatch, units, incidents = stack
    units.register(_unit("ok", "heavy_fire_appliance", lat=53.961, lon=-1.08))
    busy = _unit("busy", "heavy_fire_appliance", lat=53.962, lon=-1.08)
    busy.status = UnitStatus.ON_SCENE
    units.register(busy)

    inc = incidents.create(
        Service.FIRE_RESCUE,
        LatLon(lat=53.96, lon=-1.08),
        "test",
        priority=Priority.P1,
    )
    assigned = dispatch.assign_units(inc.incident_id, ["busy", "ok"])
    assert [u.unit_id for u in assigned] == ["ok"]
