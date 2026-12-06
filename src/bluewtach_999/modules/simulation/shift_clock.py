"""ShiftClock — rotate personnel on/off duty against YAML shift patterns.

Phase 7 keeps the clock simple: on each sim tick it advances every
on-duty person's ``hours_on_duty`` counter, and (when the shifts flag
is on) flips ``on_duty`` based on the current sim-hour versus the
person's :class:`ShiftPattern`.

The real-world simulation clock drives this via ``on_tick``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from ...app.logging_manager import get_logger
from ..personnel.service import PersonnelService

_log = get_logger(__name__)


@dataclass
class ShiftClock:
    personnel: PersonnelService
    enabled: bool = False
    _sim_elapsed_s: float = field(default=0.0, init=False)

    def on_tick(self, dt_s: float) -> None:
        self._sim_elapsed_s += dt_s
        # Fatigue counter advances for everyone currently on duty, even
        # when shift rotation is off.
        delta_hours = dt_s / 3600.0
        for person in self.personnel.all():
            if person.on_duty:
                person.hours_on_duty += delta_hours
        if not self.enabled:
            return
        sim_hour = int(self._sim_elapsed_s / 3600.0) % 24
        for person in self.personnel.all():
            if person.shift is None:
                continue
            start = person.shift.start_hour
            end = (start + person.shift.duration_hours) % 24
            on = (
                start <= sim_hour < end
                if start < end
                else sim_hour >= start or sim_hour < end
            )
            if on != person.on_duty:
                self.personnel.set_on_duty(person.person_id, on)

    def reset_fatigue(self, person_id: str) -> None:
        person = self.personnel.get(person_id)
        person.hours_on_duty = 0.0

    def over_fatigued(self) -> list[str]:
        return [
            p.person_id
            for p in self.personnel.all()
            if p.hours_on_duty > p.fatigue.flagged_over_hours
        ]

    @property
    def sim_elapsed(self) -> timedelta:
        return timedelta(seconds=self._sim_elapsed_s)
