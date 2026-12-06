"""Phase 11 closure reroute integration test."""

from __future__ import annotations

import pytest

from bluewtach_999.app.application import Application
from bluewtach_999.core.enums import Service, UnitStatus
from bluewtach_999.core.models import LatLon
from bluewtach_999.modules.gis.region_loader import graph_cache_path


@pytest.fixture
def app() -> Application:
    if not graph_cache_path("york").exists():
        pytest.skip("York graph cache not present")
    return Application.bootstrap(region_id="york", allow_download=False)


def test_closing_an_edge_on_the_route_triggers_reroute(app: Application) -> None:
    target = LatLon(lat=53.9582, lon=-1.0803)
    incident = app.incidents.create(Service.POLICE, target, "closure test")
    unit = app.dispatch.dispatch_nearest(incident.incident_id)
    assert unit is not None and unit.current_route is not None

    original_segments = [s.edge_key for s in unit.current_route.segments]
    assert original_segments
    mid_segment = original_segments[len(original_segments) // 2]

    modifier = app.dispatch.close_road(mid_segment, reason="test_closure")

    assert unit.current_route is not None
    new_segments = [s.edge_key for s in unit.current_route.segments]
    # The newly-blocked edge must not appear on the reroute.
    assert mid_segment not in new_segments

    # Advance a short while — the route should still work.
    for _ in range(60):
        app.simulation.tick_once(2.0)
        if unit.status == UnitStatus.ON_SCENE:
            break

    # Reopen cleans up the modifier store.
    assert app.dispatch.reopen_road(modifier.modifier_id) is True
    assert app.edge_modifiers.is_blocked(mid_segment) is False
