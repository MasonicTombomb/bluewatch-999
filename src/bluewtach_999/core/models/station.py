"""Station schema loaded from ``data/stations/<service>/<id>.yaml``."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..enums import Service
from .geo import LatLon


class StationLocation(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)

    def as_latlon(self) -> LatLon:
        return LatLon(lat=self.latitude, lon=self.longitude)


class StationFacilities(BaseModel):
    vehicle_bays: int = Field(ge=0, default=0)
    crew_rooms: bool = False
    cells: bool = False
    workshop: bool = False
    fuel_point: bool = False
    washdown_bay: bool = False
    training_tower: bool = False


class StationUnitSpec(BaseModel):
    """YAML entry pairing a unit id with the catalogue vehicle profile it uses."""

    unit_id: str
    vehicle_profile: str
    call_sign: str | None = None
    crew: dict[str, int] = Field(default_factory=dict)


class Station(BaseModel):
    station_id: str
    name: str
    service: Service
    address: str | None = None
    location: StationLocation
    facilities: StationFacilities = Field(default_factory=StationFacilities)
    units: list[StationUnitSpec] = Field(default_factory=list)
    notes: str | None = None
