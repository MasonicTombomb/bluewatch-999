"""IncidentService — minimal lifecycle registry.

Phase 3 just needs incidents to exist so dispatch can target them. The full
YAML-driven call/incident content lands with Phase 4 on top of this.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import IncidentStatus, Priority, ResponseLevel, Service
from ...core.events import (
    TOPIC_INCIDENT_CREATED,
    TOPIC_INCIDENT_UPDATED,
    IncidentCreated,
    IncidentUpdated,
)
from ...core.models import Incident, LatLon

_log = get_logger(__name__)


class IncidentError(Exception):
    pass


@dataclass
class IncidentService:
    event_bus: EventBus
    _incidents: dict[str, Incident] = field(default_factory=dict)
    _counter: itertools.count[int] = field(
        default_factory=lambda: itertools.count(1), init=False
    )

    def _next_id(self) -> str:
        return f"INC-{next(self._counter):04d}"

    def create(
        self,
        service: Service,
        location: LatLon,
        title: str,
        *,
        priority: Priority | str = Priority.P3,
        response_level: ResponseLevel = ResponseLevel.EMERGENCY,
        code: str | None = None,
    ) -> Incident:
        try:
            priority_enum = Priority(priority)
        except ValueError:
            priority_enum = Priority.P3
        incident = Incident(
            incident_id=self._next_id(),
            service=service,
            location=location,
            title=title,
            priority=priority_enum,
            response_level=response_level,
            code=code,
        )
        self._incidents[incident.incident_id] = incident
        self.event_bus.publish(
            TOPIC_INCIDENT_CREATED,
            IncidentCreated(
                incident_id=incident.incident_id,
                service=service,
                location=location,
                title=title,
                priority=str(priority_enum),
            ),
        )
        _log.info(
            "incident_created",
            incident_id=incident.incident_id,
            service=str(service),
            title=title,
        )
        return incident

    def get(self, incident_id: str) -> Incident:
        try:
            return self._incidents[incident_id]
        except KeyError as err:
            raise IncidentError(f"Unknown incident {incident_id!r}") from err

    def all(self) -> list[Incident]:
        return list(self._incidents.values())

    def set_status(self, incident_id: str, status: IncidentStatus) -> None:
        incident = self.get(incident_id)
        if incident.status == status:
            return
        incident.status = status
        self.event_bus.publish(
            TOPIC_INCIDENT_UPDATED,
            IncidentUpdated(incident_id=incident_id, status=status),
        )
        _log.info("incident_status", incident_id=incident_id, status=str(status))

    def set_required_equipment(
        self, incident_id: str, items: list[str]
    ) -> None:
        """Replace the incident's ``required_equipment`` list (Phase 17)."""
        incident = self.get(incident_id)
        incident.required_equipment = list(dict.fromkeys(items))

    def set_attendance_card(self, incident_id: str, card_id: str | None) -> None:
        """Attach a predetermined attendance plan by id (Phase 17)."""
        incident = self.get(incident_id)
        incident.attendance_card_id = card_id

    def attach_unit(self, incident_id: str, unit_id: str) -> None:
        incident = self.get(incident_id)
        if unit_id not in incident.assigned_units:
            incident.assigned_units.append(unit_id)
        if incident.status == IncidentStatus.OPEN:
            self.set_status(incident_id, IncidentStatus.RESOURCED)
