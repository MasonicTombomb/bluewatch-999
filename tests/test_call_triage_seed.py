"""Phase 12 — CallService.start_call triage hook.

An ambulance call whose text / tags match a shipped MPDS determinant
seeds the incident's patient with the determinant's provisional
condition + pathway flag, and records the triage code in
``gathered_info``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import PathwayFlag
from bluewtach_999.core.models import LatLon
from bluewtach_999.modules.calls.service import CallService
from bluewtach_999.modules.incidents.service import IncidentService
from bluewtach_999.modules.triage.service import TriageService


def _data_root() -> Path:
    return Path(__file__).resolve().parents[1] / "data"


@pytest.fixture
def calls() -> CallService:
    bus = EventBus()
    config = ConfigManager(roots=[_data_root()])
    triage = TriageService(config=config)
    triage.load()
    incidents = IncidentService(event_bus=bus)
    svc = CallService(config=config, event_bus=bus, incidents=incidents, triage=triage)
    svc.load_catalogue()
    return svc


def test_cardiac_arrest_call_seeds_patient(calls: CallService) -> None:
    incident = calls.start_call(
        "amb_cardiac_arrest", LatLon(lat=53.96, lon=-1.08)
    )
    assert incident.patient is not None
    assert incident.patient.pathway_flag in {
        PathwayFlag.NONE,
        PathwayFlag.STEMI,
        PathwayFlag.MAJOR_TRAUMA,
    }
    assert "triage_code" in incident.gathered_info


def test_stroke_call_tags_patient_with_stroke(calls: CallService) -> None:
    incident = calls.start_call(
        "amb_stroke", LatLon(lat=53.96, lon=-1.08)
    )
    assert incident.patient is not None
    assert incident.patient.pathway_flag == PathwayFlag.STROKE


def test_police_call_not_seeded(calls: CallService) -> None:
    """Triage is medical — a police call never gets a patient seed."""
    # Pick any police call id from the catalogue.
    call_id = next(
        c.call_id for c in calls.all_calls() if c.service.value == "police"
    )
    incident = calls.start_call(call_id, LatLon(lat=53.96, lon=-1.08))
    assert incident.patient is None
    assert "triage_code" not in incident.gathered_info
