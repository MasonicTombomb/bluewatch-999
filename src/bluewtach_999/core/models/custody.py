"""Custody facility schema (Phase 12)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import BaseModel, Field, model_validator

from ..enums import ArrestReason, FacilityType
from .geo import LatLon


class CustodySuite(BaseModel):
    facility_type: FacilityType  # CUSTODY_CELL, CUSTODY_CHARGE, MH_136, FORENSIC_BAY
    display_name: str
    capacity: int = Field(ge=0)
    occupancy: int = Field(default=0, ge=0)
    accepts_reasons: list[ArrestReason] = Field(default_factory=list)
    accepts_juvenile: bool = False

    @property
    def available(self) -> int:
        return max(0, self.capacity - self.occupancy)


class CustodyLocation(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)

    def as_latlon(self) -> LatLon:
        return LatLon(lat=self.latitude, lon=self.longitude)


class CustodyFacility(BaseModel):
    facility_id: str
    name: str
    address: str | None = None
    location: CustodyLocation
    suites: list[CustodySuite] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_suite_types(self) -> CustodyFacility:
        seen: set[FacilityType] = set()
        for s in self.suites:
            if s.facility_type in seen:
                raise ValueError(
                    f"Custody {self.facility_id!r} duplicates suite "
                    f"{s.facility_type!r}"
                )
            seen.add(s.facility_type)
        return self

    def suite(self, facility_type: FacilityType) -> CustodySuite | None:
        for s in self.suites:
            if s.facility_type == facility_type:
                return s
        return None


@dataclass
class Detainee:
    name: str = ""
    arrest_reason: ArrestReason = ArrestReason.STANDARD
    juvenile: bool = False
    notes: str = ""
    arrested_at: datetime = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.arrested_at is None:
            self.arrested_at = datetime.now(UTC)
