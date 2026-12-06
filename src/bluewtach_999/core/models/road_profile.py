"""Road profile schema: baseline speeds per OSM highway class."""

from __future__ import annotations

from pydantic import BaseModel, Field


class HighwayProfile(BaseModel):
    baseline_speed_kmh: float = Field(gt=0)
    urban_speed_kmh: float = Field(gt=0)


class RoadProfiles(BaseModel):
    profiles: dict[str, HighwayProfile]
    urban_default_multiplier: float = 1.0
    default_junction_penalty_s: float = 0.0

    def speed_kmh(self, highway: str, *, urban: bool) -> float:
        """Return the baseline speed for an OSM ``highway`` tag value.

        Unknown classifications fall back to ``service`` to keep routing safe:
        we'd rather undershoot than teleport a vehicle down an invisible road.
        """
        profile = self.profiles.get(highway) or self.profiles.get("service")
        if profile is None:
            return 15.0
        return profile.urban_speed_kmh if urban else profile.baseline_speed_kmh
