"""Phase 12 hospital + custody occupancy tests."""

from __future__ import annotations

from typing import Any

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import ArrestReason, FacilityType
from bluewtach_999.core.events import (
    TOPIC_CUSTODY_BOOKED,
    TOPIC_HOSPITAL_ADMITTED,
    TOPIC_HOSPITAL_DISCHARGED,
    TOPIC_HOSPITAL_DIVERT,
)
from bluewtach_999.modules.custody.service import CustodyService
from bluewtach_999.modules.hospitals.service import HospitalService


def test_admit_discharge_round_trips() -> None:
    bus = EventBus()
    svc = HospitalService(config=ConfigManager(), event_bus=bus)
    svc.load_all()
    admitted: list[Any] = []
    discharged: list[Any] = []
    bus.subscribe(TOPIC_HOSPITAL_ADMITTED, admitted.append)
    bus.subscribe(TOPIC_HOSPITAL_DISCHARGED, discharged.append)

    h = svc.get("HOS-YRK-YORK")
    ed = h.facility(FacilityType.ED)
    assert ed is not None
    before = ed.occupancy
    svc.admit("HOS-YRK-YORK", FacilityType.ED)
    assert ed.occupancy == before + 1
    assert admitted
    svc.discharge("HOS-YRK-YORK", FacilityType.ED)
    assert ed.occupancy == before
    assert discharged


def test_hitting_capacity_flips_divert() -> None:
    bus = EventBus()
    svc = HospitalService(config=ConfigManager(), event_bus=bus)
    svc.load_all()
    diverts: list[Any] = []
    bus.subscribe(TOPIC_HOSPITAL_DIVERT, diverts.append)

    h = svc.get("HOS-LDS-LGI")
    mtc = h.facility(FacilityType.MTC)
    assert mtc is not None
    for _ in range(mtc.capacity):
        svc.admit("HOS-LDS-LGI", FacilityType.MTC)
    assert mtc.divert is True
    assert diverts

    svc.discharge("HOS-LDS-LGI", FacilityType.MTC)
    assert mtc.divert is False


def test_custody_book_increments_and_fires_event() -> None:
    bus = EventBus()
    svc = CustodyService(config=ConfigManager(), event_bus=bus)
    svc.load_all()
    booked: list[Any] = []
    bus.subscribe(TOPIC_CUSTODY_BOOKED, booked.append)

    svc.book("CUS-YRK-FUL", ArrestReason.STANDARD)
    facility = svc.get("CUS-YRK-FUL")
    cell = facility.suite(FacilityType.CUSTODY_CELL)
    assert cell is not None
    assert cell.occupancy == 1
    assert booked
