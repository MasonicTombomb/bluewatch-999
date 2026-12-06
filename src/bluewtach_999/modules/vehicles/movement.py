"""Vehicle position integrator.

Each simulation tick, ``advance_unit`` moves a ``Unit`` forward along its
active ``Route`` by ``achievable_speed * dt``. Position is linearly
interpolated along the current segment's geometry using cumulative arc length,
so vehicles follow the real road rather than teleporting.

Transitions:

- ``EN_ROUTE`` → ``ON_SCENE`` fires exactly once when progress reaches the
  route end. The service that owns dispatch should listen for the
  ``unit.status_changed`` event and clear ``current_route`` if it wants a
  different post-arrival behaviour (returning, at_hospital, …).

The integrator publishes a ``vehicle.position`` event on the bus for the
map window to render.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

from ...app.event_bus import EventBus
from ...core.enums import UnitStatus
from ...core.events import TOPIC_UNIT_POSITION, VehiclePosition
from ...core.models import LatLon, Route
from .units import UnitService


@dataclass
class MovementIntegrator:
    event_bus: EventBus
    unit_service: UnitService

    def advance_unit(self, unit_id: str, dt_s: float) -> None:
        unit = self.unit_service.get(unit_id)
        route = unit.current_route
        if route is None or unit.status not in {UnitStatus.MOBILISING, UnitStatus.EN_ROUTE}:
            return

        # First movement tick transitions out of MOBILISING so downstream
        # observers see the vehicle "roll" before it starts moving in earnest.
        if unit.status == UnitStatus.MOBILISING:
            self.unit_service.set_status(unit_id, UnitStatus.EN_ROUTE)

        total_length = route.total_distance_m
        progress = unit.route_progress_m
        speed_mps = _speed_at_progress(route, progress)
        new_progress = min(total_length, progress + speed_mps * dt_s)
        unit.route_progress_m = new_progress

        location, bearing = _position_along_route(route, new_progress)
        unit.location = location

        if new_progress >= total_length:
            self.unit_service.set_status(unit_id, UnitStatus.ON_SCENE)

        self.event_bus.publish(
            TOPIC_UNIT_POSITION,
            VehiclePosition(
                unit_id=unit_id,
                location=location,
                bearing_deg=bearing,
                speed_mps=speed_mps,
                remaining_eta=unit.remaining_eta,
            ),
        )


def _speed_at_progress(route: Route, progress_m: float) -> float:
    traversed = 0.0
    for segment in route.segments:
        end = traversed + segment.distance_m
        if progress_m <= end:
            return segment.estimated_speed_mps
        traversed = end
    return route.segments[-1].estimated_speed_mps if route.segments else 0.0


def _position_along_route(route: Route, progress_m: float) -> tuple[LatLon, float]:
    """Return the (location, bearing_deg) at ``progress_m`` along ``route``."""
    traversed = 0.0
    for segment in route.segments:
        seg_len = segment.distance_m
        if progress_m <= traversed + seg_len:
            local = progress_m - traversed
            return _point_along_polyline(segment.geometry, local)
        traversed += seg_len
    # Past the end: snap to the final geometry point.
    if route.segments:
        geom = route.segments[-1].geometry
        if len(geom) >= 2:
            return geom[-1], _bearing_deg(geom[-2], geom[-1])
        if geom:
            return geom[0], 0.0
    return LatLon(0.0, 0.0), 0.0


def _point_along_polyline(geometry: list[LatLon], offset_m: float) -> tuple[LatLon, float]:
    if len(geometry) < 2:
        if geometry:
            return geometry[0], 0.0
        return LatLon(0.0, 0.0), 0.0
    cumulative = 0.0
    for a, b in itertools.pairwise(geometry):
        d = _haversine_m(a, b)
        if cumulative + d >= offset_m:
            remainder = offset_m - cumulative
            t = remainder / d if d > 0 else 0.0
            lat = a.lat + (b.lat - a.lat) * t
            lon = a.lon + (b.lon - a.lon) * t
            return LatLon(lat=lat, lon=lon), _bearing_deg(a, b)
        cumulative += d
    last = geometry[-1]
    return last, _bearing_deg(geometry[-2], last)


_EARTH_RADIUS_M = 6_371_000.0


def _haversine_m(a: LatLon, b: LatLon) -> float:
    phi1 = math.radians(a.lat)
    phi2 = math.radians(b.lat)
    dphi = math.radians(b.lat - a.lat)
    dlam = math.radians(b.lon - a.lon)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * _EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def _bearing_deg(a: LatLon, b: LatLon) -> float:
    phi1 = math.radians(a.lat)
    phi2 = math.radians(b.lat)
    dlam = math.radians(b.lon - a.lon)
    y = math.sin(dlam) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlam)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
