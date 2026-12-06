"""Incident progression driver — stage advances when duration + trigger met."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.events import TOPIC_INCIDENT_ESCALATED
from bluewtach_999.core.models import LatLon
from bluewtach_999.modules.calls.service import CallService
from bluewtach_999.modules.incidents.progression import IncidentProgressionDriver
from bluewtach_999.modules.incidents.service import IncidentService


def _bootstrap() -> tuple[CallService, IncidentService, IncidentProgressionDriver, EventBus]:
    bus = EventBus()
    inc = IncidentService(event_bus=bus)
    cs = CallService(
        config=ConfigManager(), event_bus=bus, incidents=inc, rng=random.Random(1)
    )
    cs.load_catalogue()
    stages = {c.call_id: c.progression for c in cs.all_calls()}
    driver = IncidentProgressionDriver.from_call_catalogue(
        event_bus=bus, incidents=inc, calls=stages
    )
    return cs, inc, driver, bus


def test_stage_holds_until_duration_elapsed() -> None:
    cs, _inc, driver, _ = _bootstrap()
    # Fire RTC: stage initial (duration 180s) → extrication (trigger persons_trapped: 1).
    incident = cs.start_call("fire_rtc_dual_carriageway", LatLon(lat=53.96, lon=-1.08))
    cs.submit_answer(incident.incident_id, "casualties", 0)  # persons_trapped: 1

    before_stage = incident.stage_id
    driver.on_tick(1.0)
    assert incident.stage_id == before_stage  # duration not yet elapsed


def test_stage_advances_when_duration_met_and_trigger_satisfied() -> None:
    cs, _inc, driver, bus = _bootstrap()
    seen = []
    bus.subscribe(TOPIC_INCIDENT_ESCALATED, seen.append)

    incident = cs.start_call("fire_rtc_dual_carriageway", LatLon(lat=53.96, lon=-1.08))
    cs.submit_answer(incident.incident_id, "casualties", 0)  # persons_trapped: 1

    # Age the stage past its duration, then tick.
    incident.stage_started_at = datetime.now(UTC) - timedelta(seconds=200)
    driver.on_tick(1.0)

    assert incident.stage_id == "extrication"
    # Escalation record + priority upgrade applied.
    assert incident.priority == "P1"
    assert incident.additional_resources_required.get("heavy_rescue") == 1
    assert seen and seen[-1].stage_id == "extrication"


def test_stage_skipped_when_trigger_unmet() -> None:
    cs, _inc, driver, _bus = _bootstrap()
    # Fire RTC with no trapped casualties — extrication stage trigger fails.
    incident = cs.start_call("fire_rtc_dual_carriageway", LatLon(lat=53.96, lon=-1.08))
    cs.submit_answer(incident.incident_id, "casualties", 1)  # walking wounded only

    incident.stage_started_at = datetime.now(UTC) - timedelta(seconds=400)
    driver.on_tick(1.0)

    assert incident.stage_id == "initial"  # unchanged — trigger not met
    assert incident.priority != "P1"
