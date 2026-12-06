"""Clinical + custody enums (Phase 12).

Every label is a **Bluewatch classification — not a real UK clinical
or custody code.** The names reference MPDS/AMPDS and JRCALC for
shape only.
"""

from __future__ import annotations

from enum import StrEnum


class PathwayFlag(StrEnum):
    """Specialist pathway tag picked by on-scene assessment."""

    NONE = "none"
    MAJOR_TRAUMA = "major_trauma"
    STEMI = "stemi"
    STROKE = "stroke"
    OBSTETRIC = "obstetric"
    PAEDIATRIC_MAJOR = "paediatric_major"
    BURNS = "burns"
    MENTAL_HEALTH = "mental_health"
    FALLS_FRAIL = "falls_frail"


class FacilityType(StrEnum):
    """Hospital + custody facility types the destination rules key on."""

    ED = "ed"
    MTC = "mtc"  # Major Trauma Centre
    HASU = "hasu"  # Hyper-Acute Stroke Unit
    PCI = "pci"  # Primary PCI (cath lab) for STEMI
    ITU = "itu"
    MATERNITY = "maternity"
    PAEDS_ED = "paeds_ed"
    BURNS_UNIT = "burns_unit"
    MH_136 = "mh_136"  # Mental health place of safety
    CUSTODY_CELL = "custody_cell"
    CUSTODY_CHARGE = "custody_charge"
    FORENSIC_BAY = "forensic_bay"


class ArrestReason(StrEnum):
    """Why the police detainee needs custody — picks the suite type."""

    STANDARD = "custody_standard"
    VULNERABLE = "custody_vulnerable"
    JUVENILE = "custody_juvenile"
    CHARGE_DIRECT = "custody_charge_direct"
