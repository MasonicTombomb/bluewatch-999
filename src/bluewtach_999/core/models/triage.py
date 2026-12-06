"""Triage determinant catalogue (Phase 12).

MPDS/AMPDS-inspired shape — gameplay only. Each determinant maps a
set of call keywords to a response category plus a provisional
condition the on-scene crew starts from.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from ..enums import PathwayFlag


class TriageDeterminant(BaseModel):
    code: str
    display_name: str
    keywords: list[str] = Field(min_length=1)
    response_category: str  # e.g. "C1".."C5" or any service grade id
    provisional_condition: str
    provisional_pathway: PathwayFlag = PathwayFlag.NONE
    recommended_vehicles: list[str] = Field(default_factory=list)
    acuity: int = Field(default=3, ge=1, le=5)
    description: str | None = None


class TriageCatalogue(BaseModel):
    determinants: list[TriageDeterminant] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_codes(self) -> TriageCatalogue:
        seen: set[str] = set()
        for d in self.determinants:
            if d.code in seen:
                raise ValueError(f"Duplicate determinant {d.code!r}")
            seen.add(d.code)
        return self
