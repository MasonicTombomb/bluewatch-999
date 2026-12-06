"""HM Coastguard-style station + unit schemas (Phase 13).

Gameplay model of the UK HM Coastguard: coastal stations with land
rovers, rescue boats and rescue helicopters. The module is
opt-in — the main York build never loads it unless
``config.modules.coastguard`` is True.

Not a real UK dispatch model — a Bluewatch gameplay extension.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from .geo import LatLon


class CoastguardAssetType(StrEnum):
    LAND_ROVER = "land_rover"
    RESCUE_BOAT = "rescue_boat"
    RESCUE_HELICOPTER = "rescue_helicopter"
    CLIFF_RESCUE_UNIT = "cliff_rescue_unit"


class CoastguardAsset(BaseModel):
    asset_id: str
    call_sign: str | None = None
    asset_type: CoastguardAssetType
    crew_minimum: int = Field(default=2, ge=1)


class CoastguardLocation(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)

    def as_latlon(self) -> LatLon:
        return LatLon(lat=self.latitude, lon=self.longitude)


class CoastguardStation(BaseModel):
    station_id: str
    name: str
    address: str | None = None
    location: CoastguardLocation
    assets: list[CoastguardAsset] = Field(min_length=1)
    notes: str | None = None

    @model_validator(mode="after")
    def _unique_assets(self) -> CoastguardStation:
        seen: set[str] = set()
        for a in self.assets:
            if a.asset_id in seen:
                raise ValueError(f"Duplicate coastguard asset {a.asset_id!r}")
            seen.add(a.asset_id)
        return self
