"""Runtime Unit dataclass.

Units couple a ``VehicleProfile`` with location, status, crew and an optional
active ``Route``. They are mutable at runtime; persistence (Phase 13) will
serialise them via Pydantic later.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from ..enums import Service, UnitStatus
from .geo import LatLon
from .route import Route
from .vehicle import VehicleProfile


@dataclass
class Unit:
    unit_id: str
    service: Service
    vehicle_profile: VehicleProfile
    home_station: str

    location: LatLon
    status: UnitStatus = UnitStatus.AVAILABLE

    crew: dict[str, Any] = field(default_factory=dict)
    capabilities: list[str] = field(default_factory=list)

    current_route: Route | None = None
    route_progress_m: float = 0.0
    current_incident: str | None = None

    @property
    def remaining_eta(self) -> timedelta:
        if self.current_route is None:
            return timedelta(0)
        return _remaining_eta(self.current_route, self.route_progress_m)

    @property
    def unavailability_reason(self) -> str | None:
        """Why the unit is not currently dispatchable, or ``None``.

        Phase 7: crew-gating only. A unit whose vehicle declares a
        ``crew_requirements.minimum`` map but whose runtime ``crew``
        dict doesn't cover it returns the first missing role. Future
        phases can extend this with fuel, maintenance and shift reasons.
        """
        minimum = self.vehicle_profile.crew_requirements.minimum
        if not minimum:
            return None
        missing: list[str] = []
        for role, needed in minimum.items():
            have = int(self.crew.get(role, 0) or 0)
            if have < needed:
                missing.append(f"{role} {have}/{needed}")
        if not missing:
            return None
        return "short: " + ", ".join(missing)

    @property
    def effective_status(self) -> UnitStatus:
        """``AVAILABLE`` only when the crew gate is satisfied.

        A unit shown as ``AVAILABLE`` on the status board but short
        on crew is reported as ``UNAVAILABLE`` to dispatch — callers
        inspect :attr:`unavailability_reason` to learn why.
        """
        if self.status == UnitStatus.AVAILABLE and self.unavailability_reason:
            return UnitStatus.UNAVAILABLE
        return self.status


def _remaining_eta(route: Route, progress_m: float) -> timedelta:
    """Return the ETA from ``progress_m`` along ``route`` to the end."""
    remaining_s = 0.0
    traversed = 0.0
    for segment in route.segments:
        seg_len = segment.distance_m
        seg_end = traversed + seg_len
        if seg_end <= progress_m:
            traversed = seg_end
            continue
        start_in_seg = max(0.0, progress_m - traversed)
        length_in_seg = seg_len - start_in_seg
        if segment.estimated_speed_mps > 0:
            remaining_s += length_in_seg / segment.estimated_speed_mps
        traversed = seg_end
    return timedelta(seconds=remaining_s)
