"""Phase 12 destination picker tests.

Exercise the picker on the shipped catalogue so routing + specialist
rules behave together.
"""

from __future__ import annotations

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import ArrestReason, FacilityType, PathwayFlag
from bluewtach_999.core.models import LatLon
from bluewtach_999.modules.custody.service import CustodyService
from bluewtach_999.modules.dispatch.destination import DestinationService
from bluewtach_999.modules.hospitals.service import HospitalService


def _bootstrap() -> DestinationService:
    cfg = ConfigManager()
    bus = EventBus()
    hospitals = HospitalService(config=cfg, event_bus=bus)
    hospitals.load_all()
    custody = CustodyService(config=cfg, event_bus=bus)
    custody.load_all()
    picker = DestinationService(
        config=cfg, hospitals=hospitals, custody=custody
    )
    picker.load()
    return picker


def test_stroke_routes_to_hasu_even_if_further_than_a_non_hasu_ed() -> None:
    picker = _bootstrap()
    # York Minster — a central-York point. York Hospital has an HASU
    # and is close; the picker should prefer it over LGI which is
    # further and larger.
    point = LatLon(lat=53.962, lon=-1.080)
    option = picker.select_hospital(point, PathwayFlag.STROKE)
    assert option is not None
    assert option.facility_type == FacilityType.HASU
    assert option.hospital_id == "HOS-YRK-YORK"


def test_major_trauma_bypasses_local_ed_for_mtc() -> None:
    picker = _bootstrap()
    point = LatLon(lat=53.962, lon=-1.080)
    option = picker.select_hospital(point, PathwayFlag.MAJOR_TRAUMA)
    assert option is not None
    assert option.facility_type == FacilityType.MTC


def test_stemi_routes_to_pci() -> None:
    picker = _bootstrap()
    point = LatLon(lat=53.962, lon=-1.080)
    option = picker.select_hospital(point, PathwayFlag.STEMI)
    assert option is not None
    assert option.facility_type == FacilityType.PCI


def test_mtc_fully_booked_falls_back_to_next_mtc() -> None:
    picker = _bootstrap()
    # Fill LGI's MTC bay — the nearer MTC.
    for _ in range(3):
        picker.hospitals.admit("HOS-LDS-LGI", FacilityType.MTC)
    point = LatLon(lat=53.962, lon=-1.080)
    option = picker.select_hospital(point, PathwayFlag.MAJOR_TRAUMA)
    assert option is not None
    assert option.facility_type == FacilityType.MTC
    assert option.hospital_id == "HOS-MBR-JCU"


def test_all_specialist_facilities_full_falls_back_to_ed() -> None:
    picker = _bootstrap()
    for hid in ("HOS-LDS-LGI", "HOS-MBR-JCU"):
        for _ in range(10):
            picker.hospitals.admit(hid, FacilityType.MTC)
    point = LatLon(lat=53.962, lon=-1.080)
    option = picker.select_hospital(point, PathwayFlag.MAJOR_TRAUMA)
    assert option is not None
    assert option.facility_type == FacilityType.ED
    assert "fallback ed" in option.reason.lower()


def test_custody_vulnerable_routes_to_136_suite() -> None:
    picker = _bootstrap()
    point = LatLon(lat=53.962, lon=-1.080)
    option = picker.select_custody(point, ArrestReason.VULNERABLE)
    assert option is not None
    assert option.facility_type == FacilityType.MH_136
    assert option.custody_id == "CUS-YRK-FUL"


def test_custody_standard_routes_to_cell() -> None:
    picker = _bootstrap()
    point = LatLon(lat=53.962, lon=-1.080)
    option = picker.select_custody(point, ArrestReason.STANDARD)
    assert option is not None
    assert option.facility_type == FacilityType.CUSTODY_CELL
    assert option.custody_id == "CUS-YRK-FUL"
