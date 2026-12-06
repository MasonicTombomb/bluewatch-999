"""On-scene dwell driver tests."""

from __future__ import annotations

from typing import Any

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import Service, UnitStatus
from bluewtach_999.core.events import TOPIC_INCIDENT_READY_FOR_TRANSPORT
from bluewtach_999.core.models import LatLon, OnSceneDwell, Patient, Unit
from bluewtach_999.core.models.vehicle import (
    VehicleDimensions,
    VehicleMass,
    VehiclePerformance,
    VehicleProfile,
)
from bluewtach_999.modules.clinical.on_scene_dwell import OnSceneDwellDriver
from bluewtach_999.modules.incidents.service import IncidentService
from bluewtach_999.modules.vehicles.units import UnitService


def _profile() -> VehicleProfile:
    return VehicleProfile(
        vehicle_profile="dca",
        service=Service.AMBULANCE,
        category="double_crewed_ambulance",
        performance=VehiclePerformance(
            maximum_speed_kmh=140.0,
            acceleration_mps2=3.0,
            deceleration_mps2=5.0,
            turning_factor=0.7,
        ),
        dimensions=VehicleDimensions(length_m=6.0, width_m=2.2, height_m=2.8),
        mass=VehicleMass(tonnes=3.5),
    )


def _wire() -> tuple[EventBus, IncidentService, UnitService, OnSceneDwellDriver]:
    bus = EventBus()
    inc = IncidentService(event_bus=bus)
    units = UnitService(event_bus=bus)
    driver = OnSceneDwellDriver(event_bus=bus, incidents=inc, units=units)
    return bus, inc, units, driver


def _place_unit_on_scene(
    inc: IncidentService,
    units: UnitService,
    *,
    call_id: str | None = None,
) -> tuple[Any, Any]:
    incident = inc.create(
        Service.AMBULANCE,
        LatLon(lat=53.96, lon=-1.08),
        "Chest pain",
    )
    incident.call_id = call_id
    incident.patient = Patient(presenting_condition="chest pain")
    unit = Unit(
        unit_id="AMB-TEST-01",
        service=Service.AMBULANCE,
        vehicle_profile=_profile(),
        home_station="test",
        location=LatLon(lat=53.96, lon=-1.08),
        status=UnitStatus.AVAILABLE,
    )
    units.register(unit)
    unit.current_incident = incident.incident_id
    units.set_status(unit.unit_id, UnitStatus.ASSIGNED)
    units.set_status(unit.unit_id, UnitStatus.MOBILISING)
    units.set_status(unit.unit_id, UnitStatus.EN_ROUTE)
    units.set_status(unit.unit_id, UnitStatus.ON_SCENE)
    return incident, unit


def test_driver_advances_through_dwell_chain() -> None:
    bus, inc, units, driver = _wire()
    driver.register_dwells(
        {"amb_test": OnSceneDwell(on_scene_s=60, treating_s=120, packaging_s=30)}
    )
    ready: list[Any] = []
    bus.subscribe(TOPIC_INCIDENT_READY_FOR_TRANSPORT, ready.append)

    _, unit = _place_unit_on_scene(inc, units, call_id="amb_test")
    assert unit.status == UnitStatus.ON_SCENE

    driver.on_tick(30.0)
    assert unit.status == UnitStatus.ON_SCENE
    driver.on_tick(30.0)  # reaches 60s
    assert unit.status == UnitStatus.TREATING

    driver.on_tick(60.0)
    assert unit.status == UnitStatus.TREATING
    driver.on_tick(60.0)  # 120s treating → packaged
    assert unit.status == UnitStatus.PACKAGED
    assert ready == []  # packaging timer still running

    driver.on_tick(30.0)  # 30s packaging done → ready
    assert len(ready) == 1
    assert ready[0]["unit_id"] == unit.unit_id


def test_driver_is_noop_for_non_ambulance_units() -> None:
    _bus, inc, units, driver = _wire()
    incident = inc.create(
        Service.POLICE,
        LatLon(lat=53.96, lon=-1.08),
        "Arrest",
    )
    profile = _profile()
    profile = profile.model_copy(update={"service": Service.POLICE})
    unit = Unit(
        unit_id="POL-TEST-01",
        service=Service.POLICE,
        vehicle_profile=profile,
        home_station="test",
        location=LatLon(lat=53.96, lon=-1.08),
        status=UnitStatus.AVAILABLE,
    )
    units.register(unit)
    unit.current_incident = incident.incident_id
    units.set_status(unit.unit_id, UnitStatus.ASSIGNED)
    units.set_status(unit.unit_id, UnitStatus.MOBILISING)
    units.set_status(unit.unit_id, UnitStatus.EN_ROUTE)
    units.set_status(unit.unit_id, UnitStatus.ON_SCENE)

    driver.on_tick(10_000.0)
    assert unit.status == UnitStatus.ON_SCENE


def test_default_dwell_applies_when_call_has_none() -> None:
    _bus, inc, units, driver = _wire()
    _, unit = _place_unit_on_scene(inc, units, call_id=None)
    driver.on_tick(130.0)  # default on_scene_s = 120
    assert unit.status == UnitStatus.TREATING
