from __future__ import annotations

from enum import StrEnum


class ResponseLevel(StrEnum):
    """Bluewatch simulation response modes (roadmap §7.2).

    These are gameplay abstractions. They are configurable per service via
    ``data/response_levels/*.yaml`` — see :class:`ResponseProfile`. They do not
    imply that all UK emergency services use a shared numbered system.
    """

    ROUTINE = "routine"
    PRIORITY = "priority"
    EMERGENCY = "emergency"
    CRITICAL = "critical"
