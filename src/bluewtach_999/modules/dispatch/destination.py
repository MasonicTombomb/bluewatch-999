"""DestinationService — pick a hospital or custody facility (Phase 12).

Combines the specialist-pathway rules with live capacity and
great-circle distance. The scorer prefers:

1. Facilities with the pathway's ``required_facility`` type.
2. Among those, lowest straight-line distance.
3. Facilities above 80 % occupancy carry a time-penalty equivalent
   to an extra 5 km of travel.
4. When no specialist option survives, the picker falls back to
   the pathway's ``fallback_facility`` with the reason captured.

The picker works on straight-line distance only — the engine
re-routes exactly when ``DispatchService.transport_to_hospital`` is
called. That's good enough for ranking and keeps the picker
independent of the routing engine.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from ...app.config_manager import ConfigManager
from ...app.logging_manager import get_logger
from ...core.enums import ArrestReason, FacilityType, PathwayFlag
from ...core.models import (
    LatLon,
    PathwayCatalogue,
    SpecialistPathway,
)

_log = get_logger(__name__)

_EARTH_RADIUS_M = 6_371_000.0


def _great_circle_m(a: LatLon, b: LatLon) -> float:
    phi1 = math.radians(a.lat)
    phi2 = math.radians(b.lat)
    dphi = math.radians(b.lat - a.lat)
    dlam = math.radians(b.lon - a.lon)
    h = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    )
    return 2 * _EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


@dataclass(frozen=True)
class DestinationOption:
    hospital_id: str | None
    custody_id: str | None
    facility_type: FacilityType
    distance_m: float
    occupancy: int
    capacity: int
    reason: str

    @property
    def is_specialist(self) -> bool:
        return self.facility_type not in {FacilityType.ED, FacilityType.CUSTODY_CELL}


@dataclass
class DestinationService:
    config: ConfigManager
    hospitals: Any  # HospitalService
    custody: Any  # CustodyService
    _pathways: PathwayCatalogue | None = None

    def load(self) -> None:
        catalogues = self.config.load_all("pathways", PathwayCatalogue)
        pathways: list[SpecialistPathway] = []
        for cat in catalogues:
            pathways.extend(cat.pathways)
        self._pathways = PathwayCatalogue(pathways=pathways)
        _log.info("pathway_catalogue_loaded", count=len(pathways))

    def pathway_for(self, flag: PathwayFlag) -> SpecialistPathway | None:
        if self._pathways is None:
            return None
        return self._pathways.pathway(flag)

    # ------------------------------------------------------------------
    # Hospital destinations
    # ------------------------------------------------------------------

    def rank_hospitals(
        self, from_point: LatLon, pathway_flag: PathwayFlag
    ) -> list[DestinationOption]:
        pathway = self.pathway_for(pathway_flag)
        if pathway is None:
            required = FacilityType.ED
            fallback = FacilityType.ED
            reason_specialist = "nearest ED (no pathway)"
        else:
            required = pathway.required_facility
            fallback = pathway.fallback_facility
            reason_specialist = f"nearest {required.value}"

        specialist: list[DestinationOption] = []
        for h in self.hospitals.all():
            facility = h.facility(required)
            if facility is None or facility.divert or facility.available == 0:
                continue
            distance = _great_circle_m(from_point, h.location.as_latlon())
            if facility.utilisation > 0.8:
                distance += 5_000.0  # busy-penalty equivalent
            specialist.append(
                DestinationOption(
                    hospital_id=h.hospital_id,
                    custody_id=None,
                    facility_type=required,
                    distance_m=distance,
                    occupancy=facility.occupancy,
                    capacity=facility.capacity,
                    reason=reason_specialist,
                )
            )
        specialist.sort(key=lambda o: o.distance_m)
        if specialist:
            return specialist

        fallback_options: list[DestinationOption] = []
        fallback_reason = f"fallback {fallback.value} — no {required.value} available"
        for h in self.hospitals.all():
            facility = h.facility(fallback)
            if facility is None or facility.divert or facility.available == 0:
                continue
            distance = _great_circle_m(from_point, h.location.as_latlon())
            fallback_options.append(
                DestinationOption(
                    hospital_id=h.hospital_id,
                    custody_id=None,
                    facility_type=fallback,
                    distance_m=distance,
                    occupancy=facility.occupancy,
                    capacity=facility.capacity,
                    reason=fallback_reason,
                )
            )
        fallback_options.sort(key=lambda o: o.distance_m)
        return fallback_options

    def select_hospital(
        self, from_point: LatLon, pathway_flag: PathwayFlag
    ) -> DestinationOption | None:
        options = self.rank_hospitals(from_point, pathway_flag)
        return options[0] if options else None

    # ------------------------------------------------------------------
    # Custody destinations
    # ------------------------------------------------------------------

    def rank_custody(
        self, from_point: LatLon, reason: ArrestReason, *, juvenile: bool = False
    ) -> list[DestinationOption]:
        suite_type = self.custody.suite_type_for_reason(reason)
        options: list[DestinationOption] = []
        for facility in self.custody.all():
            suite = facility.suite(suite_type)
            if suite is None or suite.available == 0:
                continue
            if juvenile and not suite.accepts_juvenile:
                continue
            if reason not in suite.accepts_reasons:
                continue
            distance = _great_circle_m(from_point, facility.location.as_latlon())
            options.append(
                DestinationOption(
                    hospital_id=None,
                    custody_id=facility.facility_id,
                    facility_type=suite_type,
                    distance_m=distance,
                    occupancy=suite.occupancy,
                    capacity=suite.capacity,
                    reason=f"nearest {suite_type.value}",
                )
            )
        if options:
            options.sort(key=lambda o: o.distance_m)
            return options
        # Fallback to any CUSTODY_CELL with space.
        for facility in self.custody.all():
            suite = facility.suite(FacilityType.CUSTODY_CELL)
            if suite is None or suite.available == 0:
                continue
            if juvenile and not suite.accepts_juvenile:
                continue
            distance = _great_circle_m(from_point, facility.location.as_latlon())
            options.append(
                DestinationOption(
                    hospital_id=None,
                    custody_id=facility.facility_id,
                    facility_type=FacilityType.CUSTODY_CELL,
                    distance_m=distance,
                    occupancy=suite.occupancy,
                    capacity=suite.capacity,
                    reason=f"fallback custody_cell — no {suite_type.value} available",
                )
            )
        options.sort(key=lambda o: o.distance_m)
        return options

    def select_custody(
        self, from_point: LatLon, reason: ArrestReason, *, juvenile: bool = False
    ) -> DestinationOption | None:
        options = self.rank_custody(from_point, reason, juvenile=juvenile)
        return options[0] if options else None
