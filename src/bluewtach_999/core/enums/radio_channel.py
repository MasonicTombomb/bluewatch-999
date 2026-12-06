from __future__ import annotations

from enum import StrEnum


class RadioChannel(StrEnum):
    """Default radio channels per service plus a shared multi-agency channel.

    Phase 8 keeps the catalogue small and hard-coded; Phase 11+ can
    extend with per-area talkgroups authored in YAML.
    """

    POLICE_PRIMARY = "police_primary"
    POLICE_TACTICAL = "police_tactical"
    FIRE_PRIMARY = "fire_primary"
    FIRE_COMMAND = "fire_command"
    AMBULANCE_PRIMARY = "ambulance_primary"
    AMBULANCE_CLINICAL = "ambulance_clinical"
    MULTI_AGENCY = "multi_agency"
    ALL_UNITS = "all_units"
