"""Mountain Rescue team schemas (Phase 13).

Volunteer-team registry for wilderness / fell incidents, with a
``terrain`` tag so vehicles can be filtered by passable surface.
Gameplay model only — not a real UK MRT dispatch model.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from .geo import LatLon


class TerrainTag(StrEnum):
    ROAD = "road"
    TRACK = "track"
    FELL = "fell"
    MOOR = "moor"
    MOUNTAIN = "mountain"
    WATER = "water"
    CAVE = "cave"


class MountainRescueAsset(BaseModel):
    asset_id: str
    call_sign: str | None = None
    kind: str  # e.g. "land_rover", "stretcher_party", "sarloc_drone"
    crew_minimum: int = Field(default=2, ge=1)
    terrain: list[TerrainTag] = Field(default_factory=list)


class MountainRescueLocation(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)

    def as_latlon(self) -> LatLon:
        return LatLon(lat=self.latitude, lon=self.longitude)


class MountainRescueTeam(BaseModel):
    team_id: str
    name: str
    base_address: str | None = None
    base: MountainRescueLocation
    callout_area_notes: str | None = None
    assets: list[MountainRescueAsset] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_assets(self) -> MountainRescueTeam:
        seen: set[str] = set()
        for a in self.assets:
            if a.asset_id in seen:
                raise ValueError(f"Duplicate MRT asset {a.asset_id!r}")
            seen.add(a.asset_id)
        return self
