"""Vehicle dynamics — how a VehicleProfile shapes routing and movement.

The GPS/routing layer asks three questions, one per scope:

1. *Per edge — can this vehicle physically use it?* Height, weight, surface
   type and lane width are all relevant. See :func:`edge_passable`.
2. *Per edge — how fast can it realistically travel over it?* The layered
   minimum of road speed, response-mode allowance and the vehicle's own
   cruise capability (only ``CRITICAL`` response unlocks the top speed).
   See :func:`effective_edge_speed_mps`.
3. *Per junction — how much time does it lose cornering and recovering?*
   A function of ``turning_factor``, acceleration and deceleration.
   See :func:`junction_penalty_s`.

All three functions are pure. The routing engine uses them when weighting
edges; the movement integrator uses the same speed function so the simulated
journey matches the planned ETA.
"""

from __future__ import annotations

from typing import Any

from ...core.enums import ResponseLevel
from ...core.models import VehicleProfile

_UNPAVED_SURFACES = frozenset({
    "unpaved",
    "gravel",
    "dirt",
    "earth",
    "grass",
    "ground",
    "sand",
    "mud",
    "fine_gravel",
    "pebblestone",
    "compacted",
})


# Fallback cruise/max ratio for vehicles that leave cruise_speed_kmh blank.
_DEFAULT_CRUISE_RATIO = 0.85


def vehicle_speed_cap_kmh(vehicle: VehicleProfile, response: ResponseLevel) -> float:
    """Top speed this vehicle will actually drive at under ``response``.

    Only ``CRITICAL`` unlocks the manufacturer top speed; every other level
    caps to the sustained cruise speed. This matches real emergency-driving
    policy — officers may hit higher transient speeds in a pursuit but
    routing/dispatch plans around sustained progress.
    """
    max_kmh = vehicle.performance.maximum_speed_kmh
    if response is ResponseLevel.CRITICAL:
        return max_kmh
    cruise = vehicle.performance.cruise_speed_kmh
    return cruise if cruise is not None else max_kmh * _DEFAULT_CRUISE_RATIO


def effective_edge_speed_mps(
    road_speed_kmh: float,
    vehicle: VehicleProfile,
    response_speed_multiplier: float,
    response_level: ResponseLevel,
) -> float:
    """Achievable speed on a single edge, in m/s.

    The minimum of the road's speed allowance (already scaled by response
    multiplier) and the vehicle's realistic cap.
    """
    allowed_kmh = road_speed_kmh * response_speed_multiplier
    vehicle_kmh = vehicle_speed_cap_kmh(vehicle, response_level)
    return max(0.0, min(allowed_kmh, vehicle_kmh)) / 3.6


def junction_penalty_s(
    base_penalty_s: float,
    vehicle: VehicleProfile,
    response_junction_multiplier: float,
) -> float:
    """Time lost at a typical junction, in seconds.

    Three terms:

    - **Base** — the generic junction penalty, already scaled by response.
    - **Agility penalty** — low turning_factor vehicles (fire trucks,
      articulated ambulances) lose extra time per junction. A turning_factor
      of 1.0 keeps the base; 0.5 doubles it.
    - **Recovery** — approximate time to brake to cornering speed and
      re-accelerate afterwards, derived from the vehicle's acceleration
      and deceleration. Nimble high-powered vehicles recover almost for
      free; a 14-tonne pump loses several seconds per corner.
    """
    base = base_penalty_s * response_junction_multiplier
    turning = vehicle.performance.turning_factor
    agility_factor = max(0.0, 2.0 - turning)

    # Approximate cornering recovery. Treat the vehicle as decelerating from
    # its emergency-level cruise to (cruise * turning_factor), navigating
    # the corner, then re-accelerating. One half of the brake+accel time
    # ends up as "lost time" vs. straight-line travel.
    cruise_mps = vehicle_speed_cap_kmh(vehicle, ResponseLevel.EMERGENCY) / 3.6
    corner_mps = cruise_mps * turning
    speed_delta = cruise_mps - corner_mps
    accel_s = speed_delta / vehicle.performance.acceleration_mps2
    decel_s = speed_delta / vehicle.performance.deceleration_mps2
    recovery = 0.5 * (accel_s + decel_s)

    return base * agility_factor + recovery


def edge_passable(edge_data: dict[str, Any], vehicle: VehicleProfile) -> bool:
    """Return ``False`` if this edge is off-limits for ``vehicle``.

    Checks every road preference the vehicle declares against the matching
    OSM tag. Missing tags mean "no restriction", so a sparsely-tagged region
    stays navigable rather than becoming impassable to heavy vehicles.
    """
    prefs = vehicle.road_preferences

    if prefs.avoid_height_restricted_roads:
        max_h = _parse_float_tag(edge_data.get("maxheight"))
        if max_h is not None and max_h < vehicle.dimensions.height_m:
            return False

    if prefs.avoid_weight_restricted_roads:
        max_w = _parse_float_tag(edge_data.get("maxweight"))
        if max_w is not None and max_w < vehicle.mass.tonnes:
            return False

    if prefs.avoid_unpaved:
        surface = _first_value(edge_data.get("surface"))
        if surface and str(surface).lower() in _UNPAVED_SURFACES:
            return False

    if prefs.minimum_lane_width_m is not None:
        width_m = _parse_float_tag(edge_data.get("width"))
        if width_m is not None and width_m < prefs.minimum_lane_width_m:
            return False

    return True


# ----------------------------------------------------------------------
# OSM tag helpers
# ----------------------------------------------------------------------


def _parse_float_tag(value: Any) -> float | None:
    """Parse a numeric OSM tag such as ``"3.5"`` or ``"3.5 m"``.

    A list of values takes the minimum (conservative for restrictions:
    the smallest clearance governs).
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, list):
        parsed = [_parse_float_tag(v) for v in value]
        parsed_num = [p for p in parsed if p is not None]
        return min(parsed_num) if parsed_num else None
    text = str(value).strip().split()[0]
    try:
        return float(text)
    except ValueError:
        return None


def _first_value(value: Any) -> Any:
    if isinstance(value, list):
        return value[0] if value else None
    return value
