"""Phase 6 incident-command tests.

Exercise the ICS layer in isolation on bare service instances — no GIS
or routing required. Verifies the lifecycle:

- Declaring a major incident spawns an :class:`IncidentCommand` and
  flips the incident's ``major_incident`` + ``command_id`` fields.
- The first unit to go ``ON_SCENE`` on that incident becomes commander.
- Requesting additional resources fires
  ``dispatch.additional_requested`` and lands on the ledger.
"""

from __future__ import annotations

from typing import Any

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import Service, UnitStatus
from bluewtach_999.core.events import (
    TOPIC_DISPATCH_ADDITIONAL_REQUESTED,
    TOPIC_INCIDENT_COMMAND_DECLARED,
    TOPIC_INCIDENT_COMMANDER_ASSIGNED,
    DispatchAdditionalRequested,
    IncidentCommandDeclared,
    IncidentCommanderAssigned,
)
from bluewtach_999.core.models import LatLon, Unit
from bluewtach_999.core.models.vehicle import (
    VehicleDimensions,
    VehicleMass,
    VehiclePerformance,
    VehicleProfile,
)
from bluewtach_999.modules.incidents.command import IncidentCommandService
from bluewtach_999.modules.incidents.service import IncidentService
from bluewtach_999.modules.vehicles.units import UnitService


def _profile() -> VehicleProfile:
    return VehicleProfile(
        vehicle_profile="test_pump",
        service=Service.FIRE_RESCUE,
        category="heavy_fire_appliance",
        performance=VehiclePerformance(
            maximum_speed_kmh=100.0,
            acceleration_mps2=3.0,
            deceleration_mps2=5.0,
            turning_factor=0.7,
        ),
        dimensions=VehicleDimensions(length_m=7.5, width_m=2.4, height_m=3.3),
        mass=VehicleMass(tonnes=12.0),
    )


def _build_unit(unit_id: str, units: UnitService) -> Unit:
    unit = Unit(
        unit_id=unit_id,
        service=Service.FIRE_RESCUE,
        vehicle_profile=_profile(),
        home_station="test-station",
        location=LatLon(lat=53.950, lon=-1.080),
        status=UnitStatus.AVAILABLE,
    )
    units.register(unit)
    return unit


def _wire() -> tuple[EventBus, IncidentService, UnitService, IncidentCommandService]:
    bus = EventBus()
    incidents = IncidentService(event_bus=bus)
    units = UnitService(event_bus=bus)
    command = IncidentCommandService(event_bus=bus, incidents=incidents, units=units)
    return bus, incidents, units, command


def test_declare_major_incident_spawns_command() -> None:
    bus, incidents, _units, command = _wire()
    declared: list[Any] = []
    bus.subscribe(TOPIC_INCIDENT_COMMAND_DECLARED, declared.append)

    incident = incidents.create(
        Service.FIRE_RESCUE, LatLon(lat=53.959, lon=-1.08), "Structural fire"
    )
    cmd = command.declare(incident.incident_id, reason="test_declare")

    refreshed = incidents.get(incident.incident_id)
    assert refreshed.major_incident is True
    assert refreshed.command_id == cmd.command_id
    assert command.for_incident(incident.incident_id) is cmd
    assert declared, "incident.command_declared must fire"
    assert isinstance(declared[0], IncidentCommandDeclared)
    assert declared[0].reason == "test_declare"


def test_declare_is_idempotent_per_service() -> None:
    _bus, incidents, _units, command = _wire()
    incident = incidents.create(
        Service.FIRE_RESCUE, LatLon(lat=53.959, lon=-1.08), "Structural fire"
    )
    first = command.declare(incident.incident_id)
    second = command.declare(incident.incident_id)
    assert first.command_id == second.command_id


def test_first_on_scene_unit_becomes_commander() -> None:
    bus, incidents, units, command = _wire()
    commander_events: list[Any] = []
    bus.subscribe(TOPIC_INCIDENT_COMMANDER_ASSIGNED, commander_events.append)

    incident = incidents.create(
        Service.FIRE_RESCUE, LatLon(lat=53.959, lon=-1.08), "Structural fire"
    )
    command.declare(incident.incident_id)

    unit = _build_unit("FIRE-TEST-01", units)
    incidents.attach_unit(incident.incident_id, unit.unit_id)
    unit.current_incident = incident.incident_id
    # Walk the full lifecycle so the declared transition graph is honoured.
    units.set_status(unit.unit_id, UnitStatus.ASSIGNED)
    units.set_status(unit.unit_id, UnitStatus.MOBILISING)
    units.set_status(unit.unit_id, UnitStatus.EN_ROUTE)
    units.set_status(unit.unit_id, UnitStatus.ON_SCENE)

    cmd = command.for_incident(incident.incident_id)
    assert cmd is not None
    assert cmd.commander_unit_id == unit.unit_id
    assert commander_events, "incident.commander_assigned must fire"
    assert isinstance(commander_events[0], IncidentCommanderAssigned)


def test_request_additional_resources_updates_ledger_and_fires_event() -> None:
    bus, incidents, _units, command = _wire()
    requests: list[Any] = []
    bus.subscribe(TOPIC_DISPATCH_ADDITIONAL_REQUESTED, requests.append)

    incident = incidents.create(
        Service.FIRE_RESCUE, LatLon(lat=53.959, lon=-1.08), "Structural fire"
    )
    command.record_additional_request(
        incident.incident_id,
        "heavy_fire_appliance",
        2,
        requested_by_unit_id="FIRE-TEST-01",
        note="persons reporting",
    )

    cmd = command.for_incident(incident.incident_id)
    assert cmd is not None
    assert cmd.committed_total("heavy_fire_appliance") == 2
    refreshed = incidents.get(incident.incident_id)
    assert refreshed.additional_resources_required["heavy_fire_appliance"] == 2
    assert requests and isinstance(requests[0], DispatchAdditionalRequested)
    assert requests[0].quantity == 2
    assert requests[0].resource_type == "heavy_fire_appliance"


def test_p1_priority_auto_declares_on_first_on_scene() -> None:
    bus, incidents, units, _command = _wire()
    declared: list[Any] = []
    bus.subscribe(TOPIC_INCIDENT_COMMAND_DECLARED, declared.append)

    from bluewtach_999.core.enums import Priority

    incident = incidents.create(
        Service.FIRE_RESCUE,
        LatLon(lat=53.959, lon=-1.08),
        "Collapse",
        priority=Priority.P1,
    )

    unit = _build_unit("FIRE-TEST-02", units)
    incidents.attach_unit(incident.incident_id, unit.unit_id)
    unit.current_incident = incident.incident_id
    units.set_status(unit.unit_id, UnitStatus.ASSIGNED)
    units.set_status(unit.unit_id, UnitStatus.MOBILISING)
    units.set_status(unit.unit_id, UnitStatus.EN_ROUTE)
    units.set_status(unit.unit_id, UnitStatus.ON_SCENE)

    assert declared, "P1 incidents must auto-declare command on first on-scene"
    assert incidents.get(incident.incident_id).command_id is not None
