"""IncidentCommandService — ICS lifecycle (roadmap §9.3, Phase 6).

Spawns one :class:`IncidentCommand` per (incident, service) tuple when a
major-incident flag or P1 priority is in force, nominates the first
on-scene unit as commander, and tracks the resource-commitment ledger.
Full senior-rank selection waits for Phase 7 (personnel); for now the
first on-scene unit on the incident becomes commander.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import Priority, Service, UnitStatus
from ...core.events import (
    TOPIC_DISPATCH_ADDITIONAL_REQUESTED,
    TOPIC_INCIDENT_COMMAND_DECLARED,
    TOPIC_INCIDENT_COMMANDER_ASSIGNED,
    TOPIC_UNIT_STATUS_CHANGED,
    DispatchAdditionalRequested,
    IncidentCommandDeclared,
    IncidentCommanderAssigned,
    UnitStatusChanged,
)
from ...core.models import IncidentCommand, LatLon, StagingArea
from ..incidents.service import IncidentError, IncidentService
from ..vehicles.units import UnitService

_log = get_logger(__name__)


class IncidentCommandError(Exception):
    pass


@dataclass
class IncidentCommandService:
    event_bus: EventBus
    incidents: IncidentService
    units: UnitService

    _commands: dict[str, IncidentCommand] = field(default_factory=dict)
    _counter: itertools.count[int] = field(
        default_factory=lambda: itertools.count(1), init=False
    )

    def __post_init__(self) -> None:
        # Auto-promote the first on-scene unit to commander.
        self.event_bus.subscribe(TOPIC_UNIT_STATUS_CHANGED, self._on_status)

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------

    def get(self, command_id: str) -> IncidentCommand:
        try:
            return self._commands[command_id]
        except KeyError as err:
            raise IncidentCommandError(
                f"Unknown command {command_id!r}"
            ) from err

    def for_incident(self, incident_id: str) -> IncidentCommand | None:
        incident = self.incidents.get(incident_id)
        if incident.command_id is None:
            return None
        return self._commands.get(incident.command_id)

    def all(self) -> list[IncidentCommand]:
        return list(self._commands.values())

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def declare(
        self,
        incident_id: str,
        *,
        service: Service | None = None,
        reason: str = "major_incident_declared",
        staging: LatLon | None = None,
    ) -> IncidentCommand:
        """Spawn an :class:`IncidentCommand` and attach it to the incident.

        Idempotent per (incident, service): calling twice returns the
        existing command object.
        """
        incident = self.incidents.get(incident_id)
        target_service = service or incident.service
        if incident.command_id and incident.command_id in self._commands:
            existing = self._commands[incident.command_id]
            if existing.service == target_service:
                return existing

        command_id = f"ICS-{next(self._counter):04d}"
        command = IncidentCommand(
            command_id=command_id,
            incident_id=incident_id,
            service=target_service,
            staging=StagingArea(location=staging) if staging else None,
            notes=reason,
        )
        self._commands[command_id] = command
        incident.command_id = command_id
        incident.major_incident = True
        self.event_bus.publish(
            TOPIC_INCIDENT_COMMAND_DECLARED,
            IncidentCommandDeclared(
                incident_id=incident_id,
                command_id=command_id,
                service=target_service,
                grade_id=incident.service_grade,
                reason=reason,
            ),
        )
        _log.info(
            "incident_command_declared",
            incident_id=incident_id,
            command_id=command_id,
            service=str(target_service),
            reason=reason,
        )
        self._try_assign_commander(command)
        return command

    def assign_commander(self, command_id: str, unit_id: str) -> None:
        command = self.get(command_id)
        command.commander_unit_id = unit_id
        self.event_bus.publish(
            TOPIC_INCIDENT_COMMANDER_ASSIGNED,
            IncidentCommanderAssigned(
                incident_id=command.incident_id,
                command_id=command_id,
                commander_unit_id=unit_id,
            ),
        )
        _log.info(
            "incident_commander_assigned",
            incident_id=command.incident_id,
            command_id=command_id,
            commander_unit_id=unit_id,
        )

    def record_additional_request(
        self,
        incident_id: str,
        resource_type: str,
        quantity: int,
        *,
        requested_by_unit_id: str | None = None,
        note: str = "",
    ) -> None:
        """Log a resource request on the ICS ledger and announce it.

        The dispatch layer listens on ``dispatch.additional_requested``
        and is free to turn it into actual unit assignments.
        """
        if quantity <= 0:
            raise IncidentCommandError("quantity must be > 0")
        try:
            incident = self.incidents.get(incident_id)
        except IncidentError:
            raise
        command = self.for_incident(incident_id)
        if command is None:
            command = self.declare(incident_id, reason="additional_resources")
        command.record_commitment(resource_type, quantity, note=note)
        existing = int(incident.additional_resources_required.get(resource_type, 0))
        incident.additional_resources_required[resource_type] = existing + quantity
        self.event_bus.publish(
            TOPIC_DISPATCH_ADDITIONAL_REQUESTED,
            DispatchAdditionalRequested(
                incident_id=incident_id,
                resource_type=resource_type,
                quantity=quantity,
                requested_by_unit_id=requested_by_unit_id,
                note=note,
            ),
        )
        _log.info(
            "additional_resources_requested",
            incident_id=incident_id,
            resource_type=resource_type,
            quantity=quantity,
            requested_by=requested_by_unit_id,
        )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _on_status(self, payload: object) -> None:
        if not isinstance(payload, UnitStatusChanged):
            return
        if payload.current != UnitStatus.ON_SCENE:
            return
        try:
            unit = self.units.get(payload.unit_id)
        except Exception:
            return
        incident_id = unit.current_incident
        if incident_id is None:
            return
        try:
            incident = self.incidents.get(incident_id)
        except IncidentError:
            return
        # Auto-escalate a P1 incident into command on first on-scene.
        if (
            incident.command_id is None
            and (incident.major_incident or incident.priority == Priority.P1)
        ):
            self.declare(incident_id, reason="first_on_scene_p1")
        command = self.for_incident(incident_id)
        if command is None:
            return
        if command.commander_unit_id is None:
            self.assign_commander(command.command_id, unit.unit_id)

    def _try_assign_commander(self, command: IncidentCommand) -> None:
        incident = self.incidents.get(command.incident_id)
        for unit_id in incident.assigned_units:
            try:
                unit = self.units.get(unit_id)
            except Exception:
                continue
            if unit.status == UnitStatus.ON_SCENE:
                self.assign_commander(command.command_id, unit_id)
                return
