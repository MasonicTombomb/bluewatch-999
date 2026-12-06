"""Service-specific rank enums (roadmap §10.1).

Each service has its own rank ladder. The three enums share a
single ``Rank`` union alias so personnel schemas can reference
"any rank" without tying the whole app to one service's hierarchy.
"""

from __future__ import annotations

from enum import StrEnum


class PoliceRank(StrEnum):
    PC = "PC"
    PS = "PS"  # Sergeant
    PI = "PI"  # Inspector
    PCH = "PCH"  # Chief Inspector
    PSU = "PSU"  # Superintendent
    PCS = "PCS"  # Chief Superintendent
    PACC = "PACC"  # Assistant Chief Constable


class FireRank(StrEnum):
    FF = "FF"  # Firefighter
    LFF = "LFF"  # Leading Firefighter
    CM = "CM"  # Crew Manager
    WM = "WM"  # Watch Manager
    SM = "SM"  # Station Manager
    GM = "GM"  # Group Manager
    AM = "AM"  # Area Manager


class AmbulanceRank(StrEnum):
    ECSW = "ECSW"  # Emergency Care Support Worker
    TECH = "TECH"  # Ambulance Technician
    NQP = "NQP"  # Newly Qualified Paramedic
    PM = "PM"  # Paramedic
    SPM = "SPM"  # Specialist Paramedic
    APP = "APP"  # Advanced Paramedic Practitioner
    OC = "OC"  # Operational Commander


# Union alias. Pydantic can validate against the combined set.
Rank = PoliceRank | FireRank | AmbulanceRank


# Seniority weight: higher means more senior. Used for commander
# nomination in Phase 6 ICS once personnel are wired in.
SENIORITY: dict[str, int] = {
    # Police
    PoliceRank.PC: 1,
    PoliceRank.PS: 2,
    PoliceRank.PI: 3,
    PoliceRank.PCH: 4,
    PoliceRank.PSU: 5,
    PoliceRank.PCS: 6,
    PoliceRank.PACC: 7,
    # Fire
    FireRank.FF: 1,
    FireRank.LFF: 2,
    FireRank.CM: 3,
    FireRank.WM: 4,
    FireRank.SM: 5,
    FireRank.GM: 6,
    FireRank.AM: 7,
    # Ambulance
    AmbulanceRank.ECSW: 1,
    AmbulanceRank.TECH: 2,
    AmbulanceRank.NQP: 3,
    AmbulanceRank.PM: 4,
    AmbulanceRank.SPM: 5,
    AmbulanceRank.APP: 6,
    AmbulanceRank.OC: 7,
}


def seniority(rank: str) -> int:
    """Return the seniority weight of a rank identifier, or 0 if unknown."""
    return SENIORITY.get(rank, 0)
