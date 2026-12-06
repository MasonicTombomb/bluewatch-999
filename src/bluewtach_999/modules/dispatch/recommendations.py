"""Dispatch recommendation scoring (roadmap §5.4 / Phase 5).

Given an incident (service, location, optional service-code and priority
band) and a pool of available units, return a ranked list of
``DispatchRecommendation`` the UI renders as "Suggested dispatch".

Scoring factors (all 0..1 unless noted):

- ``capability_match`` — fraction of the code's
  ``capabilities_required`` the unit's vehicle profile covers, plus a
  bonus for each ``capabilities_preferred`` hit.
- ``category_match`` — 1.0 if the unit's vehicle category is listed in
  ``code.resources_for(priority).required``, 0.5 if listed only in
  ``preferred``, 0.0 otherwise.
- ``crew_ok`` — gate. False if a vehicle declares minimum crew and the
  unit's ``crew`` dict doesn't cover it. Full crew gating lands in
  Phase 7 but we respect it where data is present.
- ``eta_estimate`` — straight-line distance / vehicle max speed,
  cheap enough for large pools. The real ETA comes from GIS once the
  user actually assigns.

Final score: ``(capability_match + category_match) / (eta_s + 60)``
(gated by ``crew_ok``). Ties broken by cheapest annual_running cost,
then unit_id for determinism.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import timedelta

from ...core.enums import Priority
from ...core.models import LatLon, ServiceCode, Unit

_EARTH_RADIUS_M = 6_371_000.0


def _great_circle_m(a: LatLon, b: LatLon) -> float:
    phi1 = math.radians(a.lat)
    phi2 = math.radians(b.lat)
    dphi = math.radians(b.lat - a.lat)
    dlam = math.radians(b.lon - a.lon)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * _EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


@dataclass(frozen=True)
class DispatchRecommendation:
    unit: Unit
    estimated_eta: timedelta
    match_quality: float
    score: float
    reason: str


def _capability_match(unit: Unit, code: ServiceCode | None) -> float:
    if code is None:
        return 0.5  # neutral baseline when the incident has no code attached
    caps = set(unit.vehicle_profile.capabilities)
    required = list(code.capabilities_required)
    preferred = list(code.capabilities_preferred)
    if not required and not preferred:
        return 1.0
    hit_req = sum(1 for c in required if c in caps)
    hit_pref = sum(1 for c in preferred if c in caps)
    req_score = hit_req / len(required) if required else 1.0
    pref_bonus = 0.0 if not preferred else 0.25 * (hit_pref / len(preferred))
    return min(1.0, req_score * 0.75 + pref_bonus + (0.25 if not required else 0.0))


def _category_match(unit: Unit, code: ServiceCode | None, priority: Priority) -> float:
    if code is None:
        return 0.5
    bucket = code.resources_for(priority)
    category = unit.vehicle_profile.category
    if category in bucket.required:
        return 1.0
    if category in bucket.preferred:
        return 0.5
    return 0.0


def _crew_ok(unit: Unit) -> bool:
    """Phase 5: lenient. A unit is crewed if either (a) its vehicle
    has no ``minimum`` declared, (b) its runtime ``crew`` dict meets
    each listed role."""
    minimum = unit.vehicle_profile.crew_requirements.minimum
    if not minimum:
        return True
    return all(
        int(unit.crew.get(role, 0) or 0) >= needed
        for role, needed in minimum.items()
    )


def _eta_seconds(unit: Unit, incident_location: LatLon) -> float:
    """Straight-line ETA estimate. Real routing happens on assignment."""
    distance_m = _great_circle_m(unit.location, incident_location)
    max_kmh = unit.vehicle_profile.performance.maximum_speed_kmh
    # Assume realistic achieved average is 50% of top speed in a city.
    achieved_mps = max(1.0, (max_kmh / 3.6) * 0.5)
    return distance_m / achieved_mps


def _cost_tiebreak(unit: Unit) -> float:
    cost = unit.vehicle_profile.cost
    if cost is None or cost.annual_running_gbp is None:
        return math.inf
    return float(cost.annual_running_gbp)


def score_units(
    units: list[Unit],
    incident_location: LatLon,
    *,
    code: ServiceCode | None,
    priority: Priority,
) -> list[DispatchRecommendation]:
    """Return every unit scored, best first.

    Units failing the ``crew_ok`` gate are dropped. Units from the
    wrong service are *not* filtered here — the caller is responsible
    for passing the right pool.
    """
    scored: list[tuple[DispatchRecommendation, float]] = []
    for unit in units:
        if not _crew_ok(unit):
            continue
        cap = _capability_match(unit, code)
        cat = _category_match(unit, code, priority)
        eta_s = _eta_seconds(unit, incident_location)
        match_quality = (cap + cat) / 2.0
        score = (cap + cat) / (eta_s + 60.0)
        reason_parts = [f"ETA ~{int(eta_s)}s"]
        if code is not None:
            reason_parts.append(f"cap {cap:.2f}")
            reason_parts.append(f"cat {cat:.2f}")
        rec = DispatchRecommendation(
            unit=unit,
            estimated_eta=timedelta(seconds=eta_s),
            match_quality=match_quality,
            score=score,
            reason=", ".join(reason_parts),
        )
        scored.append((rec, score))
    scored.sort(
        key=lambda pair: (
            -pair[1],
            _cost_tiebreak(pair[0].unit),
            pair[0].unit.unit_id,
        )
    )
    return [rec for rec, _ in scored]
