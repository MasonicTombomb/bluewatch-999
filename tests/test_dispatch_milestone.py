"""Phase 3 milestone acceptance test.

Validates the roadmap's "first major milestone": a unit housed at a station
is assigned an incident, routes to it through the real York road network,
and reports arrival through the shared API.

Runs headlessly against the on-disk York graph cache (populated by any
prior ``uv run bluewtach-999`` or demo run). Skips cleanly when the cache
is absent so CI can decide whether to pre-seed it.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from bluewtach_999.app.application import Application
from bluewtach_999.core.enums import IncidentStatus, Service, UnitStatus
from bluewtach_999.core.events import (
    TOPIC_UNIT_POSITION,
    TOPIC_UNIT_STATUS_CHANGED,
    UnitStatusChanged,
    VehiclePosition,
)
from bluewtach_999.core.models import LatLon
from bluewtach_999.modules.gis.region_loader import graph_cache_path


@pytest.fixture
def app() -> Application:
    if not graph_cache_path("york").exists():
        pytest.skip(
            "York graph cache not present — run `uv run bluewtach-999` once "
            "to populate it before running this test."
        )
    return Application.bootstrap(region_id="york", allow_download=False)


def _distance_m(a: LatLon, b: LatLon) -> float:
    import math

    phi1 = math.radians(a.lat)
    phi2 = math.radians(b.lat)
    dphi = math.radians(b.lat - a.lat)
    dlam = math.radians(b.lon - a.lon)
    h = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    )
    return 2 * 6_371_000 * math.asin(min(1.0, math.sqrt(h)))


def test_dispatch_police_unit_reaches_scene(app: Application) -> None:
    """The whole loop: create incident, dispatch nearest police unit, advance
    the simulation clock, confirm the unit reaches the scene with the right
    status transitions."""
    status_events: list[UnitStatusChanged] = []
    position_events: list[VehiclePosition] = []
    app.event_bus.subscribe(TOPIC_UNIT_STATUS_CHANGED, status_events.append)
    app.event_bus.subscribe(TOPIC_UNIT_POSITION, position_events.append)

    # A location on a street in central York (near Clifford's Tower) — well
    # inside the drivable graph and far enough from Fulford Rd to matter.
    target = LatLon(lat=53.9582, lon=-1.0803)

    incident = app.incidents.create(
        Service.POLICE, target, "Milestone test — welfare check"
    )
    assigned_unit = app.dispatch.dispatch_nearest(incident.incident_id)

    assert assigned_unit is not None, "Expected a police unit to be dispatched"
    assert assigned_unit.status == UnitStatus.MOBILISING
    assert assigned_unit.current_route is not None
    assert assigned_unit.current_route.total_distance_m > 100

    # Advance the simulation enough that even a slow route completes.
    deadline = timedelta(minutes=20).total_seconds()
    for _ in range(int(deadline / 2)):
        app.simulation.tick_once(2.0)
        if assigned_unit.status == UnitStatus.ON_SCENE:
            break

    assert assigned_unit.status == UnitStatus.ON_SCENE

    # Status transitions visited each stage of the lifecycle at least once.
    seen_transitions = {(e.previous, e.current) for e in status_events if e.unit_id == assigned_unit.unit_id}
    assert (UnitStatus.AVAILABLE, UnitStatus.ASSIGNED) in seen_transitions
    assert (UnitStatus.ASSIGNED, UnitStatus.MOBILISING) in seen_transitions
    assert (UnitStatus.MOBILISING, UnitStatus.EN_ROUTE) in seen_transitions
    assert (UnitStatus.EN_ROUTE, UnitStatus.ON_SCENE) in seen_transitions

    # Plenty of intermediate positions emitted.
    assert sum(1 for e in position_events if e.unit_id == assigned_unit.unit_id) >= 5

    # Final location sits on the route endpoint (snapped to the road), which
    # for routing purposes is "at the scene". Allow 150m — a typical city
    # block — between raw incident coord and the snapped road node.
    final_location = assigned_unit.location
    assert _distance_m(final_location, target) < 150

    # And the incident now reflects the assignment.
    refreshed = app.incidents.get(incident.incident_id)
    assert assigned_unit.unit_id in refreshed.assigned_units
    assert refreshed.status == IncidentStatus.RESOURCED
