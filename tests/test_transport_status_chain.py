"""Phase 12 full transport status chain + occupancy test."""

from __future__ import annotations

from datetime import timedelta

import pytest

from bluewtach_999.app.application import Application
from bluewtach_999.core.enums import (
    ArrestReason,
    FacilityType,
    PathwayFlag,
    Service,
    UnitStatus,
)
from bluewtach_999.core.models import LatLon, Patient
from bluewtach_999.modules.gis.region_loader import graph_cache_path


@pytest.fixture
def app() -> Application:
    if not graph_cache_path("york").exists():
        pytest.skip(
            "York graph cache not present — run `uv run bluewtach-999` once "
            "to populate it before running this test."
        )
    return Application.bootstrap(region_id="york", allow_download=False)


def test_transport_to_hospital_walks_full_chain(app: Application) -> None:
    target = LatLon(lat=53.9582, lon=-1.0803)
    incident = app.incidents.create(Service.AMBULANCE, target, "STEMI")
    incident.patient = Patient(
        presenting_condition="Chest pain",
        pathway_flag=PathwayFlag.STEMI,
    )
    unit = app.dispatch.dispatch_nearest(incident.incident_id)
    assert unit is not None

    deadline = timedelta(minutes=20).total_seconds()
    for _ in range(int(deadline / 2)):
        app.simulation.tick_once(2.0)
        if unit.status == UnitStatus.ON_SCENE:
            break
    assert unit.status == UnitStatus.ON_SCENE

    before = app.hospitals.get("HOS-LDS-LGI").facility(FacilityType.PCI)
    assert before is not None
    before_occupancy = before.occupancy

    app.dispatch.transport_to_hospital(unit.unit_id)
    assert unit.status == UnitStatus.AVAILABLE

    # STEMI pathway should pick LGI's PCI.
    refreshed = app.incidents.get(incident.incident_id)
    assert refreshed.destination_hospital_id == "HOS-LDS-LGI"
    after = app.hospitals.get("HOS-LDS-LGI").facility(FacilityType.PCI)
    assert after is not None
    assert after.occupancy == before_occupancy + 1


def test_book_into_custody_chain(app: Application) -> None:
    target = LatLon(lat=53.9582, lon=-1.0803)
    incident = app.incidents.create(Service.POLICE, target, "Arrest")
    incident.arrest_reason = ArrestReason.STANDARD
    unit = app.dispatch.dispatch_nearest(incident.incident_id)
    assert unit is not None

    deadline = timedelta(minutes=20).total_seconds()
    for _ in range(int(deadline / 2)):
        app.simulation.tick_once(2.0)
        if unit.status == UnitStatus.ON_SCENE:
            break
    assert unit.status == UnitStatus.ON_SCENE

    app.dispatch.book_into_custody(unit.unit_id)
    assert unit.status == UnitStatus.AVAILABLE
    refreshed = app.incidents.get(incident.incident_id)
    assert refreshed.destination_custody_id == "CUS-YRK-FUL"
