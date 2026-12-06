from __future__ import annotations

from enum import StrEnum


class IncidentStatus(StrEnum):
    """Lifecycle states for an incident.

    Phase 3 only uses ``OPEN`` / ``RESOURCED`` / ``CLOSED``; the richer
    escalation states land with Phase 4.
    """

    OPEN = "open"
    RESOURCED = "resourced"
    ON_SCENE = "on_scene"
    STAND_DOWN = "stand_down"
    CLOSED = "closed"
