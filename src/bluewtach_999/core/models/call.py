"""YAML-driven emergency call schema (roadmap §6).

A ``Call`` is a reusable scenario authored under ``data/calls/<service>/``.
Each call carries initial caller details, a bank of questions the player
can ask in any order, a recommended resource set, and an incident
progression timeline the simulation clock advances once the call is
classified and resourced.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ..enums import CallerBehaviour, Service


class CallerProfile(BaseModel):
    """What the call-taker knows / observes about the caller."""

    caller_type: str = "member_of_public"
    behaviour: CallerBehaviour = CallerBehaviour.CALM
    # Simulation parameters for the behaviour (roadmap §6.3).
    answer_delay_multiplier: float = Field(default=1.0, gt=0, le=10)
    info_error_rate: float = Field(default=0.0, ge=0, le=1)
    extra_lines: list[str] = Field(default_factory=list)


class CallAnswer(BaseModel):
    """One of the possible responses the caller might give to a question."""

    text: str
    info: dict[str, Any] = Field(default_factory=dict)
    # Optional escalation when this answer lands: tightens priority or
    # response level so the dispatch recommendation reflects new reality.
    priority_override: str | None = None
    response_level_override: str | None = None


class CallQuestion(BaseModel):
    """One question the call-taker can ask the caller."""

    question_id: str
    prompt: str
    answers: list[CallAnswer] = Field(min_length=1)
    # True ⇒ the question is only available once a prior piece of info has
    # been gathered. Keys are the ``info`` keys populated by earlier answers.
    requires_info: list[str] = Field(default_factory=list)


class StageEffect(BaseModel):
    """What happens to the incident when a stage transition fires."""

    priority_override: str | None = None
    response_level_override: str | None = None
    additional_resources: dict[str, int] = Field(default_factory=dict)
    note: str | None = None


class IncidentStage(BaseModel):
    """One step in the incident timeline."""

    stage_id: str
    duration_seconds: float = Field(ge=0)
    # Optional precondition. Every key must be present in gathered_info and
    # each value must match the corresponding answer.
    trigger: dict[str, Any] = Field(default_factory=dict)
    effects: StageEffect = Field(default_factory=StageEffect)
    narrative: str | None = None


class CallDispatch(BaseModel):
    """What dispatch would like to send to resolve the call."""

    recommended_vehicle_categories: list[str] = Field(default_factory=list)
    default_priority: str = "P3"
    code: str | None = None


class ScenarioPatient(BaseModel):
    """Caller's knowledge of the patient (ambulance-flavoured)."""

    name: str | None = None
    age: int | None = Field(default=None, ge=0, le=130)
    sex: str | None = None  # M / F / U
    chief_complaint: str | None = None
    conscious: bool | None = None
    breathing: bool | None = None


class ScenarioSuspect(BaseModel):
    """Caller's knowledge of the suspect (police-flavoured)."""

    description: str | None = None
    weapons: str | None = None
    direction_of_travel: str | None = None
    number: int | None = Field(default=None, ge=1, le=99)


class ScenarioFire(BaseModel):
    """Caller's knowledge of the fire (fire-flavoured)."""

    structure_type: str | None = None  # dwelling / commercial / vehicle / open
    persons_reporting: bool | None = None
    fire_visible: bool | None = None
    size: str | None = None  # small / developed / major


class CallScenario(BaseModel):
    """Caller-side seed data used by the script runner.

    The call-taker's scripted dialog ("what's the address? how old is
    the patient?") pulls answers from this block, falling back to
    canned generic replies when a slot is unset. Keeps the YAML
    author in charge of realistic details without having to script
    every single Q/A branch.
    """

    address: str | None = None
    patient: ScenarioPatient | None = None
    suspect: ScenarioSuspect | None = None
    fire: ScenarioFire | None = None
    extras: dict[str, str] = Field(default_factory=dict)


class OnSceneDwell(BaseModel):
    """Per-call dwell times for the ambulance on-scene phase chain.

    ``on_scene_s`` is the time the crew spend in initial assessment
    (JRCALC primary + secondary survey). After it elapses the unit
    auto-advances to :class:`UnitStatus.TREATING`. ``treating_s`` is
    time-on-treatment before the crew start packaging the patient —
    moves the unit to :class:`UnitStatus.PACKAGED`. ``packaging_s``
    is how long packaging takes before the unit is actually ready to
    travel; when it elapses we publish
    ``incident.ready_for_transport`` so the UI (or the campaign
    script) can present the pre-alert dialog.
    """

    on_scene_s: float = Field(default=120.0, gt=0)
    treating_s: float = Field(default=300.0, gt=0)
    packaging_s: float = Field(default=120.0, gt=0)


class Call(BaseModel):
    """A single YAML-defined emergency call."""

    call_id: str
    title: str
    service: Service
    difficulty: str = "intermediate"

    caller: CallerProfile = Field(default_factory=CallerProfile)
    opening_line: str
    summary: str = ""

    questions: list[CallQuestion] = Field(default_factory=list)
    scenario: CallScenario = Field(default_factory=CallScenario)
    # Optional call-script override — when set, the script runner
    # looks this up in the ``data/call_scripts/`` catalogue instead of
    # falling back to the service default. Used for specialist flows
    # like major trauma / firearms / MERIT.
    script_id: str | None = None
    dispatch: CallDispatch = Field(default_factory=CallDispatch)
    progression: list[IncidentStage] = Field(default_factory=list)
    dwell: OnSceneDwell = Field(default_factory=OnSceneDwell)

    tags: list[str] = Field(default_factory=list)
    notes: str | None = None
