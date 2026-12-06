"""CallScriptRunner — scripted call-taker dialog (Phase 17 polish).

The call-handling window drives this service one step at a time:

- :meth:`next_step` returns the next unasked step for an active
  incident (or ``None`` once everything is asked).
- :meth:`ask` records the operator's prompt on the transcript,
  resolves a realistic caller reply from the call's
  :class:`CallScenario` block plus caller-behaviour distortion, writes
  the resolved value into ``incident.gathered_info`` under the step's
  ``info_key``, and returns the reply the UI should render.

Scripts are loaded from ``data/call_scripts/<service>.yaml`` — one
per service. Steps whose resolver points at a scenario slot the
Call does not fill fall back to a canned "I don't know" style
reply so the dialog stays plausible.

The runner also updates ``incident.patient`` as the ambulance
script fills in patient_name / age / sex / conscious / breathing,
so the clinical pane and pre-alert draft stay accurate.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Protocol

from ...app.config_manager import ConfigManager
from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import CallerBehaviour, Service
from ...core.events import (
    TOPIC_CALL_ANSWERED,
    CallAnswered,
)
from ...core.models import (
    Call,
    CallScenario,
    CallScript,
    CallScriptStep,
    Incident,
    Patient,
    TranscriptEntry,
)
from ..incidents.service import IncidentService

_log = get_logger(__name__)


class _Rng(Protocol):
    def random(self) -> float: ...
    def randint(self, lo: int, hi: int) -> int: ...
    def choice(self, seq: Any) -> Any: ...


_SERVICE_NAMES = {
    Service.AMBULANCE: "ambulance",
    Service.POLICE: "police",
    Service.FIRE_RESCUE: "fire",
}


_DEFAULT_ADDRESSES = [
    "Micklegate, near the bar",
    "Coney Street, outside the bank",
    "Clifford Street",
    "Fossgate, by the river",
    "Blossom Street",
    "Monkgate, opposite the church",
]


@dataclass
class CallScriptRunner:
    config: ConfigManager
    event_bus: EventBus
    incidents: IncidentService
    rng: _Rng = field(default_factory=random.Random)
    _scripts: dict[Service, CallScript] = field(default_factory=dict)
    _by_id: dict[str, CallScript] = field(default_factory=dict)
    _asked: dict[str, set[str]] = field(default_factory=dict)
    # Ordered history of (step_id) per incident — lets ``rewind_last``
    # unwind in the right order even when steps were asked out of
    # order by a skip.
    _order: dict[str, list[str]] = field(default_factory=dict)

    # ------------------------------------------------------------------
    # Catalogue
    # ------------------------------------------------------------------

    def load_catalogue(self) -> None:
        for script in self.config.load_all("call_scripts", CallScript):
            # The first script per service becomes the service default.
            # Later ones with the same service are addressable by
            # their ``script_id`` for specialist overrides.
            self._scripts.setdefault(script.service, script)
            self._by_id[script.script_id] = script
        _log.info(
            "call_scripts_loaded",
            services=len(self._scripts),
            total=len(self._by_id),
        )

    def script_for(self, service: Service) -> CallScript | None:
        return self._scripts.get(service)

    def script_for_call(self, call: Call) -> CallScript | None:
        """Pick the script for a specific call — honours ``call.script_id``."""
        if call.script_id and call.script_id in self._by_id:
            return self._by_id[call.script_id]
        return self.script_for(call.service)

    # ------------------------------------------------------------------
    # Per-incident flow
    # ------------------------------------------------------------------

    def remaining(
        self, incident_id: str, call: Call
    ) -> list[CallScriptStep]:
        script = self.script_for_call(call)
        if script is None:
            return []
        asked = self._asked.setdefault(incident_id, set())
        return [s for s in script.steps if s.step_id not in asked]

    def next_step(
        self, incident_id: str, call: Call
    ) -> CallScriptStep | None:
        remaining = self.remaining(incident_id, call)
        return remaining[0] if remaining else None

    def reset(self, incident_id: str) -> None:
        self._asked.pop(incident_id, None)
        self._order.pop(incident_id, None)

    def skip(
        self, incident_id: str, call: Call, step: CallScriptStep
    ) -> None:
        """Mark a step as asked without dialoguing it.

        Writes ``unknown`` into the step's ``info_key`` and appends a
        single system line to the transcript so the dispatcher's
        audit trail shows the choice. Only valid on non-required
        steps — required steps must be asked.
        """
        if step.required:
            raise RuntimeError(
                f"step {step.step_id!r} is required, cannot skip"
            )
        asked = self._asked.setdefault(incident_id, set())
        if step.step_id in asked:
            return
        asked.add(step.step_id)
        self._order.setdefault(incident_id, []).append(step.step_id)
        incident = self.incidents.get(incident_id)
        incident.transcript.append(
            TranscriptEntry(
                speaker="system",
                text=f"Dispatcher skipped: {step.prompt}",
            )
        )
        incident.gathered_info[step.info_key] = "unknown"
        _log.info(
            "call_script_skipped",
            incident_id=incident_id,
            step=step.step_id,
        )

    def rewind_last(
        self, incident_id: str, call: Call
    ) -> CallScriptStep | None:
        """Un-ask the most recent step so the operator can re-ask it.

        Clears the step from ``asked`` and from the incident's
        ``gathered_info`` (and the mirrored Patient slot). The two
        transcript entries for the step are *not* stripped — they
        stay as audit history.
        """
        order = self._order.get(incident_id)
        if not order:
            return None
        last_id = order.pop()
        asked = self._asked.setdefault(incident_id, set())
        asked.discard(last_id)
        script = self.script_for_call(call)
        if script is None:
            return None
        step = next((s for s in script.steps if s.step_id == last_id), None)
        if step is None:
            return None
        incident = self.incidents.get(incident_id)
        incident.gathered_info.pop(step.info_key, None)
        self._clear_mirrored_patient(incident, step)
        incident.transcript.append(
            TranscriptEntry(
                speaker="system",
                text=f"Dispatcher rewinding: {step.prompt}",
            )
        )
        _log.info(
            "call_script_rewound",
            incident_id=incident_id,
            step=step.step_id,
        )
        return step

    def _clear_mirrored_patient(
        self, incident: Any, step: CallScriptStep
    ) -> None:
        if not step.resolver.startswith("patient."):
            return
        if incident.patient is None:
            return
        attr = step.resolver.split(".", 1)[1]
        patient = incident.patient
        if attr == "name":
            patient.name = None
        elif attr == "age":
            patient.age = None
        elif attr == "sex":
            patient.sex = None
        elif attr == "chief_complaint":
            patient.presenting_condition = ""
        elif attr == "conscious":
            patient.conscious = None
        elif attr == "breathing":
            patient.breathing = None

    def ask(
        self, incident_id: str, call: Call, step: CallScriptStep
    ) -> str:
        """Fire ``step`` end-to-end — for headless / test callers.

        The UI uses :meth:`prepare` + :meth:`commit` instead so the
        caller's reply can be delayed by a QTimer to mimic a real
        dialog's cadence.
        """
        reply, value = self.prepare(incident_id, call, step)
        self.commit(incident_id, call, step, reply, value)
        return reply

    def prepare(
        self, incident_id: str, call: Call, step: CallScriptStep
    ) -> tuple[str, Any]:
        """Append the operator's prompt line and resolve the caller's reply.

        Does NOT yet mark the step as asked, write gathered info, or
        fire the ``call.answered`` event — callers must follow up with
        :meth:`commit` once the reply should land in the transcript.
        """
        asked = self._asked.setdefault(incident_id, set())
        if step.step_id in asked:
            raise RuntimeError(
                f"step {step.step_id!r} already asked on {incident_id}"
            )
        incident = self.incidents.get(incident_id)
        value = self._resolve(call, step.resolver)
        reply = self._format_reply(step, value, call)
        reply = self._distort(reply, call.caller.behaviour)
        incident.transcript.append(
            TranscriptEntry(speaker="call_taker", text=step.prompt)
        )
        return reply, value

    def commit(
        self,
        incident_id: str,
        call: Call,
        step: CallScriptStep,
        reply: str,
        value: Any,
    ) -> None:
        """Land the caller's reply, record info, fire ``call.answered``."""
        asked = self._asked.setdefault(incident_id, set())
        if step.step_id in asked:
            return
        asked.add(step.step_id)
        self._order.setdefault(incident_id, []).append(step.step_id)
        incident = self.incidents.get(incident_id)
        incident.transcript.append(
            TranscriptEntry(speaker="caller", text=reply)
        )
        incident.gathered_info[step.info_key] = (
            "unknown" if value is None else value
        )
        self._mirror_patient(incident, step, value)
        info_added = {step.info_key: incident.gathered_info[step.info_key]}
        self.event_bus.publish(
            TOPIC_CALL_ANSWERED,
            CallAnswered(
                incident_id=incident_id,
                question_id=step.step_id,
                answer_text=reply,
                info_added=info_added,
            ),
        )
        _log.info(
            "call_script_asked",
            incident_id=incident_id,
            step=step.step_id,
            value=str(incident.gathered_info[step.info_key]),
        )

    def reply_delay_ms(self, call: Call, step: CallScriptStep) -> int:
        """How long the UI should wait before landing the caller's reply.

        Scaled by the caller's ``answer_delay_multiplier`` plus a
        behaviour-driven jitter (panicked / aggressive callers reply
        faster but less usefully; confused callers pause longer).
        """
        base = 900
        mult = max(0.2, call.caller.answer_delay_multiplier)
        extra = 0
        if call.caller.behaviour == CallerBehaviour.CONFUSED:
            extra = 500
        elif call.caller.behaviour == CallerBehaviour.INTOXICATED:
            extra = 800
        elif call.caller.behaviour == CallerBehaviour.PANICKED:
            extra = -200
        jitter = self.rng.randint(-120, 180)
        return max(250, int(base * mult) + extra + jitter)

    # ------------------------------------------------------------------
    # Resolution
    # ------------------------------------------------------------------

    def _resolve(self, call: Call, resolver: str) -> Any:
        scenario = call.scenario
        if resolver == "service_name":
            return _SERVICE_NAMES.get(call.service, "emergency services")
        if resolver == "address":
            return scenario.address or self.rng.choice(_DEFAULT_ADDRESSES)
        if resolver == "phone_number":
            # Fake British mobile — not a real number, Bluewatch gameplay.
            return "07700 900" + f"{self.rng.randint(100, 999)}"
        if resolver == "nature":
            # Title is the authored chief-complaint summary.
            return call.title.lower()
        if resolver == "caller_safe":
            # Panicked / aggressive callers often are not; calm usually are.
            if call.caller.behaviour in {
                CallerBehaviour.PANICKED,
                CallerBehaviour.AGGRESSIVE,
            }:
                return "no, I'm right next to it"
            return "yes"
        if resolver == "victim_injured":
            return (
                "yes" if "assault" in call.tags or "rtc" in call.tags else "no"
            )
        if resolver == "mechanism":
            if "rtc" in call.tags:
                return "road traffic collision"
            if "assault" in call.tags:
                return "assault, blunt trauma"
            if "fall" in call.tags:
                return "fall from height"
            return "non-trauma — medical cause"
        if resolver == "bleeding_controlled":
            # Caller can tell us if direct pressure is working.
            tags = set(call.tags)
            if "major_haemorrhage" in tags or "penetrating" in tags:
                return "no, blood is coming through"
            return "yes"
        if resolver == "entrapment":
            return "yes" if "entrapment" in call.tags or "rtc" in call.tags else "no"
        if resolver.startswith("patient."):
            return _get_scenario_patient(scenario, resolver.split(".", 1)[1])
        if resolver.startswith("suspect."):
            return _get_scenario_suspect(scenario, resolver.split(".", 1)[1])
        if resolver.startswith("fire."):
            return _get_scenario_fire(scenario, resolver.split(".", 1)[1])
        if resolver in scenario.extras:
            return scenario.extras[resolver]
        return None

    def _format_reply(
        self, step: CallScriptStep, value: Any, call: Call
    ) -> str:
        if value is None:
            return self._fallback_reply(step)
        text = str(value)
        if step.reply_template:
            return step.reply_template.format(value=text)
        return text

    def _fallback_reply(self, step: CallScriptStep) -> str:
        choice = self.rng.choice(
            [
                "I don't know, sorry.",
                "I'm not sure.",
                "I can't tell from here.",
            ]
        )
        return str(choice)

    def _distort(self, reply: str, behaviour: CallerBehaviour) -> str:
        if behaviour == CallerBehaviour.PANICKED:
            return f"{reply}! Please hurry!"
        if behaviour == CallerBehaviour.AGGRESSIVE:
            return reply.upper()
        if behaviour == CallerBehaviour.INTOXICATED:
            return reply.replace("s", "sh")
        if behaviour == CallerBehaviour.CONFUSED and self.rng.random() < 0.3:
            return "I think... " + reply
        return reply

    def _mirror_patient(
        self, incident: Incident, step: CallScriptStep, value: Any
    ) -> None:
        if not step.resolver.startswith("patient."):
            return
        if value is None:
            return
        if incident.patient is None:
            incident.patient = Patient()
        patient = incident.patient
        attr = step.resolver.split(".", 1)[1]
        if attr == "name":
            patient.name = str(value)
        elif attr == "age":
            try:
                patient.age = int(value)
            except (TypeError, ValueError):
                patient.age = None
        elif attr == "sex":
            patient.sex = str(value)
        elif attr == "chief_complaint":
            patient.presenting_condition = str(value)
        elif attr == "conscious":
            patient.conscious = _coerce_bool(value)
        elif attr == "breathing":
            patient.breathing = _coerce_bool(value)


def _coerce_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"yes", "true", "1"}:
        return True
    if text in {"no", "false", "0"}:
        return False
    return None


def _get_scenario_patient(scenario: CallScenario, attr: str) -> Any:
    p = scenario.patient
    if p is None:
        return None
    return {
        "name": p.name,
        "age": p.age,
        "sex": p.sex,
        "chief_complaint": p.chief_complaint,
        "conscious": _yn(p.conscious),
        "breathing": _yn(p.breathing),
    }.get(attr)


def _get_scenario_suspect(scenario: CallScenario, attr: str) -> Any:
    s = scenario.suspect
    if attr == "present":
        return "yes" if s is not None else None
    if s is None:
        return None
    return {
        "description": s.description,
        "weapons": s.weapons or "none",
        "direction_of_travel": s.direction_of_travel,
        "number": s.number,
    }.get(attr)


def _get_scenario_fire(scenario: CallScenario, attr: str) -> Any:
    f = scenario.fire
    if f is None:
        return None
    return {
        "structure_type": f.structure_type,
        "persons_reporting": _yn(f.persons_reporting),
        "fire_visible": _yn(f.fire_visible),
        "size": f.size,
    }.get(attr)


def _yn(value: bool | None) -> str | None:
    if value is None:
        return None
    return "yes" if value else "no"
