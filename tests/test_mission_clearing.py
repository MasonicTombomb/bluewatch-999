"""Phase 17 — mission clearing: required equipment must be on scene."""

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
from bluewtach_999.core.models.vehicle import EquipmentItem as VehicleEquipment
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


def _profile(
    name: str, category: str, *, equipment: list[str] | None = None
) -> VehicleProfile:
    return VehicleProfile(
        vehicle_profile=name,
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
        equipment=[VehicleEquipment(item=i) for i in (equipment or [])],
    )


def _unit(
    unit_id: str, category: str, *, equipment: list[str] | None = None
) -> Unit:
    return Unit(
        unit_id=unit_id,
        service=Service.FIRE_RESCUE,
        vehicle_profile=_profile(unit_id, category, equipment=equipment),
        home_station=f"station-{unit_id}",
        location=LatLon(lat=53.96, lon=-1.08),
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


def test_required_equipment_tracked_on_incident(
    stack: tuple[DispatchService, UnitService, IncidentService],
) -> None:
    _dispatch, _units, incidents = stack
    inc = incidents.create(
        Service.FIRE_RESCUE,
        LatLon(lat=53.96, lon=-1.08),
        "test",
        priority=Priority.P3,
    )
    incidents.set_required_equipment(
        inc.incident_id, ["hydraulic_cutter", "chainsaw"]
    )
    assert incidents.get(inc.incident_id).required_equipment == [
        "hydraulic_cutter",
        "chainsaw",
    ]
    # Setting again with duplicates dedupes while keeping order.
    incidents.set_required_equipment(
        inc.incident_id, ["chainsaw", "chainsaw", "aed"]
    )
    assert incidents.get(inc.incident_id).required_equipment == ["chainsaw", "aed"]


def test_mission_not_clear_until_equipment_on_scene(
    stack: tuple[DispatchService, UnitService, IncidentService],
) -> None:
    dispatch, units, incidents = stack
    # Two WrLs, one of them with cutters (needed for clearing). Only the
    # non-cutter unit will go on scene first; the mission must stay open.
    units.register(_unit("wrl-cutter", "heavy_fire_appliance", equipment=["hydraulic_cutter", "breathing_apparatus_scott"]))
    units.register(_unit("wrl-plain", "heavy_fire_appliance", equipment=["breathing_apparatus_scott"]))
    units.register(_unit("wrl-other", "heavy_fire_appliance", equipment=["breathing_apparatus_scott"]))
    units.register(_unit("alp", "aerial_appliance"))
    units.register(_unit("rescue", "heavy_rescue", equipment=["hydraulic_cutter", "hydraulic_spreader"]))

    inc = incidents.create(
        Service.FIRE_RESCUE,
        LatLon(lat=53.96, lon=-1.08),
        "RTC with entrapment",
        priority=Priority.P1,
        code="FIRE RED",
    )
    dispatch.apply_attendance_card(inc.incident_id)

    # Nobody on scene yet.
    progress = dispatch.attendance_progress(inc.incident_id)
    assert progress is not None
    assert progress.all_on_scene is False
    assert "hydraulic_cutter" in progress.missing_equipment

    # Put non-cutter units on scene only — mission still can't clear.
    for uid in ("wrl-plain", "wrl-other", "alp"):
        u = units.get(uid)
        u.status = UnitStatus.ON_SCENE
    progress = dispatch.attendance_progress(inc.incident_id)
    assert progress is not None
    assert "hydraulic_cutter" in progress.missing_equipment
    assert progress.clear is False

    # Put the cutter-carrying rescue unit on scene — equipment satisfied.
    units.get("rescue").status = UnitStatus.ON_SCENE
    units.get("wrl-cutter").status = UnitStatus.ON_SCENE
    progress = dispatch.attendance_progress(inc.incident_id)
    assert progress is not None
    assert progress.missing_equipment == []
    # all on-scene slots now satisfied
    for slot in progress.slots:
        if slot.mandatory:
            assert slot.on_scene >= slot.required
    assert progress.clear is True
