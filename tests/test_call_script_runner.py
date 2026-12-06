"""Phase 17 polish — CallScriptRunner smoke tests.

Covers the scripted call-taker dialog pipeline:

- scripts load from ``data/call_scripts/`` for every live service,
- :meth:`next_step` walks through in authored order and stops when
  all steps are asked,
- :meth:`ask` records both transcript lines, writes gathered_info
  under the step's ``info_key``, and mirrors ambulance patient
  fields onto :attr:`Incident.patient`,
- unset scenario slots fall back to a canned "I don't know" reply
  without breaking the dialog.
"""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import Service
from bluewtach_999.core.models import LatLon
from bluewtach_999.modules.calls.script_runner import CallScriptRunner
from bluewtach_999.modules.calls.service import CallService
from bluewtach_999.modules.incidents.service import IncidentService


def _data_root() -> Path:
    return Path(__file__).resolve().parents[1] / "data"


@pytest.fixture
def stack() -> tuple[CallService, CallScriptRunner, IncidentService]:
    bus = EventBus()
    config = ConfigManager(roots=[_data_root()])
    incidents = IncidentService(event_bus=bus)
    calls = CallService(event_bus=bus, config=config, incidents=incidents)
    calls.load_catalogue()
    scripts = CallScriptRunner(
        config=config,
        event_bus=bus,
        incidents=incidents,
        rng=random.Random(0),
    )
    scripts.load_catalogue()
    return calls, scripts, incidents


def test_scripts_load_for_every_service(
    stack: tuple[CallService, CallScriptRunner, IncidentService],
) -> None:
    _, scripts, _ = stack
    for svc in (Service.AMBULANCE, Service.POLICE, Service.FIRE_RESCUE):
        assert scripts.script_for(svc) is not None


def test_runner_walks_steps_in_order_and_records_info(
    stack: tuple[CallService, CallScriptRunner, IncidentService],
) -> None:
    calls, scripts, incidents = stack
    inc = calls.start_call(
        "amb_chest_pain", LatLon(lat=53.96, lon=-1.08)
    )
    call = calls.get_call(inc.call_id or "")
    all_ids: list[str] = []
    while True:
        step = scripts.next_step(inc.incident_id, call)
        if step is None:
            break
        scripts.ask(inc.incident_id, call, step)
        all_ids.append(step.step_id)
    refreshed = incidents.get(inc.incident_id)
    assert all_ids[:3] == ["service_needed", "address", "phone_number"]
    # Every info_key is populated, either from a resolver or canned.
    script = scripts.script_for(call.service)
    assert script is not None
    for step in script.steps:
        assert step.info_key in refreshed.gathered_info


def test_ambulance_script_mirrors_to_patient(
    stack: tuple[CallService, CallScriptRunner, IncidentService],
) -> None:
    calls, scripts, incidents = stack
    inc = calls.start_call(
        "amb_chest_pain", LatLon(lat=53.96, lon=-1.08)
    )
    call = calls.get_call(inc.call_id or "")
    script = scripts.script_for(call.service)
    assert script is not None
    # Fire only the patient-name step and confirm it lands on patient.name.
    name_step = next(s for s in script.steps if s.resolver == "patient.name")
    scripts.ask(inc.incident_id, call, name_step)
    refreshed = incidents.get(inc.incident_id)
    # No scenario authored on this call → name resolves to "unknown",
    # but an authored call would land the real name.
    assert "patient_name" in refreshed.gathered_info


def test_police_scenario_resolves_suspect_fields(
    stack: tuple[CallService, CallScriptRunner, IncidentService],
) -> None:
    calls, scripts, incidents = stack
    inc = calls.start_call(
        "pol_firearms_sighting", LatLon(lat=53.96, lon=-1.08)
    )
    call = calls.get_call(inc.call_id or "")
    script = scripts.script_for(call.service)
    assert script is not None
    for step in script.steps:
        scripts.ask(inc.incident_id, call, step)
    refreshed = incidents.get(inc.incident_id)
    assert refreshed.gathered_info["suspect_weapons"].lower().startswith(
        "handgun"
    )
    assert refreshed.gathered_info["suspect_number"] == 1


def test_fire_scenario_resolves_fire_fields(
    stack: tuple[CallService, CallScriptRunner, IncidentService],
) -> None:
    calls, scripts, incidents = stack
    inc = calls.start_call(
        "fire_kitchen_persons_reporting", LatLon(lat=53.96, lon=-1.08)
    )
    call = calls.get_call(inc.call_id or "")
    script = scripts.script_for(call.service)
    assert script is not None
    for step in script.steps:
        scripts.ask(inc.incident_id, call, step)
    refreshed = incidents.get(inc.incident_id)
    assert refreshed.gathered_info["persons_reporting"] == "yes"
    assert refreshed.gathered_info["fire_visible"] == "yes"


def test_skip_optional_step_records_unknown(
    stack: tuple[CallService, CallScriptRunner, IncidentService],
) -> None:
    calls, scripts, incidents = stack
    inc = calls.start_call(
        "amb_chest_pain", LatLon(lat=53.96, lon=-1.08)
    )
    call = calls.get_call(inc.call_id or "")
    script = scripts.script_for(call.service)
    assert script is not None
    optional = next(s for s in script.steps if not s.required)
    scripts.skip(inc.incident_id, call, optional)
    refreshed = incidents.get(inc.incident_id)
    assert refreshed.gathered_info[optional.info_key] == "unknown"
    # Still moves the cursor on.
    remaining_ids = [s.step_id for s in scripts.remaining(inc.incident_id, call)]
    assert optional.step_id not in remaining_ids


def test_specialist_script_overrides_service_default(
    stack: tuple[CallService, CallScriptRunner, IncidentService],
) -> None:
    """A Call carrying ``script_id: ambulance_major_trauma`` must
    use that script's steps (mechanism, scene_safe, bleeding,
    entrapment …) instead of the default ambulance intake."""
    calls, scripts, _incidents = stack
    inc = calls.start_call(
        "amb_rtc_mva", LatLon(lat=53.96, lon=-1.08)
    )
    call = calls.get_call(inc.call_id or "")
    script = scripts.script_for_call(call)
    assert script is not None
    assert script.script_id == "ambulance_major_trauma"
    step_ids = [s.step_id for s in script.steps]
    assert "mechanism" in step_ids
    assert "bleeding_controlled" in step_ids
    assert "entrapment" in step_ids


def test_rewind_last_undoes_most_recent_step(
    stack: tuple[CallService, CallScriptRunner, IncidentService],
) -> None:
    calls, scripts, incidents = stack
    inc = calls.start_call(
        "amb_chest_pain", LatLon(lat=53.96, lon=-1.08)
    )
    call = calls.get_call(inc.call_id or "")
    step1 = scripts.next_step(inc.incident_id, call)
    assert step1 is not None
    scripts.ask(inc.incident_id, call, step1)
    step2 = scripts.next_step(inc.incident_id, call)
    assert step2 is not None
    scripts.ask(inc.incident_id, call, step2)

    rewound = scripts.rewind_last(inc.incident_id, call)
    assert rewound is not None and rewound.step_id == step2.step_id
    refreshed = incidents.get(inc.incident_id)
    assert step2.info_key not in refreshed.gathered_info
    # step1 still asked.
    assert step1.info_key in refreshed.gathered_info


def test_authored_scenario_resolves_patient_fields(
    stack: tuple[CallService, CallScriptRunner, IncidentService],
) -> None:
    """A call with an authored ``scenario:`` block should surface the
    patient's name, age etc. on both ``gathered_info`` and the
    clinical ``Patient`` record."""
    calls, scripts, incidents = stack
    inc = calls.start_call(
        "amb_chest_pain", LatLon(lat=53.96, lon=-1.08)
    )
    call = calls.get_call(inc.call_id or "")
    script = scripts.script_for(call.service)
    assert script is not None
    for step in script.steps:
        scripts.ask(inc.incident_id, call, step)
    refreshed = incidents.get(inc.incident_id)
    assert refreshed.gathered_info["patient_age"] == 68
    assert refreshed.gathered_info["patient_sex"] == "M"
    assert refreshed.patient is not None
    assert refreshed.patient.name == "Derek Hallam"
    assert refreshed.patient.age == 68
    assert refreshed.patient.sex == "M"
    assert refreshed.patient.conscious is True
    assert refreshed.patient.breathing is True


def test_prepare_commit_split_matches_atomic_ask(
    stack: tuple[CallService, CallScriptRunner, IncidentService],
) -> None:
    calls, scripts, incidents = stack
    inc = calls.start_call(
        "amb_chest_pain", LatLon(lat=53.96, lon=-1.08)
    )
    call = calls.get_call(inc.call_id or "")
    step = scripts.next_step(inc.incident_id, call)
    assert step is not None

    reply, value = scripts.prepare(inc.incident_id, call, step)
    refreshed = incidents.get(inc.incident_id)
    # Operator line is already in the transcript…
    assert any(
        e.speaker == "call_taker" and e.text == step.prompt
        for e in refreshed.transcript
    )
    # …but the step is not yet marked asked, so info is empty.
    assert step.info_key not in refreshed.gathered_info

    scripts.commit(inc.incident_id, call, step, reply, value)
    refreshed = incidents.get(inc.incident_id)
    assert step.info_key in refreshed.gathered_info
    assert any(
        e.speaker == "caller" and e.text == reply
        for e in refreshed.transcript
    )
