"""Pydantic schemas for priority bands and service-code catalogues.

- ``PriorityBand`` describes one P1..P5 band with its default response
  level and target attendance time (loaded from
  ``data/config/priorities.yaml``).
- ``ServiceCode`` describes one Bluewatch colour code
  (``AMB RED``, ``FIRE ORANGE``, ``POL PURPLE``…) with the resources
  dispatch should *recommend*, per priority band, when the code is
  attached to an incident.
- ``ServiceCodeCatalogue`` is the top-level document authors fill in
  under ``data/codes/<service>/<code>.yaml``.

Every colour code carries a ``disclaimer`` string so the UI can surface
the "Bluewatch classification — not a real UK dispatch code" caveat
without wiring any text into Python.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from ..enums import Priority, ResponseLevel, Service

DEFAULT_DISCLAIMER = (
    "Bluewatch classification — not a real UK dispatch code."
)


class PriorityBand(BaseModel):
    """One priority band: P1 is the most urgent, P5 the least."""

    priority: Priority
    display_name: str
    response_level: ResponseLevel
    target_response_seconds: int = Field(gt=0)
    description: str | None = None


class PriorityCatalogue(BaseModel):
    """Top-level document for ``data/config/priorities.yaml``."""

    bands: list[PriorityBand] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_priorities(self) -> PriorityCatalogue:
        seen = set()
        for b in self.bands:
            if b.priority in seen:
                raise ValueError(f"Duplicate priority band {b.priority}")
            seen.add(b.priority)
        return self

    def band(self, priority: Priority) -> PriorityBand:
        for b in self.bands:
            if b.priority == priority:
                return b
        raise KeyError(f"No band defined for priority {priority!r}")


class PriorityResources(BaseModel):
    """Vehicle categories to recommend at a given priority band.

    Keys of ``required`` / ``preferred`` are vehicle ``category`` names
    (see ``VehicleProfile.category``); values are the number of units
    dispatch should try to send.
    """

    required: dict[str, int] = Field(default_factory=dict)
    preferred: dict[str, int] = Field(default_factory=dict)


class ServiceCode(BaseModel):
    """One Bluewatch colour code within a service catalogue."""

    code: str
    colour: str
    display_name: str
    service: Service
    description: str | None = None
    disclaimer: str = DEFAULT_DISCLAIMER
    capabilities_required: list[str] = Field(default_factory=list)
    capabilities_preferred: list[str] = Field(default_factory=list)
    resources_by_priority: dict[Priority, PriorityResources] = Field(
        default_factory=dict
    )

    def resources_for(self, priority: Priority) -> PriorityResources:
        if priority in self.resources_by_priority:
            return self.resources_by_priority[priority]
        return PriorityResources()


class ServiceCodeCatalogue(BaseModel):
    """Top-level document for ``data/codes/<service>/<file>.yaml``."""

    service: Service
    codes: list[ServiceCode] = Field(min_length=1)

    @model_validator(mode="after")
    def _service_matches(self) -> ServiceCodeCatalogue:
        for c in self.codes:
            if c.service != self.service:
                raise ValueError(
                    f"Code {c.code!r} declares service {c.service!r} "
                    f"but catalogue is {self.service!r}"
                )
        return self

    @model_validator(mode="after")
    def _unique_codes(self) -> ServiceCodeCatalogue:
        seen = set()
        for c in self.codes:
            if c.code in seen:
                raise ValueError(f"Duplicate code {c.code!r}")
            seen.add(c.code)
        return self
