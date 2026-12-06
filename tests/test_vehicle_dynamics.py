"""Tests for the vehicle-dynamics layer that shapes GPS routing.

Covers all four of the observable behaviours the dynamics module provides:

- cruise vs. max speed under different response levels
- turning-factor-driven junction penalty
- surface filtering for ``avoid_unpaved``
- ETA shaped by the vehicle's own capability
"""

from __future__ import annotations

import networkx as nx
import pytest

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.core.enums import ResponseLevel, Service
from bluewtach_999.core.models import (
    LatLon,
    RoadPreferences,
    RoadProfiles,
    ServiceResponseProfiles,
    VehicleDimensions,
    VehicleMass,
    VehiclePerformance,
    VehicleProfile,
)
from bluewtach_999.modules.gis import vehicle_dynamics
from bluewtach_999.modules.gis.routing_networkx import NetworkxRoutingEngine


def _vehicle(
    *,
    service: Service = Service.POLICE,
    max_kmh: float = 250,
    cruise_kmh: float | None = 180,
    accel: float = 4.8,
    decel: float = 10,
    turning: float = 0.9,
    length_m: float = 4.7,
    width_m: float = 1.9,
    height_m: float = 1.5,
    mass_t: float = 1.7,
    prefs: RoadPreferences | None = None,
) -> VehicleProfile:
    return VehicleProfile(
        vehicle_profile="test",
        service=service,
        category="test",
        performance=VehiclePerformance(
            maximum_speed_kmh=max_kmh,
            cruise_speed_kmh=cruise_kmh,
            acceleration_mps2=accel,
            deceleration_mps2=decel,
            turning_factor=turning,
        ),
        dimensions=VehicleDimensions(length_m=length_m, width_m=width_m, height_m=height_m),
        mass=VehicleMass(tonnes=mass_t),
        road_preferences=prefs or RoadPreferences(),
    )


# ----------------------------------------------------------------------
# Per-function behaviour
# ----------------------------------------------------------------------


def test_cruise_speed_caps_routine_response() -> None:
    v = _vehicle(max_kmh=250, cruise_kmh=180)
    cap = vehicle_dynamics.vehicle_speed_cap_kmh(v, ResponseLevel.ROUTINE)
    assert cap == 180


def test_critical_response_unlocks_max_speed() -> None:
    v = _vehicle(max_kmh=250, cruise_kmh=180)
    cap = vehicle_dynamics.vehicle_speed_cap_kmh(v, ResponseLevel.CRITICAL)
    assert cap == 250


def test_missing_cruise_falls_back_to_fraction_of_max() -> None:
    v = _vehicle(max_kmh=200, cruise_kmh=None)
    cap = vehicle_dynamics.vehicle_speed_cap_kmh(v, ResponseLevel.EMERGENCY)
    assert cap == pytest.approx(200 * 0.85)


def test_effective_edge_speed_takes_minimum_of_road_and_vehicle() -> None:
    v = _vehicle(max_kmh=250, cruise_kmh=100)  # cruise is the cap
    # road allows 130 km/h, vehicle only cruises at 100
    speed = vehicle_dynamics.effective_edge_speed_mps(
        road_speed_kmh=130, vehicle=v, response_speed_multiplier=1.0,
        response_level=ResponseLevel.EMERGENCY,
    )
    assert speed == pytest.approx(100 / 3.6)


def test_response_multiplier_amplifies_road_speed() -> None:
    v = _vehicle(max_kmh=300, cruise_kmh=300)
    base = vehicle_dynamics.effective_edge_speed_mps(
        road_speed_kmh=60, vehicle=v, response_speed_multiplier=1.0,
        response_level=ResponseLevel.ROUTINE,
    )
    fast = vehicle_dynamics.effective_edge_speed_mps(
        road_speed_kmh=60, vehicle=v, response_speed_multiplier=1.35,
        response_level=ResponseLevel.EMERGENCY,
    )
    assert fast > base


def test_junction_penalty_higher_for_sluggish_vehicle() -> None:
    nimble = _vehicle(cruise_kmh=180, accel=5, decel=10, turning=0.93)
    truck = _vehicle(cruise_kmh=85, accel=1.2, decel=6, turning=0.55, mass_t=14.5)
    base = 3.0
    car_pen = vehicle_dynamics.junction_penalty_s(base, nimble, 1.0)
    truck_pen = vehicle_dynamics.junction_penalty_s(base, truck, 1.0)
    assert truck_pen > car_pen * 2


# ----------------------------------------------------------------------
# edge_passable
# ----------------------------------------------------------------------


def test_edge_passable_default_vehicle_ignores_restrictions() -> None:
    v = _vehicle(prefs=RoadPreferences())
    assert vehicle_dynamics.edge_passable(
        {"maxheight": "2.5", "maxweight": "7.5", "surface": "unpaved", "width": "1.2"},
        v,
    )


def test_edge_passable_filters_unpaved_when_asked() -> None:
    v = _vehicle(prefs=RoadPreferences(avoid_unpaved=True))
    assert not vehicle_dynamics.edge_passable({"surface": "gravel"}, v)
    assert vehicle_dynamics.edge_passable({"surface": "asphalt"}, v)
    assert vehicle_dynamics.edge_passable({}, v)  # missing tag = allowed


def test_edge_passable_filters_weight_when_asked() -> None:
    v = _vehicle(
        mass_t=14.5,
        prefs=RoadPreferences(avoid_weight_restricted_roads=True),
    )
    assert not vehicle_dynamics.edge_passable({"maxweight": "7.5"}, v)
    assert vehicle_dynamics.edge_passable({"maxweight": "20"}, v)


def test_edge_passable_filters_height_when_asked() -> None:
    v = _vehicle(
        height_m=3.2,
        prefs=RoadPreferences(avoid_height_restricted_roads=True),
    )
    assert not vehicle_dynamics.edge_passable({"maxheight": "2.5"}, v)
    assert vehicle_dynamics.edge_passable({"maxheight": "4.5"}, v)


def test_edge_passable_filters_narrow_lane_when_min_width_set() -> None:
    v = _vehicle(prefs=RoadPreferences(minimum_lane_width_m=3.0))
    assert not vehicle_dynamics.edge_passable({"width": "2.5"}, v)
    assert vehicle_dynamics.edge_passable({"width": "4.0"}, v)


# ----------------------------------------------------------------------
# Routing-level: heavy vs nimble on the same graph
# ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def road_profiles() -> RoadProfiles:
    return ConfigManager().load("config/road_profiles.yaml", RoadProfiles)


@pytest.fixture(scope="module")
def response_profiles() -> dict[str, ServiceResponseProfiles]:
    cfg = ConfigManager()
    return {
        s: cfg.load(f"response_levels/{s}.yaml", ServiceResponseProfiles)
        for s in ("police", "ambulance", "fire_rescue")
    }


def _two_node_graph(length_m: float = 1500, highway: str = "primary") -> nx.MultiDiGraph:
    g: nx.MultiDiGraph = nx.MultiDiGraph()
    g.add_node(0, x=-1.090, y=53.955)
    g.add_node(1, x=-1.080, y=53.955)
    g.add_edge(0, 1, length=length_m, highway=highway)
    g.add_edge(1, 0, length=length_m, highway=highway)
    return g


def test_fire_pump_slower_than_response_car_on_same_route(
    road_profiles: RoadProfiles,
    response_profiles: dict[str, ServiceResponseProfiles],
) -> None:
    graph = _two_node_graph(length_m=1500, highway="primary")
    engine = NetworkxRoutingEngine(
        graph=graph,
        road_profiles=road_profiles,
        response_profiles=response_profiles,
    )
    car = _vehicle(
        service=Service.POLICE,
        max_kmh=250, cruise_kmh=180, accel=4.8, decel=11, turning=0.93, mass_t=1.69,
    )
    pump = _vehicle(
        service=Service.FIRE_RESCUE,
        max_kmh=100, cruise_kmh=85, accel=1.16, decel=6.2, turning=0.60, mass_t=14.5,
    )
    origin = LatLon(lat=53.955, lon=-1.090)
    dest = LatLon(lat=53.955, lon=-1.080)

    car_route = engine.route(origin, dest, car, ResponseLevel.EMERGENCY)
    pump_route = engine.route(origin, dest, pump, ResponseLevel.EMERGENCY)
    assert pump_route.total_duration > car_route.total_duration


def test_critical_response_beats_emergency_for_capable_vehicle(
    road_profiles: RoadProfiles,
    response_profiles: dict[str, ServiceResponseProfiles],
) -> None:
    graph = _two_node_graph(length_m=3000, highway="motorway")
    engine = NetworkxRoutingEngine(
        graph=graph,
        road_profiles=road_profiles,
        response_profiles=response_profiles,
    )
    car = _vehicle(
        service=Service.POLICE,
        max_kmh=250, cruise_kmh=140, accel=4.8, decel=11, turning=0.93,
    )
    origin = LatLon(lat=53.955, lon=-1.090)
    dest = LatLon(lat=53.955, lon=-1.080)

    emergency = engine.route(origin, dest, car, ResponseLevel.EMERGENCY)
    critical = engine.route(origin, dest, car, ResponseLevel.CRITICAL)
    # Critical unlocks the vehicle's full 250 km/h cap, so should at least
    # match emergency and usually be faster.
    assert critical.total_duration <= emergency.total_duration
