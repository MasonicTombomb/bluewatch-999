"""Runtime route dataclasses (not YAML-loaded)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from .geo import LatLon


@dataclass(slots=True)
class RouteSegment:
    """One edge of a route.

    ``edge_key`` is the NetworkX multigraph key ``(u, v, k)``. ``geometry`` is a
    sequence of ``LatLon`` describing the segment's path for rendering and for
    arc-length interpolation.
    """

    edge_key: tuple[int, int, int]
    geometry: list[LatLon]
    distance_m: float
    estimated_speed_mps: float
    highway: str

    @property
    def duration(self) -> timedelta:
        if self.estimated_speed_mps <= 0:
            return timedelta(seconds=0)
        return timedelta(seconds=self.distance_m / self.estimated_speed_mps)


@dataclass(slots=True)
class Route:
    segments: list[RouteSegment] = field(default_factory=list)
    origin: LatLon | None = None
    destination: LatLon | None = None
    junction_penalty_s: float = 0.0

    @property
    def total_distance_m(self) -> float:
        return sum(seg.distance_m for seg in self.segments)

    @property
    def total_duration(self) -> timedelta:
        base = sum((seg.duration.total_seconds() for seg in self.segments), 0.0)
        # One penalty per internal junction (nodes between segments).
        penalty = self.junction_penalty_s * max(0, len(self.segments) - 1)
        return timedelta(seconds=base + penalty)

    def geometry(self) -> list[LatLon]:
        pts: list[LatLon] = []
        for seg in self.segments:
            if pts and seg.geometry and pts[-1] == seg.geometry[0]:
                pts.extend(seg.geometry[1:])
            else:
                pts.extend(seg.geometry)
        return pts
