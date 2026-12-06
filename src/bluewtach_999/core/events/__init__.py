"""Typed event payload dataclasses published on the event bus.

Topic strings are defined alongside the payloads so publishers and subscribers
can import them from a single location.
"""

from dataclasses import dataclass
from datetime import timedelta

from ..enums import IncidentStatus, Service, UnitStatus
from ..models.geo import LatLon

# Topic constants
TOPIC_UNIT_STATUS_CHANGED = "unit.status_changed"
TOPIC_UNIT_POSITION = "vehicle.position"
TOPIC_ROUTE_ASSIGNED = "route.assigned"
TOPIC_INCIDENT_CREATED = "incident.created"
TOPIC_INCIDENT_UPDATED = "incident.updated"
TOPIC_INCIDENT_ESCALATED = "incident.escalated"
TOPIC_STATION_REGISTERED = "station.registered"
TOPIC_DISPATCH_ASSIGNED = "dispatch.assigned"
TOPIC_CALL_STARTED = "call.started"
TOPIC_CALL_ANSWERED = "call.answered"
TOPIC_CALL_COMPLETED = "call.completed"
TOPIC_INCIDENT_COMMAND_DECLARED = "incident.command_declared"
TOPIC_INCIDENT_COMMANDER_ASSIGNED = "incident.commander_assigned"
TOPIC_DISPATCH_ADDITIONAL_REQUESTED = "dispatch.additional_requested"
TOPIC_RADIO_MESSAGE = "radio.message"
TOPIC_RADIO_EMERGENCY = "radio.emergency"
TOPIC_CLINICAL_ASSESSMENT = "clinical.assessment_recorded"
TOPIC_HOSPITAL_ADMITTED = "hospital.admitted"
TOPIC_HOSPITAL_DISCHARGED = "hospital.discharged"
TOPIC_HOSPITAL_DIVERT = "hospital.divert"
TOPIC_HOSPITAL_PRE_ALERT = "hospital.pre_alert"
TOPIC_CUSTODY_BOOKED = "custody.booked"
TOPIC_CUSTODY_RELEASED = "custody.released"
TOPIC_INCIDENT_READY_FOR_TRANSPORT = "incident.ready_for_transport"
TOPIC_PRE_ALERT_DRAFT = "hospital.pre_alert_draft"
TOPIC_PRE_ALERT_SENT = "hospital.pre_alert_sent"


@dataclass(frozen=True, slots=True)
class UnitStatusChanged:
    unit_id: str
    previous: UnitStatus
    current: UnitStatus


@dataclass(frozen=True, slots=True)
class VehiclePosition:
    unit_id: str
    location: LatLon
    bearing_deg: float
    speed_mps: float
    remaining_eta: timedelta


@dataclass(frozen=True, slots=True)
class RouteAssigned:
    unit_id: str
    incident_id: str
    total_distance_m: float
    total_eta: timedelta
    geometry_coords: list[tuple[float, float]]  # [[lon, lat], ...] for GeoJSON


@dataclass(frozen=True, slots=True)
class IncidentCreated:
    incident_id: str
    service: Service
    location: LatLon
    title: str
    priority: str


@dataclass(frozen=True, slots=True)
class IncidentUpdated:
    incident_id: str
    status: IncidentStatus


@dataclass(frozen=True, slots=True)
class StationRegistered:
    station_id: str
    name: str
    service: Service
    location: LatLon


@dataclass(frozen=True, slots=True)
class DispatchAssigned:
    unit_id: str
    incident_id: str


@dataclass(frozen=True, slots=True)
class CallStarted:
    incident_id: str
    call_id: str
    service: Service
    title: str


@dataclass(frozen=True, slots=True)
class CallAnswered:
    incident_id: str
    question_id: str
    answer_text: str
    info_added: dict[str, object]


@dataclass(frozen=True, slots=True)
class CallCompleted:
    incident_id: str
    classified_priority: str


@dataclass(frozen=True, slots=True)
class IncidentEscalated:
    incident_id: str
    stage_id: str
    new_priority: str
    additional_resources: dict[str, int]
    note: str | None


@dataclass(frozen=True, slots=True)
class IncidentCommandDeclared:
    incident_id: str
    command_id: str
    service: Service
    grade_id: str | None
    reason: str


@dataclass(frozen=True, slots=True)
class IncidentCommanderAssigned:
    incident_id: str
    command_id: str
    commander_unit_id: str


@dataclass(frozen=True, slots=True)
class DispatchAdditionalRequested:
    incident_id: str
    resource_type: str
    quantity: int
    requested_by_unit_id: str | None
    note: str
