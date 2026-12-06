"""Routing engine tests against a synthetic 4-node grid.

The grid looks like this (coords are deliberately spaced so Haversine
distance is ~roughly realistic):

        1 ─────── 2
        │         │
        │         │
        0 ─────── 3

- Horizontal edges are ``residential`` (slower baseline).
- Vertical edges are ``primary`` (faster baseline).
- A long diagonal 0→2 is added as a ``track`` to test that highway class
  affects the cheapest-path selection.
"""

from __future__ import annotations

import math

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
from bluewtach_999.modules.gis.routing_networkx import (
    NetworkxRoutingEngine,
    _parse_maxspeed_kmh,
)


def _profile(category: str = "police_response_car") -> VehicleProfile:
    return VehicleProfile(
        vehicle_profile=category,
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


def _make_grid() -> nx.MultiDiGraph:
    g: nx.MultiDiGraph = nx.MultiDiGraph()
    nodes = {
        0: (-1.100, 53.950),
        1: (-1.100, 53.960),
        2: (-1.080, 53.960),
        3: (-1.080, 53.950),
    }
    for nid, (x, y) in nodes.items():
        g.add_node(nid, x=x, y=y)

    def _add(u: int, v: int, highway: str, length: float) -> None:
        for a, b in ((u, v), (v, u)):
            g.add_edge(a, b, length=length, highway=highway)

    _add(0, 1, "primary", 1200)
    _add(2, 3, "primary", 1200)
    _add(1, 2, "residential", 1500)
    _add(0, 3, "residential", 1500)
    _add(0, 2, "track", 2600)
    return g


@pytest.fixture(scope="module")
def road_profiles() -> RoadProfiles:
    cfg = ConfigManager()
    return cfg.load("config/road_profiles.yaml", RoadProfiles)


@pytest.fixture(scope="module")
def response_profiles() -> dict[str, ServiceResponseProfiles]:
    cfg = ConfigManager()
    out: dict[str, ServiceResponseProfiles] = {}
    for service in ("police", "ambulance", "fire_rescue"):
        out[service] = cfg.load(
            f"response_levels/{service}.yaml", ServiceResponseProfiles
        )
    return out


def test_parse_maxspeed_variants() -> None:
    assert _parse_maxspeed_kmh(None) is None
    assert _parse_maxspeed_kmh("50") == pytest.approx(50)
    assert _parse_maxspeed_kmh("30 mph") == pytest.approx(30 * 1.609344)
    assert _parse_maxspeed_kmh("30mph") == pytest.approx(30 * 1.609344)
    assert _parse_maxspeed_kmh(["20 mph", "30 mph"]) == pytest.approx(20 * 1.609344)
    assert _parse_maxspeed_kmh("signals") is None


def test_snap_to_road_finds_an_edge(
    road_profiles: RoadProfiles,
    response_profiles: dict[str, ServiceResponseProfiles],
) -> None:
    engine = NetworkxRoutingEngine(
        graph=_make_grid(),
        road_profiles=road_profiles,
        response_profiles=response_profiles,
    )
    snap = engine.snap_to_road(LatLon(lat=53.950, lon=-1.100))
    assert 0 in snap.edge_key[:2]


def test_fastest_route_prefers_primary(
    road_profiles: RoadProfiles,
    response_profiles: dict[str, ServiceResponseProfiles],
) -> None:
    engine = NetworkxRoutingEngine(
        graph=_make_grid(),
        road_profiles=road_profiles,
        response_profiles=response_profiles,
    )
    route = engine.route(
        origin=LatLon(lat=53.950, lon=-1.100),
        destination=LatLon(lat=53.960, lon=-1.080),
        vehicle_profile=_profile(),
        response_level=ResponseLevel.EMERGENCY,
    )
    # The route should traverse at least one edge and have monotonic ETA.
    assert len(route.segments) >= 1
    assert route.total_distance_m > 0
    assert route.total_duration.total_seconds() > 0
    # Primary should beat direct track despite shorter path, so first/last
    # segment class must not be 'track' for a reasonable origin/destination.
    highways = [seg.highway for seg in route.segments]
    assert "track" not in highways


def test_response_level_shortens_duration(
    road_profiles: RoadProfiles,
    response_profiles: dict[str, ServiceResponseProfiles],
) -> None:
    engine = NetworkxRoutingEngine(
        graph=_make_grid(),
        road_profiles=road_profiles,
        response_profiles=response_profiles,
    )
    origin = LatLon(lat=53.950, lon=-1.100)
    dest = LatLon(lat=53.960, lon=-1.080)
    routine = engine.route(origin, dest, _profile(), ResponseLevel.ROUTINE)
    emergency = engine.route(origin, dest, _profile(), ResponseLevel.EMERGENCY)
    assert emergency.total_duration < routine.total_duration


def test_route_duration_is_sum_of_segment_durations(
    road_profiles: RoadProfiles,
    response_profiles: dict[str, ServiceResponseProfiles],
) -> None:
    engine = NetworkxRoutingEngine(
        graph=_make_grid(),
        road_profiles=road_profiles,
        response_profiles=response_profiles,
    )
    route = engine.route(
        origin=LatLon(lat=53.950, lon=-1.100),
        destination=LatLon(lat=53.950, lon=-1.080),
        vehicle_profile=_profile(),
        response_level=ResponseLevel.EMERGENCY,
    )
    manual = sum(s.distance_m / s.estimated_speed_mps for s in route.segments)
    junctions = max(0, len(route.segments) - 1) * route.junction_penalty_s
    assert math.isclose(
        route.total_duration.total_seconds(), manual + junctions, rel_tol=1e-6
    )
