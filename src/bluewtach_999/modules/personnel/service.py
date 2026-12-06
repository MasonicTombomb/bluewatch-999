"""PersonnelService — roster loading, crew assignment, shift state (Phase 7).

Phase 7 keeps the semantics deliberately small:

- ``load_all`` walks ``data/personnel/<service>/<station>.yaml``.
- ``on_duty(station_id, service)`` returns the people currently
  rostered on duty at that station.
- ``assign_to_unit(unit_id, person_ids)`` places those people on a
  unit; the vehicle's ``crew_requirements.minimum`` map is checked and
  the unit's ``crew`` dict is rebuilt from role counts so the existing
  crew-gating logic works unchanged.
- ``release_from_unit(unit_id)`` clears assignments and empties the
  unit's crew dict.

Shift rotation and fatigue decay live on the sibling
:class:`~bluewtach_999.modules.simulation.shift_clock.ShiftClock`.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from ...app.config_manager import ConfigManager
from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import Service
from ...core.models import Person, PersonnelRoster
from ..vehicles.units import UnitError, UnitService

_log = get_logger(__name__)


class PersonnelError(Exception):
    pass


@dataclass
class PersonnelService:
    config: ConfigManager
    event_bus: EventBus
    units: UnitService

    _personnel: dict[str, Person] = field(default_factory=dict)

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load_all(self) -> None:
        """Walk ``data/personnel/`` and register every roster found."""
        rosters = self.config.load_all("personnel", PersonnelRoster)
        for roster in rosters:
            for person in roster.personnel:
                if person.person_id in self._personnel:
                    raise PersonnelError(
                        f"Duplicate person_id {person.person_id!r}"
                    )
                self._personnel[person.person_id] = person
        _log.info("personnel_loaded", count=len(self._personnel))

    def register(self, person: Person) -> None:
        if person.person_id in self._personnel:
            raise PersonnelError(f"Duplicate person_id {person.person_id!r}")
        self._personnel[person.person_id] = person

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------

    def get(self, person_id: str) -> Person:
        try:
            return self._personnel[person_id]
        except KeyError as err:
            raise PersonnelError(f"Unknown person {person_id!r}") from err

    def all(self) -> list[Person]:
        return list(self._personnel.values())

    def on_duty(
        self, station_id: str | None = None, service: Service | None = None
    ) -> list[Person]:
        return [
            p
            for p in self._personnel.values()
            if p.on_duty
            and (station_id is None or p.home_station == station_id)
            and (service is None or p.service == service)
        ]

    def for_unit(self, unit_id: str) -> list[Person]:
        return [p for p in self._personnel.values() if p.assigned_unit_id == unit_id]

    # ------------------------------------------------------------------
    # Crew assignment
    # ------------------------------------------------------------------

    def assign_to_unit(self, unit_id: str, person_ids: list[str]) -> None:
        """Place the given people on ``unit_id``.

        Raises :class:`PersonnelError` if any person is off duty, wrong
        service, or already on another unit. Rebuilds the unit's
        ``crew`` role-count dict from the newly assigned people.
        """
        try:
            unit = self.units.get(unit_id)
        except UnitError as err:
            raise PersonnelError(str(err)) from err

        people: list[Person] = []
        for pid in person_ids:
            person = self.get(pid)
            if not person.on_duty:
                raise PersonnelError(f"{pid} is off duty")
            if person.service != unit.service:
                raise PersonnelError(
                    f"{pid} is {person.service}, cannot crew a {unit.service} unit"
                )
            if person.assigned_unit_id and person.assigned_unit_id != unit_id:
                raise PersonnelError(
                    f"{pid} is already assigned to {person.assigned_unit_id}"
                )
            people.append(person)

        # Release the current crew first so role counts start fresh.
        self.release_from_unit(unit_id)
        for person in people:
            person.assigned_unit_id = unit_id
        self._rebuild_unit_crew(unit_id)
        _log.info(
            "personnel_assigned",
            unit_id=unit_id,
            count=len(people),
            missing_roles=unit.unavailability_reason,
        )

    def release_from_unit(self, unit_id: str) -> None:
        try:
            unit = self.units.get(unit_id)
        except UnitError as err:
            raise PersonnelError(str(err)) from err
        for person in self._personnel.values():
            if person.assigned_unit_id == unit_id:
                person.assigned_unit_id = None
        unit.crew = {}
        _log.info("personnel_released", unit_id=unit_id)

    # ------------------------------------------------------------------
    # Qualification + shift mutation
    # ------------------------------------------------------------------

    def remove_qualification(self, person_id: str, tag: str) -> None:
        person = self.get(person_id)
        person.qualifications = [q for q in person.qualifications if q != tag]
        if person.assigned_unit_id:
            self._rebuild_unit_crew(person.assigned_unit_id)

    def add_qualification(self, person_id: str, tag: str) -> None:
        person = self.get(person_id)
        if tag not in person.qualifications:
            person.qualifications.append(tag)
        if person.assigned_unit_id:
            self._rebuild_unit_crew(person.assigned_unit_id)

    def set_on_duty(self, person_id: str, on_duty: bool) -> None:
        person = self.get(person_id)
        person.on_duty = on_duty
        if not on_duty and person.assigned_unit_id:
            unit_id = person.assigned_unit_id
            person.assigned_unit_id = None
            self._rebuild_unit_crew(unit_id)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _rebuild_unit_crew(self, unit_id: str) -> None:
        unit = self.units.get(unit_id)
        counts: defaultdict[str, int] = defaultdict(int)
        for person in self.for_unit(unit_id):
            # Qualifications gate the role count. If the vehicle demands a
            # qualification the person lacks, the person doesn't count
            # toward that role.
            required_quals = set(
                unit.vehicle_profile.crew_requirements.qualifications_required
            )
            if required_quals and not required_quals.issubset(
                set(person.qualifications)
            ):
                continue
            counts[person.crew_role] += 1
        unit.crew = dict(counts)
