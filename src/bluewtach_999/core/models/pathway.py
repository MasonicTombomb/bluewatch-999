"""Specialist pathway catalogue (Phase 12)."""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from ..enums import FacilityType, PathwayFlag


class SpecialistPathway(BaseModel):
    pathway_id: PathwayFlag
    display_name: str
    required_facility: FacilityType
    preferred_facility: FacilityType | None = None
    golden_window_min: int | None = Field(default=None, gt=0)
    description: str | None = None
    fallback_facility: FacilityType = FacilityType.ED
    disclaimer: str = (
        "Bluewatch classification — not a real UK clinical pathway."
    )


class PathwayCatalogue(BaseModel):
    pathways: list[SpecialistPathway] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> PathwayCatalogue:
        seen: set[PathwayFlag] = set()
        for p in self.pathways:
            if p.pathway_id in seen:
                raise ValueError(f"Duplicate pathway id {p.pathway_id!r}")
            seen.add(p.pathway_id)
        return self

    def pathway(self, pathway_id: PathwayFlag) -> SpecialistPathway | None:
        for p in self.pathways:
            if p.pathway_id == pathway_id:
                return p
        return None
