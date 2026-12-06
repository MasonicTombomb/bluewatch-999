"""Incident stage progression driver.

For every open incident with a ``call_id`` (and therefore a progression
timeline authored in its call YAML), the driver advances the incident
through its stages as simulated time elapses and gathered-info conditions
are met.

Transitions:

- Each stage carries a ``duration_seconds`` the incident must spend in it
  before the next stage is a candidate.
- The *next* stage advances only if its ``trigger`` dict is a subset of
  ``incident.gathered_info``. An empty trigger always matches.
- On transition, the stage's ``effects`` apply:
  priority override, response level override, additional resources
  flagged on the incident, and a human-readable note on the incident's
  escalation history.
- ``incident.escalated`` is published so the UI can highlight the row.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import IncidentStatus, Priority, ResponseLevel
from ...core.events import (
    TOPIC_INCIDENT_ESCALATED,
    IncidentEscalated,
)
from ...core.models import EscalationRecord, Incident, IncidentStage
from .service import IncidentService

_log = get_logger(__name__)


@dataclass
class IncidentProgressionDriver:
    event_bus: EventBus
    incidents: IncidentService
    # Access to the catalogue: we need the ordered stage list for each call.
    # Stored as a callable so we can wire the CallService in after it's built.
    _call_stages: dict[str, list[IncidentStage]]

    @classmethod
    def from_call_catalogue(
        cls, event_bus: EventBus, incidents: IncidentService, calls: dict[str, list[IncidentStage]]
    ) -> IncidentProgressionDriver:
        return cls(event_bus=event_bus, incidents=incidents, _call_stages=calls)

    # ------------------------------------------------------------------
    # Tick
    # ------------------------------------------------------------------

    def on_tick(self, dt_s: float) -> None:
        _ = dt_s
        now = datetime.now(UTC)
        for incident in self.incidents.all():
            if incident.status in {IncidentStatus.CLOSED, IncidentStatus.STAND_DOWN}:
                continue
            if incident.call_id is None or incident.stage_id is None:
                continue
            self._advance_if_due(incident, now)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _advance_if_due(self, incident: Incident, now: datetime) -> None:
        stages = self._call_stages.get(incident.call_id or "")
        if not stages:
            return
        # Find current stage index.
        current_idx = next(
            (i for i, s in enumerate(stages) if s.stage_id == incident.stage_id),
            None,
        )
        if current_idx is None or current_idx >= len(stages) - 1:
            return
        current = stages[current_idx]
        if incident.stage_started_at is None:
            return
        elapsed = (now - incident.stage_started_at).total_seconds()
        if elapsed < current.duration_seconds:
            return
        next_stage = stages[current_idx + 1]
        if not _trigger_matches(next_stage.trigger, incident.gathered_info):
            # Trigger not yet satisfied — don't advance past this stage.
            return

        # Transition.
        incident.stage_id = next_stage.stage_id
        incident.stage_started_at = now
        effects = next_stage.effects
        if effects.priority_override:
            try:
                incident.priority = Priority(effects.priority_override)
            except ValueError:
                _log.warning(
                    "stage_bad_priority",
                    incident_id=incident.incident_id,
                    priority=effects.priority_override,
                )
        if effects.response_level_override:
            try:
                incident.response_level = ResponseLevel(effects.response_level_override)
            except ValueError:
                _log.warning(
                    "stage_bad_response_level",
                    incident_id=incident.incident_id,
                    level=effects.response_level_override,
                )
        if effects.additional_resources:
            for category, qty in effects.additional_resources.items():
                incident.additional_resources_required[category] = (
                    incident.additional_resources_required.get(category, 0) + qty
                )

        incident.escalation_history.append(
            EscalationRecord(stage_id=next_stage.stage_id, at=now, note=effects.note)
        )
        self.event_bus.publish(
            TOPIC_INCIDENT_ESCALATED,
            IncidentEscalated(
                incident_id=incident.incident_id,
                stage_id=next_stage.stage_id,
                new_priority=incident.priority,
                additional_resources=dict(effects.additional_resources),
                note=effects.note,
            ),
        )
        _log.info(
            "incident_escalated",
            incident_id=incident.incident_id,
            stage=next_stage.stage_id,
            new_priority=incident.priority,
        )


def _trigger_matches(trigger: dict[str, object], gathered: dict[str, object]) -> bool:
    if not trigger:
        return True
    return all(gathered.get(key) == expected for key, expected in trigger.items())
