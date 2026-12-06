"""Runtime Incident dataclass.

Phase 3 keeps this deliberately thin: an incident is somewhere (a ``LatLon``),
for a service, with a title and a lifecycle state. The full YAML-driven
call/incident content (branching dialogue, caller behaviour, escalation
stages) lands with Phase 4 (roadmap §6/16) on top of this scaffold.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ..enums import ArrestReason, IncidentStatus, Priority, ResponseLevel, Service
from .clinical import ClinicalAssessment, Patient, PreAlert
from .geo import LatLon


@dataclass
class TranscriptEntry:
    """One line of call-taker / caller dialogue captured on the incident."""

    speaker: str  # "call_taker" | "caller" | "system"
    text: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class EscalationRecord:
    """One historical stage-transition on an incident timeline."""

    stage_id: str
    at: datetime
    note: str | None = None


@dataclass
class Incident:
    incident_id: str
    service: Service
    location: LatLon
    title: str

    status: IncidentStatus = IncidentStatus.OPEN
    priority: Priority = Priority.P3
    response_level: ResponseLevel = ResponseLevel.EMERGENCY
    code: str | None = None
    assigned_units: list[str] = field(default_factory=list)

    # Phase 4: call + progression state.
    call_id: str | None = None
    stage_id: str | None = None
    stage_started_at: datetime | None = None
    gathered_info: dict[str, Any] = field(default_factory=dict)
    transcript: list[TranscriptEntry] = field(default_factory=list)
    escalation_history: list[EscalationRecord] = field(default_factory=list)
    additional_resources_required: dict[str, int] = field(default_factory=dict)

    # Phase 6: per-service grade + incident command.
    service_grade: str | None = None
    major_incident: bool = False
    command_id: str | None = None

    # Phase 12: clinical + custody state.
    patient: Patient | None = None
    clinical_assessments: list[ClinicalAssessment] = field(default_factory=list)
    pre_alert: PreAlert | None = None
    destination_hospital_id: str | None = None
    destination_custody_id: str | None = None
    arrest_reason: ArrestReason | None = None

    # Phase 17: attendance card + equipment requirements.
    attendance_card_id: str | None = None
    required_equipment: list[str] = field(default_factory=list)

    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    resolved_at: datetime | None = None
    notes: str = ""
