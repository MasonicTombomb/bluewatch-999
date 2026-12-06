"""Phase 2 tests: unit transitions and movement integrator."""

from __future__ import annotations

import pytest

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import Service, UnitStatus
from bluewtach_999.core.events import (
    TOPIC_UNIT_POSITION,
    TOPIC_UNIT_STATUS_CHANGED,
    UnitStatusChanged,
    VehiclePosition,
)
from bluewtach_999.core.models import (
    LatLon,
    RoadPreferences,
    Route,
    RouteSegment,
    Unit,
    VehicleDimensions,
    VehicleMass,
    VehiclePerformance,
    VehicleProfile,
)
from bluewtach_999.modules.vehicles.movement import MovementIntegrator
from bluewtach_999.modules.vehicles.units import UnitError, UnitService


def _vehicle() -> VehicleProfile:
    return VehicleProfile(
        vehicle_profile="police_response_car",
        service=Service.POLICE,
        category="response_car",
        performance=VehiclePerformance(
            maximum_speed_kmh=200,
            acceleration_mps2=3.0,
            deceleration_mps2=5.0,
            turning_factor=0.9,
        ),
        dimensions=VehicleDimensions(length_m=4.7, width_m=1.9, height_m=1.5),
        mass=VehicleMass(tonnes=1.8),
        road_preferences=RoadPreferences(),
    )


def _three_segment_route() -> Route:
    # 100m north, 100m east, 100m south, each at 20 m/s.
    def seg(u: int, v: int, start: LatLon, end: LatLon) -> RouteSegment:
        return RouteSegment(
            edge_key=(u, v, 0),
            geometry=[start, end],
            distance_m=100.0,
            estimated_speed_mps=20.0,
            highway="primary",
        )

    p0 = LatLon(53.95, -1.08)
    p1 = LatLon(53.951, -1.08)
    p2 = LatLon(53.951, -1.079)
    p3 = LatLon(53.95, -1.079)
    return Route(
        segments=[seg(1, 2, p0, p1), seg(2, 3, p1, p2), seg(3, 4, p2, p3)],
        origin=p0,
        destination=p3,
    )


def _make_unit(route: Route) -> Unit:
    return Unit(
        unit_id="POL-001",
        service=Service.POLICE,
        vehicle_profile=_vehicle(),
        home_station="POL-STN-001",
        location=route.segments[0].geometry[0],
        status=UnitStatus.MOBILISING,
        current_route=route,
        current_incident="INC-0001",
    )


# ----------------------------------------------------------------------
# UnitService
# ----------------------------------------------------------------------


def test_unit_service_rejects_illegal_transitions() -> None:
    bus = EventBus()
    svc = UnitService(event_bus=bus)
    route = _three_segment_route()
    svc.register(_make_unit(route))
    with pytest.raises(UnitError):
        svc.set_status("POL-001", UnitStatus.ON_SCENE)


def test_unit_service_publishes_status_event() -> None:
    bus = EventBus()
    svc = UnitService(event_bus=bus)
    route = _three_segment_route()
    svc.register(_make_unit(route))
    seen: list[UnitStatusChanged] = []
    bus.subscribe(TOPIC_UNIT_STATUS_CHANGED, seen.append)
    svc.set_status("POL-001", UnitStatus.EN_ROUTE)
    assert seen and seen[-1].current == UnitStatus.EN_ROUTE


# ----------------------------------------------------------------------
# Movement
# ----------------------------------------------------------------------


def test_route_remaining_eta_shrinks_as_progress_grows() -> None:
    route = _three_segment_route()
    unit = _make_unit(route)
    full = unit.remaining_eta.total_seconds()
    unit.route_progress_m = 150.0
    half = unit.remaining_eta.total_seconds()
    assert half < full
    assert half == pytest.approx(150.0 / 20.0)


def test_movement_advances_correct_distance_in_10s() -> None:
    bus = EventBus()
    svc = UnitService(event_bus=bus)
    route = _three_segment_route()
    svc.register(_make_unit(route))
    integrator = MovementIntegrator(event_bus=bus, unit_service=svc)
    # After 10 s at 20 m/s we expect ~200 m of progress — well into segment 2.
    integrator.advance_unit("POL-001", 10.0)
    assert svc.get("POL-001").route_progress_m == pytest.approx(200.0)
    assert svc.get("POL-001").status == UnitStatus.EN_ROUTE


def test_movement_transitions_mobilising_to_en_route_on_first_tick() -> None:
    bus = EventBus()
    svc = UnitService(event_bus=bus)
    route = _three_segment_route()
    svc.register(_make_unit(route))
    seen: list[UnitStatusChanged] = []
    bus.subscribe(TOPIC_UNIT_STATUS_CHANGED, seen.append)
    integrator = MovementIntegrator(event_bus=bus, unit_service=svc)
    integrator.advance_unit("POL-001", 0.1)
    assert any(evt.current == UnitStatus.EN_ROUTE for evt in seen)


def test_movement_transitions_to_on_scene_exactly_once() -> None:
    bus = EventBus()
    svc = UnitService(event_bus=bus)
    route = _three_segment_route()
    svc.register(_make_unit(route))
    seen: list[UnitStatusChanged] = []
    bus.subscribe(TOPIC_UNIT_STATUS_CHANGED, seen.append)
    integrator = MovementIntegrator(event_bus=bus, unit_service=svc)
    # 100 m/s × 20 s = 2000 m — far past the 300 m route; should arrive.
    integrator.advance_unit("POL-001", 20.0)
    on_scene_events = [evt for evt in seen if evt.current == UnitStatus.ON_SCENE]
    assert len(on_scene_events) == 1
    # Running the integrator again does nothing (unit is no longer MOBILISING/EN_ROUTE).
    integrator.advance_unit("POL-001", 5.0)
    assert len([evt for evt in seen if evt.current == UnitStatus.ON_SCENE]) == 1


def test_movement_publishes_vehicle_position_events() -> None:
    bus = EventBus()
    svc = UnitService(event_bus=bus)
    route = _three_segment_route()
    svc.register(_make_unit(route))
    positions: list[VehiclePosition] = []
    bus.subscribe(TOPIC_UNIT_POSITION, positions.append)
    integrator = MovementIntegrator(event_bus=bus, unit_service=svc)
    for _ in range(5):
        integrator.advance_unit("POL-001", 1.0)
    assert len(positions) >= 5
    assert positions[0].unit_id == "POL-001"
    # Location should be moving — later positions differ from the first.
    assert positions[-1].location != positions[0].location
