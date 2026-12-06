"""In-process routing over a NetworkX ``MultiDiGraph`` of OSM-shaped edges.

Design notes:

- Edge weight is travel-time in seconds. ``shortest_path`` by that weight
  yields the fastest route for a given vehicle/response combination.
- Speeds are chosen per edge with a layered rule (roadmap §3.5):
  explicit ``maxspeed`` tag → highway-class baseline → vehicle max → response
  multiplier. The minimum of those bounds governs achievable speed.
- Vehicle-aware edge filtering drops edges the vehicle physically can't use
  (height/weight), honouring ``road_preferences`` on the profile.
- The engine is backend-agnostic from the caller's view: it conforms to
  :class:`RoutingEngine`.

The graph shape expected matches OSMnx ``graph_from_place`` output:

- Nodes carry ``x`` (lon) and ``y`` (lat) float attributes.
- Edges carry at least ``length`` (metres) and ``highway`` (str or list).
  Optional: ``maxspeed`` (str, list, or number), ``geometry`` (shapely
  LineString), ``maxweight``/``maxheight`` (tagged limits in tonnes/metres).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise
from typing import Any, cast

import networkx as nx

from ...core.enums import ResponseLevel
from ...core.models import (
    LatLon,
    Route,
    RouteSegment,
    ServiceResponseProfiles,
    SnappedPoint,
    VehicleProfile,
)
from ...core.models.road_profile import RoadProfiles
from ...core.services.routing import RoutingError
from . import vehicle_dynamics


@dataclass
class NetworkxRoutingEngine:
    """Routing engine backed by a loaded NetworkX multigraph."""

    graph: nx.MultiDiGraph
    road_profiles: RoadProfiles
    response_profiles: dict[str, ServiceResponseProfiles]
    spatial_index: Any | None = None  # rtree.index.Index populated at load time
    urban_bbox: tuple[float, float, float, float] | None = None  # (west, south, east, north)
    # Phase 11: dynamic edge effects (traffic, weather, closures). Optional so
    # the engine still works without them wired.
    edge_modifiers: Any | None = None
    traffic: Any | None = None  # TrafficService with multiplier(highway_class)
    weather: Any | None = None  # WeatherService with .speed_multiplier

    # ------------------------------------------------------------------
    # RoutingEngine surface
    # ------------------------------------------------------------------

    def snap_to_road(self, point: LatLon) -> SnappedPoint:
        best_edge: tuple[int, int, int] | None = None
        best_dist_m = math.inf
        best_offset = 0.0

        for u, v, k, data in self.graph.edges(keys=True, data=True):
            geom = _edge_latlons(self.graph, u, v, data)
            d_m, offset = _nearest_point_on_polyline(point, geom)
            if d_m < best_dist_m:
                best_dist_m = d_m
                best_edge = (int(u), int(v), int(k))
                best_offset = offset

        if best_edge is None:
            raise RoutingError("Graph contains no edges")
        return SnappedPoint(location=point, edge_key=best_edge, offset_along_edge_m=best_offset)

    def route(
        self,
        origin: LatLon,
        destination: LatLon,
        vehicle_profile: VehicleProfile,
        response_level: ResponseLevel,
    ) -> Route:
        origin_snap = self.snap_to_road(origin)
        dest_snap = self.snap_to_road(destination)
        _u0, v0, _ = origin_snap.edge_key
        u1, _v1, _ = dest_snap.edge_key

        response = self.response_profiles[str(vehicle_profile.service)].profile(response_level)

        # Per-vehicle junction penalty — low turning_factor vehicles and
        # trucks that take longer to recover speed carry a higher cost per
        # node in the shortest-path search.
        per_junction_penalty = vehicle_dynamics.junction_penalty_s(
            self.road_profiles.default_junction_penalty_s,
            vehicle_profile,
            response.junction_penalty_multiplier,
        )

        def weight(u: int, v: int, data: dict[str, Any]) -> float:
            edge_data = _best_edge(self.graph, u, v)
            if not vehicle_dynamics.edge_passable(edge_data, vehicle_profile):
                return math.inf
            key = _edge_key(self.graph, u, v)
            if self.edge_modifiers is not None and self.edge_modifiers.is_blocked(
                (u, v, key)
            ):
                return math.inf
            speed_mps = self._edge_speed_mps(
                edge_data, vehicle_profile, response.speed_multiplier, response_level
            )
            if self.edge_modifiers is not None:
                speed_mps *= self.edge_modifiers.effective_speed_multiplier(
                    (u, v, key)
                )
            if self.traffic is not None:
                speed_mps *= self.traffic.multiplier(_highway_str(edge_data))
            if self.weather is not None:
                speed_mps *= self.weather.speed_multiplier
            if speed_mps <= 0:
                return math.inf
            length_m = float(edge_data.get("length", 0.0))
            # Baking the junction penalty into the edge cost means the
            # shortest-path search actually prefers fewer-junction routes
            # for sluggish vehicles, not just computes a longer total time
            # afterwards.
            return length_m / speed_mps + per_junction_penalty

        try:
            node_path = nx.shortest_path(
                self.graph, source=v0, target=u1, weight=weight
            )
        except (nx.NetworkXNoPath, nx.NodeNotFound) as err:
            raise RoutingError(f"No route from {origin} to {destination}: {err}") from err

        segments: list[RouteSegment] = []
        for a, b in pairwise(node_path):
            edge_data = _best_edge(self.graph, int(a), int(b))
            key = _edge_key(self.graph, int(a), int(b))
            speed_mps = self._edge_speed_mps(
                edge_data, vehicle_profile, response.speed_multiplier, response_level
            )
            if self.edge_modifiers is not None:
                speed_mps *= self.edge_modifiers.effective_speed_multiplier(
                    (int(a), int(b), key)
                )
            if self.traffic is not None:
                speed_mps *= self.traffic.multiplier(_highway_str(edge_data))
            if self.weather is not None:
                speed_mps *= self.weather.speed_multiplier
            segments.append(
                RouteSegment(
                    edge_key=(int(a), int(b), key),
                    geometry=_edge_latlons(self.graph, int(a), int(b), edge_data),
                    distance_m=float(edge_data.get("length", 0.0)),
                    estimated_speed_mps=speed_mps,
                    highway=_highway_str(edge_data),
                )
            )

        return Route(
            segments=segments,
            origin=origin,
            destination=destination,
            junction_penalty_s=per_junction_penalty,
        )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _edge_speed_mps(
        self,
        edge_data: dict[str, Any],
        vehicle: VehicleProfile,
        response_multiplier: float,
        response_level: ResponseLevel,
    ) -> float:
        highway = _highway_str(edge_data)
        explicit = _parse_maxspeed_kmh(edge_data.get("maxspeed"))
        baseline_kmh = (
            explicit if explicit is not None
            else self.road_profiles.speed_kmh(highway, urban=self._edge_is_urban(edge_data))
        )
        return vehicle_dynamics.effective_edge_speed_mps(
            road_speed_kmh=baseline_kmh,
            vehicle=vehicle,
            response_speed_multiplier=response_multiplier,
            response_level=response_level,
        )

    def _edge_is_urban(self, edge_data: dict[str, Any]) -> bool:
        if self.urban_bbox is None:
            return False
        geom = edge_data.get("geometry")
        if geom is None:
            return False
        try:
            minx, miny, maxx, maxy = geom.bounds  # shapely LineString
        except AttributeError:
            return False
        west, south, east, north = self.urban_bbox
        return not (maxx < west or minx > east or maxy < south or miny > north)


# ----------------------------------------------------------------------
# Edge helpers (top-level so they are trivially unit-testable)
# ----------------------------------------------------------------------


def _highway_str(edge_data: dict[str, Any]) -> str:
    hw = edge_data.get("highway")
    if isinstance(hw, list):
        return str(hw[0]) if hw else "unclassified"
    return str(hw) if hw else "unclassified"


def _parse_maxspeed_kmh(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, list):
        parsed = [_parse_maxspeed_kmh(v) for v in value]
        parsed_num = [p for p in parsed if p is not None]
        return min(parsed_num) if parsed_num else None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().lower()
    if text in {"", "none", "signals", "variable"}:
        return None
    if text.endswith("mph"):
        try:
            return float(text.removesuffix("mph").strip()) * 1.609344
        except ValueError:
            return None
    try:
        return float(text.removesuffix("kmh").removesuffix("km/h").strip())
    except ValueError:
        return None


def _best_edge(graph: nx.MultiDiGraph, u: int, v: int) -> dict[str, Any]:
    """Return the edge dict with the shortest length between u and v."""
    edges = cast(dict[int, dict[str, Any]], graph.get_edge_data(u, v) or {})
    if not edges:
        raise RoutingError(f"No edge between {u} and {v}")
    return min(edges.values(), key=lambda d: float(d.get("length", math.inf)))


def _edge_key(graph: nx.MultiDiGraph, u: int, v: int) -> int:
    edges = cast(dict[int, dict[str, Any]], graph.get_edge_data(u, v) or {})
    best_k = 0
    best_len = math.inf
    for k, d in edges.items():
        length = float(d.get("length", math.inf))
        if length < best_len:
            best_len = length
            best_k = int(k)
    return best_k


def _edge_latlons(
    graph: nx.MultiDiGraph, u: int, v: int, edge_data: dict[str, Any]
) -> list[LatLon]:
    geom = edge_data.get("geometry")
    if geom is not None:
        try:
            return [LatLon(lat=float(y), lon=float(x)) for x, y in geom.coords]
        except AttributeError:
            pass
    u_node = graph.nodes[u]
    v_node = graph.nodes[v]
    return [
        LatLon(lat=float(u_node["y"]), lon=float(u_node["x"])),
        LatLon(lat=float(v_node["y"]), lon=float(v_node["x"])),
    ]


def _nearest_point_on_polyline(point: LatLon, geom: list[LatLon]) -> tuple[float, float]:
    """Return (distance_m, arc_length_offset_m) to the nearest point on ``geom``."""
    best_d = math.inf
    best_off = 0.0
    cumulative = 0.0
    for a, b in pairwise(geom):
        d, local_off = _point_segment_distance_m(point, a, b)
        if d < best_d:
            best_d = d
            best_off = cumulative + local_off
        cumulative += _haversine_m(a, b)
    return best_d, best_off


def _point_segment_distance_m(p: LatLon, a: LatLon, b: LatLon) -> tuple[float, float]:
    ax, ay = _project(a)
    bx, by = _project(b)
    px, py = _project(p)
    dx = bx - ax
    dy = by - ay
    seg_len2 = dx * dx + dy * dy
    if seg_len2 == 0:
        return math.hypot(px - ax, py - ay), 0.0
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len2))
    cx = ax + t * dx
    cy = ay + t * dy
    return math.hypot(px - cx, py - cy), t * math.sqrt(seg_len2)


_EARTH_RADIUS_M = 6_371_000.0


def _project(point: LatLon) -> tuple[float, float]:
    """Equirectangular projection around the equator — accurate enough for
    nearest-edge snapping at the scales Bluewatch operates at."""
    lat_rad = math.radians(point.lat)
    x = math.radians(point.lon) * _EARTH_RADIUS_M * math.cos(lat_rad)
    y = math.radians(point.lat) * _EARTH_RADIUS_M
    return x, y


def _haversine_m(a: LatLon, b: LatLon) -> float:
    phi1 = math.radians(a.lat)
    phi2 = math.radians(b.lat)
    dphi = math.radians(b.lat - a.lat)
    dlam = math.radians(b.lon - a.lon)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * _EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))
