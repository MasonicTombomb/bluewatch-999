"""HospitalService — live hospital registry + occupancy (Phase 12).

Owns every :class:`Hospital` loaded from ``data/hospitals/**``. Admit
/ discharge tick the per-facility occupancy and publish events the
destination picker and UI consume.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from ...app.config_manager import ConfigManager
from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import FacilityType
from ...core.events import (
    TOPIC_HOSPITAL_ADMITTED,
    TOPIC_HOSPITAL_DISCHARGED,
    TOPIC_HOSPITAL_DIVERT,
)
from ...core.models import Hospital

_log = get_logger(__name__)


class HospitalError(Exception):
    pass


@dataclass
class HospitalService:
    config: ConfigManager
    event_bus: EventBus
    _hospitals: dict[str, Hospital] = field(default_factory=dict)
    _lock: threading.RLock = field(default_factory=threading.RLock, init=False)

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load_all(self) -> None:
        for h in self.config.load_all("hospitals", Hospital):
            self.register(h)
        _log.info("hospitals_loaded", count=len(self._hospitals))

    def register(self, hospital: Hospital) -> None:
        with self._lock:
            if hospital.hospital_id in self._hospitals:
                raise HospitalError(f"Duplicate hospital {hospital.hospital_id!r}")
            self._hospitals[hospital.hospital_id] = hospital

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------

    def all(self) -> list[Hospital]:
        with self._lock:
            return list(self._hospitals.values())

    def get(self, hospital_id: str) -> Hospital:
        try:
            return self._hospitals[hospital_id]
        except KeyError as err:
            raise HospitalError(f"Unknown hospital {hospital_id!r}") from err

    def facilities_of(self, facility_type: FacilityType) -> list[Hospital]:
        with self._lock:
            return [h for h in self._hospitals.values() if h.has(facility_type)]

    # ------------------------------------------------------------------
    # Capacity
    # ------------------------------------------------------------------

    def admit(self, hospital_id: str, facility_type: FacilityType) -> None:
        hospital = self.get(hospital_id)
        facility = hospital.facility(facility_type)
        if facility is None:
            raise HospitalError(
                f"Hospital {hospital_id} has no {facility_type.value}"
            )
        was_capacity = facility.available
        facility.occupancy += 1
        self.event_bus.publish(
            TOPIC_HOSPITAL_ADMITTED,
            {
                "hospital_id": hospital_id,
                "facility_type": facility_type.value,
                "occupancy": facility.occupancy,
                "capacity": facility.capacity,
            },
        )
        if facility.available == 0 and was_capacity > 0:
            facility.divert = True
            self.event_bus.publish(
                TOPIC_HOSPITAL_DIVERT,
                {
                    "hospital_id": hospital_id,
                    "facility_type": facility_type.value,
                    "divert": True,
                },
            )
            _log.info(
                "hospital_on_divert",
                hospital_id=hospital_id,
                facility=facility_type.value,
            )

    def discharge(self, hospital_id: str, facility_type: FacilityType) -> None:
        hospital = self.get(hospital_id)
        facility = hospital.facility(facility_type)
        if facility is None:
            return
        if facility.occupancy > 0:
            facility.occupancy -= 1
        if facility.available > 0 and facility.divert:
            facility.divert = False
            self.event_bus.publish(
                TOPIC_HOSPITAL_DIVERT,
                {
                    "hospital_id": hospital_id,
                    "facility_type": facility_type.value,
                    "divert": False,
                },
            )
        self.event_bus.publish(
            TOPIC_HOSPITAL_DISCHARGED,
            {
                "hospital_id": hospital_id,
                "facility_type": facility_type.value,
                "occupancy": facility.occupancy,
                "capacity": facility.capacity,
            },
        )

    def set_divert(
        self, hospital_id: str, facility_type: FacilityType, divert: bool
    ) -> None:
        hospital = self.get(hospital_id)
        facility = hospital.facility(facility_type)
        if facility is None:
            return
        facility.divert = divert
        self.event_bus.publish(
            TOPIC_HOSPITAL_DIVERT,
            {
                "hospital_id": hospital_id,
                "facility_type": facility_type.value,
                "divert": divert,
            },
        )
