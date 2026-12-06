"""Incident Command System (ICS) runtime models (roadmap §9.3).

A major or protracted incident spawns an :class:`IncidentCommand` object
that tracks:

- the nominated commander (unit id of the senior-ranked on-scene unit),
- a staging area (where additional resources mobilise to on arrival),
- operational sectors the commander has carved the scene into, and
- a ledger of resource commitments and additional-resource requests.

Multi-agency incidents hang one command object per service off the same
incident. The :class:`IncidentCommand.command_id` is unique.

Mutable at runtime; persistence (Phase 13) will serialise them later.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from ..enums import Service
from .geo import LatLon


@dataclass
class StagingArea:
    """Where off-scene resources marshal before being tasked forward."""

    location: LatLon
    name: str = "Staging"


@dataclass
class CommandSector:
    """One operational sector under incident command."""

    sector_id: str
    name: str
    sector_commander_unit_id: str | None = None
    unit_ids: list[str] = field(default_factory=list)
    notes: str = ""


@dataclass
class ResourceCommitment:
    """One line of the incident-command resource ledger."""

    at: datetime
    resource_type: str
    quantity: int
    note: str = ""


@dataclass
class IncidentCommand:
    """ICS state attached to an incident for one service."""

    command_id: str
    incident_id: str
    service: Service
    declared_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    commander_unit_id: str | None = None
    staging: StagingArea | None = None
    sectors: list[CommandSector] = field(default_factory=list)
    commitments: list[ResourceCommitment] = field(default_factory=list)
    stood_down_at: datetime | None = None
    notes: str = ""

    def record_commitment(
        self, resource_type: str, quantity: int, note: str = ""
    ) -> ResourceCommitment:
        entry = ResourceCommitment(
            at=datetime.now(UTC),
            resource_type=resource_type,
            quantity=quantity,
            note=note,
        )
        self.commitments.append(entry)
        return entry

    def committed_total(self, resource_type: str) -> int:
        return sum(
            c.quantity for c in self.commitments if c.resource_type == resource_type
        )
