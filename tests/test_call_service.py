"""CallService end-to-end: start a call, run the dialogue, complete it."""

from __future__ import annotations

import random

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import IncidentStatus
from bluewtach_999.core.events import (
    TOPIC_CALL_ANSWERED,
    TOPIC_CALL_COMPLETED,
    TOPIC_CALL_STARTED,
)
from bluewtach_999.core.models import LatLon
from bluewtach_999.modules.calls.service import CallService
from bluewtach_999.modules.incidents.service import IncidentService


def _make_services() -> tuple[CallService, IncidentService, EventBus]:
    bus = EventBus()
    inc = IncidentService(event_bus=bus)
    cs = CallService(
        config=ConfigManager(),
        event_bus=bus,
        incidents=inc,
        rng=random.Random(42),  # deterministic
    )
    cs.load_catalogue()
    return cs, inc, bus


def test_catalogue_loads_known_calls() -> None:
    cs, _, _ = _make_services()
    ids = {c.call_id for c in cs.all_calls()}
    assert "pol_welfare_elderly" in ids
    assert "fire_kitchen_persons_reporting" in ids
    assert "amb_cardiac_arrest" in ids


def test_start_call_creates_incident_with_opening_line() -> None:
    cs, _incidents, bus = _make_services()
    seen = []
    bus.subscribe(TOPIC_CALL_STARTED, seen.append)

    loc = LatLon(lat=53.96, lon=-1.08)
    incident = cs.start_call("pol_welfare_elderly", loc)

    assert incident.call_id == "pol_welfare_elderly"
    assert incident.stage_id is not None
    # Transcript carries the caller's opening line.
    assert any("I'm worried" in e.text for e in incident.transcript if e.speaker == "caller")
    assert seen and seen[0].incident_id == incident.incident_id


def test_submit_answer_merges_info_and_emits_event() -> None:
    cs, _, bus = _make_services()
    answered = []
    bus.subscribe(TOPIC_CALL_ANSWERED, answered.append)

    loc = LatLon(lat=53.96, lon=-1.08)
    incident = cs.start_call("pol_welfare_elderly", loc)

    cs.submit_answer(incident.incident_id, "contact_attempted", 0)
    cs.submit_answer(incident.incident_id, "mobility", 0)  # medical_vulnerability: true

    assert incident.gathered_info.get("contact_attempted") is True
    assert incident.gathered_info.get("medical_vulnerability") is True
    # Priority escalates because mobility answer 0 carries P2 override.
    assert incident.priority == "P2"
    assert len(answered) == 2


def test_available_questions_shrinks_as_answered() -> None:
    cs, _, _ = _make_services()
    loc = LatLon(lat=53.96, lon=-1.08)
    incident = cs.start_call("pol_welfare_elderly", loc)

    before = len(cs.available_questions(incident.incident_id))
    cs.submit_answer(incident.incident_id, "contact_attempted", 0)
    after = len(cs.available_questions(incident.incident_id))
    assert after == before - 1


def test_complete_call_emits_event_and_keeps_incident_open() -> None:
    cs, incidents, bus = _make_services()
    completed = []
    bus.subscribe(TOPIC_CALL_COMPLETED, completed.append)

    loc = LatLon(lat=53.96, lon=-1.08)
    incident = cs.start_call("pol_welfare_elderly", loc)
    cs.submit_answer(incident.incident_id, "contact_attempted", 0)
    cs.complete_call(incident.incident_id)

    assert completed and completed[0].incident_id == incident.incident_id
    assert incidents.get(incident.incident_id).status == IncidentStatus.OPEN
