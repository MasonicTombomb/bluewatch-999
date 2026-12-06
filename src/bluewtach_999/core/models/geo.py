"""Geographic primitives shared by GIS and vehicle modules."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LatLon:
    """WGS84 point. Latitude first to match common notation."""

    lat: float
    lon: float

    def as_tuple(self) -> tuple[float, float]:
        return (self.lat, self.lon)


@dataclass(frozen=True, slots=True)
class SnappedPoint:
    """A coordinate snapped to the nearest road segment.

    ``edge_key`` is the opaque ``(u, v, k)`` tuple used by NetworkX multigraphs,
    stored here as a plain tuple of ints so it survives serialization.
    """

    location: LatLon
    edge_key: tuple[int, int, int]
    offset_along_edge_m: float
