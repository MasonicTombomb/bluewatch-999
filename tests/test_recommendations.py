"""Phase 5 dispatch recommendation scoring tests.

Synthetic three-station setup. ``score_units`` must:

- Reward units whose capability tag set covers the code's requirements.
- Break ties on ETA (straight-line) when capability match is equal.
- Fall back to cheapest ``annual_running_gbp`` when both score and
  ETA are tied, deterministically.
- Drop units failing the crew gate.
"""

from __future__ import annotations

from bluewtach_999.core.enums import Priority, Service, UnitStatus
from bluewtach_999.core.models import (
    LatLon,
    PriorityResources,
    ServiceCode,
    Unit,
)
from bluewtach_999.core.models.vehicle import (
    CrewRequirement,
    VehicleCost,
    VehicleDimensions,
    VehicleMass,
    VehiclePerformance,
    VehicleProfile,
)
from bluewtach_999.modules.dispatch.recommendations import score_units


def _profile(
    name: str,
    category: str,
    *,
    capabilities: list[str] | None = None,
    max_kmh: float = 120.0,
    annual_running_gbp: float | None = None,
    minimum_crew: dict[str, int] | None = None,
) -> VehicleProfile:
    return VehicleProfile(
        vehicle_profile=name,
        service=Service.FIRE_RESCUE,
        category=category,
        performance=VehiclePerformance(
            maximum_speed_kmh=max_kmh,
            acceleration_mps2=3.0,
            deceleration_mps2=5.0,
            turning_factor=0.7,
        ),
        dimensions=VehicleDimensions(length_m=7.5, width_m=2.4, height_m=3.3),
        mass=VehicleMass(tonnes=12.0),
        capabilities=capabilities or [],
        crew_requirements=CrewRequirement(minimum=minimum_crew or {}),
        cost=VehicleCost(annual_running_gbp=annual_running_gbp)
        if annual_running_gbp is not None
        else None,
    )


def _unit(
    unit_id: str,
    location: LatLon,
    profile: VehicleProfile,
    *,
    crew: dict[str, int] | None = None,
) -> Unit:
    return Unit(
        unit_id=unit_id,
        service=Service.FIRE_RESCUE,
        vehicle_profile=profile,
        home_station=f"station-{unit_id}",
        location=location,
        status=UnitStatus.AVAILABLE,
        crew=dict(crew or {}),
    )


_INCIDENT = LatLon(lat=53.9590, lon=-1.0815)  # York Minster


def _fire_red_code() -> ServiceCode:
    return ServiceCode(
        code="FIRE RED",
        colour="red",
        display_name="FIRE RED",
        service=Service.FIRE_RESCUE,
        capabilities_required=["structural_firefighting"],
        capabilities_preferred=["rescue_at_height"],
        resources_by_priority={
            Priority.P1: PriorityResources(
                required={"heavy_fire_appliance": 2},
                preferred={"aerial_appliance": 1},
            ),
        },
    )


def test_capability_match_beats_proximity() -> None:
    """A nearer response car without the required capability must lose to a
    heavy_fire_appliance that has it."""
    pump = _profile(
        "pump",
        "heavy_fire_appliance",
        capabilities=["structural_firefighting"],
        max_kmh=100.0,
    )
    car = _profile(
        "car",
        "response_car",
        capabilities=["patrol"],
        max_kmh=200.0,
    )
    units = [
        _unit("P1", LatLon(lat=53.9500, lon=-1.0900), pump),  # ~1.3 km
        _unit("C1", LatLon(lat=53.9588, lon=-1.0820), car),  # ~50 m
    ]
    recs = score_units(units, _INCIDENT, code=_fire_red_code(), priority=Priority.P1)
    assert recs[0].unit.unit_id == "P1"
    assert recs[0].match_quality > recs[1].match_quality


def test_eta_breaks_capability_ties() -> None:
    """Two identical-capability pumps: the closer one wins."""
    pump = _profile(
        "pump",
        "heavy_fire_appliance",
        capabilities=["structural_firefighting"],
        annual_running_gbp=42000,
    )
    near = _unit("NEAR", LatLon(lat=53.9588, lon=-1.0820), pump)
    far = _unit("FAR", LatLon(lat=53.9450, lon=-1.0500), pump)
    recs = score_units(
        [far, near], _INCIDENT, code=_fire_red_code(), priority=Priority.P1
    )
    assert recs[0].unit.unit_id == "NEAR"


def test_cost_breaks_full_tie_deterministically() -> None:
    """Same location, same capabilities, different running costs:
    cheapest wins; a re-ordered input produces the same answer."""
    cheap_profile = _profile(
        "cheap",
        "heavy_fire_appliance",
        capabilities=["structural_firefighting"],
        annual_running_gbp=30000,
    )
    costly_profile = _profile(
        "costly",
        "heavy_fire_appliance",
        capabilities=["structural_firefighting"],
        annual_running_gbp=60000,
    )
    shared = LatLon(lat=53.9588, lon=-1.0820)
    a = _unit("A", shared, cheap_profile)
    b = _unit("B", shared, costly_profile)

    recs1 = score_units([a, b], _INCIDENT, code=_fire_red_code(), priority=Priority.P1)
    recs2 = score_units([b, a], _INCIDENT, code=_fire_red_code(), priority=Priority.P1)
    assert recs1[0].unit.unit_id == "A"
    assert recs2[0].unit.unit_id == "A"
    assert [r.unit.unit_id for r in recs1] == [r.unit.unit_id for r in recs2]


def test_crew_gate_drops_uncrewed_unit() -> None:
    """A unit whose vehicle requires crew but has none is dropped."""
    gated = _profile(
        "gated",
        "heavy_fire_appliance",
        capabilities=["structural_firefighting"],
        minimum_crew={"firefighter": 4},
    )
    ok_profile = _profile(
        "ok",
        "heavy_fire_appliance",
        capabilities=["structural_firefighting"],
    )
    uncrewed = _unit("UNCREWED", LatLon(lat=53.9588, lon=-1.0820), gated)
    crewed = _unit("CREWED", LatLon(lat=53.9450, lon=-1.0500), ok_profile)
    recs = score_units(
        [uncrewed, crewed],
        _INCIDENT,
        code=_fire_red_code(),
        priority=Priority.P1,
    )
    assert [r.unit.unit_id for r in recs] == ["CREWED"]


def test_three_station_ranking() -> None:
    """Three stations, three pumps. Nearest with full capability wins; pump
    missing required capability drops below both."""
    full_profile = _profile(
        "full",
        "heavy_fire_appliance",
        capabilities=["structural_firefighting", "rescue_at_height"],
    )
    basic_profile = _profile(
        "basic",
        "heavy_fire_appliance",
        capabilities=["structural_firefighting"],
    )
    broken_profile = _profile(
        "broken",
        "community_vehicle",  # not listed in code's required/preferred bucket
        capabilities=["community_safety"],
    )
    units = [
        _unit("FULL", LatLon(lat=53.9560, lon=-1.0850), full_profile),  # ~440 m
        _unit("BASIC", LatLon(lat=53.9500, lon=-1.0900), basic_profile),  # ~1.1 km
        _unit("BROKEN", LatLon(lat=53.9588, lon=-1.0820), broken_profile),  # ~50 m
    ]
    recs = score_units(units, _INCIDENT, code=_fire_red_code(), priority=Priority.P1)
    ids = [r.unit.unit_id for r in recs]
    # BROKEN lacks required capability AND is the wrong category — must
    # rank last despite being closest.
    assert ids[-1] == "BROKEN"
    # FULL hits every required and every preferred capability. BASIC hits
    # only the required ones. With FULL also the closer of the two, it
    # must outrank BASIC.
    assert ids.index("FULL") < ids.index("BASIC")
