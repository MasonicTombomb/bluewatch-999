"""Region schema loaded from data/regions/<id>/region.yaml."""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator


class BoundingBox(BaseModel):
    north: float = Field(gt=-90, lt=90)
    south: float = Field(gt=-90, lt=90)
    east: float = Field(gt=-180, lt=180)
    west: float = Field(gt=-180, lt=180)

    @model_validator(mode="after")
    def _ordered(self) -> BoundingBox:
        if self.north <= self.south:
            raise ValueError("north must exceed south")
        if self.east <= self.west:
            raise ValueError("east must exceed west")
        return self


class DefaultView(BaseModel):
    latitude: float
    longitude: float
    zoom: float = Field(ge=0, le=22)


class Region(BaseModel):
    region_id: str
    display_name: str
    country: str

    place_name: str | None = None
    bbox: BoundingBox
    default_view: DefaultView

    urban_boundary: BoundingBox | None = None
    road_profile_overrides: dict[str, dict[str, float]] = Field(default_factory=dict)
