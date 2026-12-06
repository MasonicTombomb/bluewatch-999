"""Clinical patient + assessment schemas (Phase 12).

A Bluewatch-shape JRCALC-style model. Not a real UK clinical
dataset — labels are gameplay.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from pydantic import BaseModel, Field

from ..enums import PathwayFlag


class Observations(BaseModel):
    """Primary observations captured on scene."""

    rr: int | None = Field(default=None, ge=0, le=80)
    spo2: int | None = Field(default=None, ge=0, le=100)
    hr: int | None = Field(default=None, ge=0, le=250)
    sbp: int | None = Field(default=None, ge=0, le=300)
    dbp: int | None = Field(default=None, ge=0, le=200)
    gcs: int | None = Field(default=None, ge=3, le=15)
    pain: int | None = Field(default=None, ge=0, le=10)
    temp_c: float | None = Field(default=None, ge=20.0, le=45.0)
    notes: str = ""


@dataclass
class Patient:
    """Lightweight patient the triage layer attaches to an incident."""

    age: int | None = None
    sex: str | None = None  # "M", "F", "U"
    presenting_condition: str = ""
    pathway_flag: PathwayFlag = PathwayFlag.NONE
    acuity: int = 3  # 1 = critical, 5 = routine
    notes: str = ""
    # Call-taker intake additions (Phase 17 polish).
    name: str | None = None
    conscious: bool | None = None
    breathing: bool | None = None


@dataclass
class ClinicalAssessment:
    """One crew-recorded assessment on an incident.

    Append-only: ``ClinicalAssessmentService`` stores a stack of
    revisions, each with its own timestamp. The newest wins for
    pathway / destination selection.
    """

    revision: int
    recorded_at: datetime
    by_unit_id: str
    airway_ok: bool = True
    breathing_ok: bool = True
    circulation_ok: bool = True
    disability_ok: bool = True
    exposure_ok: bool = True
    observations: Observations = field(default_factory=Observations)
    presumptive: str = ""
    pathway_flag: PathwayFlag = PathwayFlag.NONE
    st_elevation: bool = False
    fast_positive: bool = False
    mechanism_of_injury: str = ""

    @staticmethod
    def new(*, by_unit_id: str, revision: int = 1) -> ClinicalAssessment:
        return ClinicalAssessment(
            revision=revision,
            recorded_at=datetime.now(UTC),
            by_unit_id=by_unit_id,
        )


@dataclass
class PreAlert:
    """ATMIST-style pre-alert sent to a destination hospital."""

    incident_id: str
    hospital_id: str
    age: int | None
    sex: str | None
    time_of_onset: str
    mechanism: str
    injuries_or_condition: str
    signs_summary: str
    treatment_given: str
    pathway_flag: PathwayFlag
    sent_at: datetime = field(default_factory=lambda: datetime.now(UTC))
