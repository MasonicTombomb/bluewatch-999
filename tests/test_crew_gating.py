"""Phase 7 crew-gating tests.

Verifies the Unit.effective_status / unavailability_reason pair:

- A unit whose vehicle has no ``minimum`` crew stays ``AVAILABLE``.
- A unit whose crew dict covers the ``minimum`` stays ``AVAILABLE``.
- A unit whose crew dict is short on any role is reported as
  ``UNAVAILABLE`` with a readable ``unavailability_reason``.
- PersonnelService.assign_to_unit rebuilds the unit.crew dict so
  removing a crew member flips the unit UNAVAILABLE and restoring it
  flips back.
- A vehicle declaring ``qualifications_required`` counts a person
  toward their role only when the person holds every required tag.
"""

from __future__ import annotations

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import Service, UnitStatus
from bluewtach_999.core.models import LatLon, Person, Unit
from bluewtach_999.core.models.vehicle import (
    CrewRequirement,
    VehicleDimensions,
    VehicleMass,
    VehiclePerformance,
    VehicleProfile,
)
from bluewtach_999.modules.personnel.service import PersonnelService
from bluewtach_999.modules.vehicles.units import UnitService


def _profile(
    name: str = "test_pump",
    *,
    minimum: dict[str, int] | None = None,
    qualifications_required: list[str] | None = None,
) -> VehicleProfile:
    return VehicleProfile(
        vehicle_profile=name,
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
        crew_requirements=CrewRequirement(
            minimum=minimum or {},
            qualifications_required=qualifications_required or [],
        ),
    )


def _unit(unit_id: str, profile: VehicleProfile, crew: dict[str, int] | None = None) -> Unit:
    return Unit(
        unit_id=unit_id,
        service=Service.FIRE_RESCUE,
        vehicle_profile=profile,
        home_station="test",
        location=LatLon(lat=53.95, lon=-1.08),
        status=UnitStatus.AVAILABLE,
        crew=dict(crew or {}),
    )


def test_no_minimum_means_always_available() -> None:
    unit = _unit("U1", _profile(minimum=None))
    assert unit.effective_status == UnitStatus.AVAILABLE
    assert unit.unavailability_reason is None


def test_satisfied_minimum_is_available() -> None:
    unit = _unit(
        "U2",
        _profile(minimum={"firefighter": 4}),
        crew={"firefighter": 4, "crew_manager": 1},
    )
    assert unit.effective_status == UnitStatus.AVAILABLE
    assert unit.unavailability_reason is None


def test_short_crew_flips_unavailable_with_reason() -> None:
    unit = _unit(
        "U3",
        _profile(minimum={"firefighter": 4}),
        crew={"firefighter": 2},
    )
    assert unit.effective_status == UnitStatus.UNAVAILABLE
    reason = unit.unavailability_reason
    assert reason is not None
    assert "firefighter 2/4" in reason


def _wire() -> tuple[UnitService, PersonnelService]:
    from bluewtach_999.app.config_manager import ConfigManager

    bus = EventBus()
    units = UnitService(event_bus=bus)
    personnel = PersonnelService(config=ConfigManager(), event_bus=bus, units=units)
    return units, personnel


def _person(pid: str, role: str, qualifications: list[str] | None = None) -> Person:
    return Person(
        person_id=pid,
        display_name=pid,
        service=Service.FIRE_RESCUE,
        rank="FF",
        crew_role=role,
        home_station="test",
        qualifications=qualifications or [],
    )


def test_personnel_assignment_populates_crew_and_restores_availability() -> None:
    units, personnel = _wire()
    unit = _unit("U4", _profile(minimum={"firefighter": 4}), crew={})
    units.register(unit)

    # Initially short-crewed.
    assert unit.effective_status == UnitStatus.UNAVAILABLE

    people = [_person(f"FF-{i}", "firefighter") for i in range(4)]
    for p in people:
        personnel.register(p)
    personnel.assign_to_unit(unit.unit_id, [p.person_id for p in people])

    assert unit.crew == {"firefighter": 4}
    assert unit.effective_status == UnitStatus.AVAILABLE


def test_sending_someone_off_duty_flips_unit_unavailable() -> None:
    units, personnel = _wire()
    unit = _unit("U5", _profile(minimum={"firefighter": 4}), crew={})
    units.register(unit)
    people = [_person(f"FF-X-{i}", "firefighter") for i in range(4)]
    for p in people:
        personnel.register(p)
    personnel.assign_to_unit(unit.unit_id, [p.person_id for p in people])

    personnel.set_on_duty(people[0].person_id, False)
    assert unit.crew.get("firefighter", 0) == 3
    assert unit.effective_status == UnitStatus.UNAVAILABLE
    assert unit.unavailability_reason is not None


def test_removing_required_qualification_drops_role_count() -> None:
    units, personnel = _wire()
    unit = _unit(
        "U6",
        _profile(
            minimum={"firefighter": 2},
            qualifications_required=["bA"],
        ),
        crew={},
    )
    units.register(unit)
    people = [
        _person("FF-Q-1", "firefighter", qualifications=["bA"]),
        _person("FF-Q-2", "firefighter", qualifications=["bA"]),
    ]
    for p in people:
        personnel.register(p)
    personnel.assign_to_unit(unit.unit_id, [p.person_id for p in people])
    assert unit.effective_status == UnitStatus.AVAILABLE

    personnel.remove_qualification("FF-Q-1", "bA")
    assert unit.effective_status == UnitStatus.UNAVAILABLE
    assert "firefighter 1/2" in (unit.unavailability_reason or "")

    personnel.add_qualification("FF-Q-1", "bA")
    assert unit.effective_status == UnitStatus.AVAILABLE
