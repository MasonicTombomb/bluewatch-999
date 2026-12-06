"""Per-service call-frequency profile (Phase 18).

A diurnal (24-hour) mean-rate profile the ``MissionGenerator`` samples
to decide how many calls to spawn per sim-tick. Values are calls per
hour at the peak of each hour slot; the generator applies Poisson
jitter via the ``SimulationRng``.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from ..enums import Service


class ServiceFrequency(BaseModel):
    """One service's 24-hour mean-rate profile.

    ``rate_by_hour`` is a list of 24 non-negative floats keyed on local
    sim-hour (0..23). Values are mean calls per hour.
    """

    service: Service
    rate_by_hour: list[float] = Field(min_length=24, max_length=24)
    mean_calls_per_day: float | None = None

    @model_validator(mode="after")
    def _non_negative(self) -> ServiceFrequency:
        for i, r in enumerate(self.rate_by_hour):
            if r < 0:
                raise ValueError(f"rate_by_hour[{i}] must be >= 0 (got {r})")
        return self

    def rate_at(self, hour: int) -> float:
        return float(self.rate_by_hour[hour % 24])


class CallFrequencyCatalogue(BaseModel):
    """Top-level document for ``data/config/call_frequencies.yaml``."""

    services: list[ServiceFrequency] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_services(self) -> CallFrequencyCatalogue:
        seen: set[Service] = set()
        for s in self.services:
            if s.service in seen:
                raise ValueError(f"Duplicate service frequency {s.service!r}")
            seen.add(s.service)
        return self

    def for_service(self, service: Service) -> ServiceFrequency | None:
        for s in self.services:
            if s.service == service:
                return s
        return None
