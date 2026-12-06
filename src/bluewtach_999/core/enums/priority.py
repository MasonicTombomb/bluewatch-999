from __future__ import annotations

from enum import StrEnum


class Priority(StrEnum):
    """Bluewatch simulation priority bands (roadmap §5.1).

    Gameplay priorities. Not statutory codes. YAML in
    ``data/config/priorities.yaml`` carries the per-band response-level
    default and target response time; this enum is the identifier
    callers reference.
    """

    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"
    P5 = "P5"
