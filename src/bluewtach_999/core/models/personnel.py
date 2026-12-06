"""Personnel schemas (roadmap §10 / Phase 7).

A person is the atomic crewable resource: they have a service, home
station, rank, crew role (the key used by a ``VehicleProfile`` in its
``crew_requirements.minimum`` map), qualifications, a shift pattern
and an optional current fatigue counter.

Writers fill in ``data/personnel/<service>/<station>.yaml`` — one roster
per station — using the mild schema below.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from ..enums import Service


class ShiftType(StrEnum):
    DAY = "day"
    NIGHT = "night"
    EARLY = "early"
    LATE = "late"
    ROTATING_4_ON_4_OFF = "4_on_4_off"
    ON_CALL = "on_call"


class Qualification(BaseModel):
    """One certified qualification a person holds (e.g. ``afo``, ``paramedic``).

    Phase 7 only needs a string tag and an optional expiry; the formal
    syllabus/exam model lives in a future training module.
    """

    tag: str
    description: str | None = None


class ShiftPattern(BaseModel):
    """Describes when a person is on duty.

    Phase 7's clock is static — ``on_duty`` on the person drives
    availability. The ``ShiftClock`` worker can rotate people against
    this pattern once the ``simulation.shifts`` flag is on.
    """

    shift_id: str
    shift_type: ShiftType = ShiftType.DAY
    start_hour: int = Field(ge=0, le=23, default=7)
    duration_hours: int = Field(ge=1, le=24, default=12)


class Fatigue(BaseModel):
    """Simple hours-on-duty counter (roadmap §10.4).

    ``flagged_over_hours`` is the gameplay threshold past which dispatch
    surfaces a warning; the real counter lives on the runtime Person
    (see :attr:`Person.hours_on_duty`).
    """

    flagged_over_hours: float = Field(default=10.0, ge=0)


class Person(BaseModel):
    """One member of staff — runtime mutation is done through
    :class:`PersonnelService`."""

    person_id: str
    display_name: str
    service: Service
    rank: str  # free string so validation can defer to the rank enum per service
    crew_role: str = Field(
        description=(
            "Key used by VehicleProfile.crew_requirements.minimum. "
            "Examples: firefighter, paramedic, ecsw, officers, sergeant, "
            "crew_manager, authorised_firearms_officer, dog_handler, "
            "motorcycle_rider, hazmat_technician, officer."
        )
    )
    home_station: str
    on_duty: bool = True
    qualifications: list[str] = Field(default_factory=list)
    shift: ShiftPattern | None = None
    fatigue: Fatigue = Field(default_factory=Fatigue)
    hours_on_duty: float = 0.0
    notes: str | None = None

    assigned_unit_id: str | None = None

    @model_validator(mode="after")
    def _non_empty_id(self) -> Person:
        if not self.person_id:
            raise ValueError("person_id must be non-empty")
        return self


class PersonnelRoster(BaseModel):
    """Top-level document for ``data/personnel/<service>/<file>.yaml``."""

    service: Service
    station_id: str
    personnel: list[Person] = Field(min_length=1)

    @model_validator(mode="after")
    def _cross_check(self) -> PersonnelRoster:
        seen: set[str] = set()
        for p in self.personnel:
            if p.person_id in seen:
                raise ValueError(f"Duplicate person_id {p.person_id!r}")
            seen.add(p.person_id)
            if p.service != self.service:
                raise ValueError(
                    f"Person {p.person_id!r} service {p.service!r} does not match "
                    f"roster service {self.service!r}"
                )
            if p.home_station != self.station_id:
                raise ValueError(
                    f"Person {p.person_id!r} home_station {p.home_station!r} does "
                    f"not match roster station {self.station_id!r}"
                )
        return self
