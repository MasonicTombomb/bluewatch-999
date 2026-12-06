"""Service-grade schemas (roadmap §9.1).

Real UK services sit their own grades on top of the shared Bluewatch
colour codes:

- Police run Grade 1 / 2 / 3 / Resolution-Without-Attendance.
- Ambulance run clinical categories C1..C5.
- Fire run initial / make pumps N / make aerials N / major incident.

Each grade maps to one of the existing :class:`ResponseLevel` modes so
the routing engine and driving-behaviour layer keep a single
run-time abstraction, and each carries its own target attendance
time and an optional ``major_incident`` flag that triggers formal
incident command (roadmap §9.3).

Writers fill in ``data/service_grades/<service>.yaml``.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from ..enums import ResponseLevel, Service


class ServiceGrade(BaseModel):
    """One grade within a service's grade catalogue."""

    grade_id: str
    display_name: str
    response_level: ResponseLevel
    target_attendance_seconds: int = Field(gt=0)
    driving_behaviour: str = Field(
        default="normal",
        description=(
            "Free-text label the integrator can later map to blue-light / "
            "warning-equipment behaviour. Phase 6 just records it; Phase "
            "11's traffic modifiers consume it."
        ),
    )
    major_incident: bool = Field(
        default=False,
        description="Grade automatically declares formal incident command.",
    )
    description: str | None = None


class ServiceGradeCatalogue(BaseModel):
    """Top-level document for ``data/service_grades/<service>.yaml``."""

    service: Service
    grades: list[ServiceGrade] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_grades(self) -> ServiceGradeCatalogue:
        seen: set[str] = set()
        for g in self.grades:
            if g.grade_id in seen:
                raise ValueError(f"Duplicate grade {g.grade_id!r}")
            seen.add(g.grade_id)
        return self

    def grade(self, grade_id: str) -> ServiceGrade:
        for g in self.grades:
            if g.grade_id == grade_id:
                return g
        raise KeyError(f"No grade {grade_id!r} in {self.service!r} catalogue")
