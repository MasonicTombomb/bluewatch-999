"""Routing engine protocol.

Isolates the choice of routing backend (in-process NetworkX today; OSRM or
Valhalla tomorrow) behind a single surface. Modules outside ``modules.gis``
should only ever hold a ``RoutingEngine`` reference, never a concrete class.
"""

from __future__ import annotations

from typing import Protocol

from ..enums import ResponseLevel
from ..models.geo import LatLon, SnappedPoint
from ..models.route import Route
from ..models.vehicle import VehicleProfile


class RoutingError(Exception):
    """Raised when no route can be constructed between two points."""


class RoutingEngine(Protocol):
    def snap_to_road(self, point: LatLon) -> SnappedPoint: ...

    def route(
        self,
        origin: LatLon,
        destination: LatLon,
        vehicle_profile: VehicleProfile,
        response_level: ResponseLevel,
    ) -> Route: ...
