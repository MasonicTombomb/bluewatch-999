"""Incident hotspot catalogue (Phase 18).

A weighted pool of plausible call locations per region + service. The
``MissionGenerator`` samples from this pool to seed a generated call.
Points are a loose shape — a city-centre cluster, arterials, estates —
not a full land-use polygon map.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from ..enums import Service
from .geo import LatLon


class Hotspot(BaseModel):
    """One weighted point in the hotspot pool."""

    name: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    weight: float = Field(default=1.0, gt=0)
    service_affinity: list[Service] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)

    def as_latlon(self) -> LatLon:
        return LatLon(lat=self.latitude, lon=self.longitude)


class HotspotCatalogue(BaseModel):
    """Top-level document for ``data/incident_hotspots/<region>.yaml``."""

    region: str
    hotspots: list[Hotspot] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_names(self) -> HotspotCatalogue:
        seen: set[str] = set()
        for h in self.hotspots:
            if h.name in seen:
                raise ValueError(f"Duplicate hotspot name {h.name!r}")
            seen.add(h.name)
        return self

    def for_service(self, service: Service) -> list[Hotspot]:
        """Hotspots whose ``service_affinity`` includes ``service``.

        A hotspot with no affinity is a generic location and matches
        every service.
        """
        return [
            h
            for h in self.hotspots
            if not h.service_affinity or service in h.service_affinity
        ]
