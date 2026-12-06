"""CallService — load the call catalogue and drive active call dialogues.

Phase 4 responsibilities (roadmap §6):

- Load every YAML under ``data/calls/<service>/``.
- Start a call: creates the backing ``Incident``, writes the opening
  dialogue to the transcript, and publishes ``call.started``.
- Expose the player-answerable questions for the active call, filtered
  by any ``requires_info`` prerequisites already satisfied.
- Accept the player's answer: records the exchange, applies caller
  behaviour (error rate, extra lines), merges info into
  ``incident.gathered_info``, applies optional priority / response
  overrides, and publishes ``call.answered``.
- Complete the call: transitions the incident to a resourceable state
  and emits ``call.completed`` so Dispatch can pick it up.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ...app.config_manager import ConfigManager
from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import CallStatus, IncidentStatus, Priority, ResponseLevel, Service
from ...core.events import (
    TOPIC_CALL_ANSWERED,
    TOPIC_CALL_COMPLETED,
    TOPIC_CALL_STARTED,
    CallAnswered,
    CallCompleted,
    CallStarted,
)
from ...core.models import (
    Call,
    CallQuestion,
    Incident,
    LatLon,
    Patient,
    TranscriptEntry,
)
from ..incidents.service import IncidentService
from ..triage.service import TriageService

_log = get_logger(__name__)


class CallError(Exception):
    pass


@dataclass
class ActiveCall:
    call: Call
    incident_id: str
    status: CallStatus = CallStatus.ACTIVE
    asked_questions: set[str] = field(default_factory=set)


@dataclass
class CallService:
    config: ConfigManager
    event_bus: EventBus
    incidents: IncidentService
    triage: TriageService | None = None
    rng: random.Random = field(default_factory=random.Random)

    _catalogue: dict[str, Call] = field(default_factory=dict)
    _active: dict[str, ActiveCall] = field(default_factory=dict)  # by incident_id

    # ------------------------------------------------------------------
    # Catalogue
    # ------------------------------------------------------------------

    def load_catalogue(self) -> None:
        for call in self.config.load_all("calls", Call):
            if call.call_id in self._catalogue:
                raise CallError(f"Duplicate call_id {call.call_id!r}")
            self._catalogue[call.call_id] = call
        _log.info("call_catalogue_loaded", count=len(self._catalogue))

    def all_calls(self) -> list[Call]:
        return list(self._catalogue.values())

    def get_call(self, call_id: str) -> Call:
        try:
            return self._catalogue[call_id]
        except KeyError as err:
            raise CallError(f"Unknown call_id {call_id!r}") from err

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start_call(self, call_id: str, location: LatLon) -> Incident:
        """Begin a call at ``location``. Creates the incident, pins the call,
        writes the opening dialogue into the transcript."""
        call = self.get_call(call_id)
        incident = self.incidents.create(
            service=call.service,
            location=location,
            title=call.title,
            priority=call.dispatch.default_priority,
            response_level=ResponseLevel.EMERGENCY,
            code=call.dispatch.code,
        )
        incident.call_id = call_id
        incident.stage_id = call.progression[0].stage_id if call.progression else None
        incident.stage_started_at = datetime.now(UTC)
        incident.transcript.append(
            TranscriptEntry(speaker="caller", text=call.opening_line.strip())
        )
        for line in call.caller.extra_lines[:1]:  # one scripted panic line
            incident.transcript.append(TranscriptEntry(speaker="caller", text=line))

        # Phase 12: triage seed. Ambulance calls look up a determinant
        # from the call's text + tags and seed the patient's presenting
        # condition / pathway flag so the dispatcher sees the provisional
        # clinical picture before dispatching.
        if self.triage is not None and call.service == Service.AMBULANCE:
            haystack = " ".join(
                [
                    call.title,
                    call.opening_line,
                    call.summary or "",
                    " ".join(call.tags),
                ]
            )
            determinant = self.triage.match(haystack)
            if determinant is not None:
                incident.patient = Patient(
                    presenting_condition=determinant.provisional_condition,
                    pathway_flag=determinant.provisional_pathway,
                    acuity=determinant.acuity,
                )
                incident.gathered_info.setdefault(
                    "triage_code", determinant.code
                )
                _log.info(
                    "triage_seeded",
                    incident_id=incident.incident_id,
                    determinant=determinant.code,
                    pathway=str(determinant.provisional_pathway),
                )

        self._active[incident.incident_id] = ActiveCall(call=call, incident_id=incident.incident_id)
        self.event_bus.publish(
            TOPIC_CALL_STARTED,
            CallStarted(
                incident_id=incident.incident_id,
                call_id=call_id,
                service=call.service,
                title=call.title,
            ),
        )
        _log.info("call_started", call_id=call_id, incident_id=incident.incident_id)
        return incident

    # ------------------------------------------------------------------
    # Questioning
    # ------------------------------------------------------------------

    def available_questions(self, incident_id: str) -> list[CallQuestion]:
        active = self._get_active(incident_id)
        incident = self.incidents.get(incident_id)
        out: list[CallQuestion] = []
        for q in active.call.questions:
            if q.question_id in active.asked_questions:
                continue
            if any(prereq not in incident.gathered_info for prereq in q.requires_info):
                continue
            out.append(q)
        return out

    def submit_answer(
        self, incident_id: str, question_id: str, answer_index: int
    ) -> CallAnswered:
        active = self._get_active(incident_id)
        incident = self.incidents.get(incident_id)
        question = _find_question(active.call, question_id)
        if question.question_id in active.asked_questions:
            raise CallError(f"Question {question_id!r} already asked")
        try:
            answer = question.answers[answer_index]
        except IndexError as err:
            raise CallError(
                f"Answer index {answer_index} out of range for {question_id!r}"
            ) from err
        active.asked_questions.add(question.question_id)

        # Record dialogue.
        incident.transcript.append(
            TranscriptEntry(speaker="call_taker", text=question.prompt)
        )
        incident.transcript.append(
            TranscriptEntry(speaker="caller", text=answer.text)
        )

        # Apply caller behaviour: possibly return erroneous information.
        info = dict(answer.info)
        if (
            active.call.caller.info_error_rate > 0
            and self.rng.random() < active.call.caller.info_error_rate
        ):
            # Randomly swap one value in the info to another answer's value for
            # the same key, if any — simulates a confused / drunk caller who
            # contradicts themselves on a detail.
            info = _fuzzed_info(question, answer_index, info, self.rng)
            incident.transcript.append(
                TranscriptEntry(
                    speaker="system",
                    text=f"(Caller unclear on this detail — treat {question.question_id} as uncertain.)",
                )
            )

        incident.gathered_info.update(info)

        # Apply optional per-answer overrides.
        if answer.priority_override:
            try:
                incident.priority = Priority(answer.priority_override)
            except ValueError:
                _log.warning(
                    "call_answer_bad_priority",
                    priority=answer.priority_override,
                )
        if answer.response_level_override:
            try:
                incident.response_level = ResponseLevel(answer.response_level_override)
            except ValueError:
                _log.warning(
                    "call_answer_bad_response_level",
                    level=answer.response_level_override,
                )

        evt = CallAnswered(
            incident_id=incident_id,
            question_id=question.question_id,
            answer_text=answer.text,
            info_added=info,
        )
        self.event_bus.publish(TOPIC_CALL_ANSWERED, evt)
        _log.info(
            "call_answered",
            incident_id=incident_id,
            question_id=question.question_id,
            info=info,
        )
        return evt

    # ------------------------------------------------------------------
    # Completion
    # ------------------------------------------------------------------

    def complete_call(self, incident_id: str) -> None:
        active = self._get_active(incident_id)
        active.status = CallStatus.COMPLETED
        incident = self.incidents.get(incident_id)
        incident.transcript.append(
            TranscriptEntry(
                speaker="system",
                text="Call classified and released to dispatch.",
            )
        )
        # Nudge the incident status so the dispatcher can see it as ready,
        # though it remains OPEN until a unit is attached (IncidentService
        # flips to RESOURCED then).
        if incident.status == IncidentStatus.OPEN:
            self.incidents.set_status(incident_id, IncidentStatus.OPEN)
        self.event_bus.publish(
            TOPIC_CALL_COMPLETED,
            CallCompleted(
                incident_id=incident_id,
                classified_priority=incident.priority,
            ),
        )
        _log.info(
            "call_completed",
            incident_id=incident_id,
            priority=incident.priority,
        )

    def abandon_call(self, incident_id: str) -> None:
        active = self._active.pop(incident_id, None)
        if active is None:
            return
        active.status = CallStatus.ABANDONED
        incident = self.incidents.get(incident_id)
        incident.transcript.append(
            TranscriptEntry(speaker="system", text="Call abandoned by dispatcher.")
        )
        self.incidents.set_status(incident_id, IncidentStatus.CLOSED)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _get_active(self, incident_id: str) -> ActiveCall:
        try:
            return self._active[incident_id]
        except KeyError as err:
            raise CallError(f"No active call for incident {incident_id!r}") from err


def _find_question(call: Call, question_id: str) -> CallQuestion:
    for q in call.questions:
        if q.question_id == question_id:
            return q
    raise CallError(f"Unknown question {question_id!r} on call {call.call_id!r}")


def _fuzzed_info(
    question: CallQuestion,
    answer_index: int,
    info: dict[str, Any],
    rng: random.Random,
) -> dict[str, Any]:
    """Return a copy of ``info`` with one key's value swapped for another
    answer's value for the same question (if available)."""
    out = dict(info)
    for key in list(out.keys()):
        alternatives = [
            a.info.get(key)
            for i, a in enumerate(question.answers)
            if i != answer_index and key in a.info and a.info.get(key) != out[key]
        ]
        if not alternatives:
            continue
        out[key] = rng.choice(alternatives)
        break
    return out
