"""Hospital schema (Phase 12).

A hospital owns N :class:`HospitalFacility` records. Each facility
has a capacity and a runtime occupancy counter. A facility at or
over capacity reports a divert flag; the destination picker drops
diverted facilities.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from ..enums import FacilityType
from .geo import LatLon


class HospitalFacility(BaseModel):
    facility_type: FacilityType
    display_name: str
    capacity: int = Field(ge=0)
    occupancy: int = Field(default=0, ge=0)
    mean_turnaround_min: int = Field(default=30, gt=0)
    divert: bool = False

    @property
    def available(self) -> int:
        return max(0, self.capacity - self.occupancy)

    @property
    def utilisation(self) -> float:
        if self.capacity == 0:
            return 1.0
        return min(1.0, self.occupancy / self.capacity)


class HospitalLocation(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)

    def as_latlon(self) -> LatLon:
        return LatLon(lat=self.latitude, lon=self.longitude)


class Hospital(BaseModel):
    hospital_id: str
    name: str
    address: str | None = None
    location: HospitalLocation
    catchment_notes: str | None = None
    facilities: list[HospitalFacility] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_facility_types(self) -> Hospital:
        seen: set[FacilityType] = set()
        for f in self.facilities:
            if f.facility_type in seen:
                raise ValueError(
                    f"Hospital {self.hospital_id!r} duplicates facility "
                    f"{f.facility_type!r}"
                )
            seen.add(f.facility_type)
        return self

    def has(self, facility_type: FacilityType) -> bool:
        return any(f.facility_type == facility_type for f in self.facilities)

    def facility(self, facility_type: FacilityType) -> HospitalFacility | None:
        for f in self.facilities:
            if f.facility_type == facility_type:
                return f
        return None
