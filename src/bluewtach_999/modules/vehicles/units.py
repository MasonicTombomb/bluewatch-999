"""UnitService — registry + status-transition rules.

Status transitions are enforced centrally so no module can skip the mobilising
→ en_route → on_scene handshake. The service emits ``unit.status_changed``
events after every accepted transition.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import UnitStatus
from ...core.events import TOPIC_UNIT_STATUS_CHANGED, UnitStatusChanged
from ...core.models import Unit

_log = get_logger(__name__)


class UnitError(Exception):
    """Raised on invalid unit operations (unknown id, illegal transition)."""


# Allowed next-state transitions for the unit lifecycle. ``UNAVAILABLE`` and
# ``OUT_OF_SERVICE`` can be entered from any non-terminal state via a direct
# call — those are modelled as explicit ``force=True`` operations elsewhere,
# not part of the normal graph.
_ALLOWED: dict[UnitStatus, set[UnitStatus]] = {
    UnitStatus.AVAILABLE: {UnitStatus.ASSIGNED, UnitStatus.UNAVAILABLE, UnitStatus.OUT_OF_SERVICE},
    UnitStatus.ASSIGNED: {UnitStatus.MOBILISING, UnitStatus.AVAILABLE},
    UnitStatus.MOBILISING: {UnitStatus.EN_ROUTE, UnitStatus.AVAILABLE},
    UnitStatus.EN_ROUTE: {UnitStatus.ON_SCENE, UnitStatus.AVAILABLE},
    UnitStatus.ON_SCENE: {
        UnitStatus.TREATING,
        UnitStatus.AT_HOSPITAL,
        UnitStatus.RETURNING,
        UnitStatus.AVAILABLE,
        UnitStatus.TRANSPORTING_CUSTODY,
    },
    UnitStatus.TREATING: {UnitStatus.PACKAGED, UnitStatus.ON_SCENE},
    UnitStatus.PACKAGED: {UnitStatus.EN_ROUTE_HOSPITAL, UnitStatus.ON_SCENE},
    UnitStatus.EN_ROUTE_HOSPITAL: {UnitStatus.AT_HOSPITAL},
    UnitStatus.AT_HOSPITAL: {UnitStatus.HANDOVER, UnitStatus.RETURNING, UnitStatus.AVAILABLE},
    UnitStatus.HANDOVER: {UnitStatus.AVAILABLE, UnitStatus.RETURNING},
    UnitStatus.TRANSPORTING_CUSTODY: {UnitStatus.AT_CUSTODY},
    UnitStatus.AT_CUSTODY: {UnitStatus.BOOKED_OUT, UnitStatus.AVAILABLE},
    UnitStatus.BOOKED_OUT: {UnitStatus.AVAILABLE, UnitStatus.RETURNING},
    UnitStatus.RETURNING: {UnitStatus.AVAILABLE, UnitStatus.REFUELLING},
    UnitStatus.REFUELLING: {UnitStatus.AVAILABLE},
    UnitStatus.UNAVAILABLE: {UnitStatus.AVAILABLE},
    UnitStatus.OUT_OF_SERVICE: {UnitStatus.AVAILABLE},
}


@dataclass
class UnitService:
    event_bus: EventBus
    _units: dict[str, Unit] = field(default_factory=dict)

    def register(self, unit: Unit) -> None:
        if unit.unit_id in self._units:
            raise UnitError(f"Unit {unit.unit_id!r} is already registered")
        self._units[unit.unit_id] = unit
        _log.info("unit_registered", unit_id=unit.unit_id, service=str(unit.service))

    def get(self, unit_id: str) -> Unit:
        try:
            return self._units[unit_id]
        except KeyError as err:
            raise UnitError(f"Unknown unit {unit_id!r}") from err

    def all(self) -> list[Unit]:
        return list(self._units.values())

    def set_status(self, unit_id: str, new_status: UnitStatus, *, force: bool = False) -> None:
        unit = self.get(unit_id)
        if unit.status == new_status:
            return
        if not force and new_status not in _ALLOWED.get(unit.status, set()):
            raise UnitError(
                f"Illegal transition for {unit_id}: {unit.status} → {new_status}"
            )
        previous = unit.status
        unit.status = new_status
        self.event_bus.publish(
            TOPIC_UNIT_STATUS_CHANGED,
            UnitStatusChanged(unit_id=unit_id, previous=previous, current=new_status),
        )
        _log.info(
            "unit_status", unit_id=unit_id, previous=str(previous), current=str(new_status)
        )
