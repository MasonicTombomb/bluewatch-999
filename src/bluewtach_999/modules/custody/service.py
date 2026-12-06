"""CustodyService — live custody registry + occupancy (Phase 12)."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from ...app.config_manager import ConfigManager
from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import ArrestReason, FacilityType
from ...core.events import TOPIC_CUSTODY_BOOKED, TOPIC_CUSTODY_RELEASED
from ...core.models import CustodyFacility

_log = get_logger(__name__)


class CustodyError(Exception):
    pass


@dataclass
class CustodyService:
    config: ConfigManager
    event_bus: EventBus
    _facilities: dict[str, CustodyFacility] = field(default_factory=dict)
    _lock: threading.RLock = field(default_factory=threading.RLock, init=False)

    def load_all(self) -> None:
        for f in self.config.load_all("custody", CustodyFacility):
            self.register(f)
        _log.info("custody_loaded", count=len(self._facilities))

    def register(self, facility: CustodyFacility) -> None:
        with self._lock:
            if facility.facility_id in self._facilities:
                raise CustodyError(f"Duplicate custody {facility.facility_id!r}")
            self._facilities[facility.facility_id] = facility

    def all(self) -> list[CustodyFacility]:
        with self._lock:
            return list(self._facilities.values())

    def get(self, facility_id: str) -> CustodyFacility:
        try:
            return self._facilities[facility_id]
        except KeyError as err:
            raise CustodyError(f"Unknown custody {facility_id!r}") from err

    def suite_type_for_reason(self, reason: ArrestReason) -> FacilityType:
        if reason == ArrestReason.VULNERABLE:
            return FacilityType.MH_136
        if reason == ArrestReason.CHARGE_DIRECT:
            return FacilityType.CUSTODY_CHARGE
        return FacilityType.CUSTODY_CELL

    def book(
        self,
        facility_id: str,
        reason: ArrestReason = ArrestReason.STANDARD,
        *,
        juvenile: bool = False,
    ) -> None:
        facility = self.get(facility_id)
        suite_type = self.suite_type_for_reason(reason)
        suite = facility.suite(suite_type)
        if suite is None or suite.available == 0:
            # Fallback: standard cell at the same facility.
            suite = facility.suite(FacilityType.CUSTODY_CELL)
            if suite is None or suite.available == 0:
                raise CustodyError(
                    f"No suitable suite at {facility_id!r} for {reason!r}"
                )
            suite_type = FacilityType.CUSTODY_CELL
        if juvenile and not suite.accepts_juvenile:
            raise CustodyError(
                f"Suite {suite_type.value} at {facility_id!r} refuses juveniles"
            )
        suite.occupancy += 1
        self.event_bus.publish(
            TOPIC_CUSTODY_BOOKED,
            {
                "facility_id": facility_id,
                "suite": suite_type.value,
                "reason": reason.value,
                "occupancy": suite.occupancy,
                "capacity": suite.capacity,
            },
        )

    def release(self, facility_id: str, suite_type: FacilityType) -> None:
        facility = self.get(facility_id)
        suite = facility.suite(suite_type)
        if suite is None:
            return
        if suite.occupancy > 0:
            suite.occupancy -= 1
        self.event_bus.publish(
            TOPIC_CUSTODY_RELEASED,
            {
                "facility_id": facility_id,
                "suite": suite_type.value,
                "occupancy": suite.occupancy,
            },
        )
