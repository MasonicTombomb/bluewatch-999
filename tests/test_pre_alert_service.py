"""PreAlertService — draft + send tests."""

from __future__ import annotations

from typing import Any

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import PathwayFlag, Service, UnitStatus
from bluewtach_999.core.events import (
    TOPIC_HOSPITAL_PRE_ALERT,
    TOPIC_INCIDENT_READY_FOR_TRANSPORT,
    TOPIC_PRE_ALERT_DRAFT,
    TOPIC_PRE_ALERT_SENT,
)
from bluewtach_999.core.models import (
    ClinicalAssessment,
    LatLon,
    Observations,
    Patient,
    Unit,
)
from bluewtach_999.core.models.vehicle import (
    VehicleDimensions,
    VehicleMass,
    VehiclePerformance,
    VehicleProfile,
)
from bluewtach_999.modules.clinical.assessment import ClinicalAssessmentService
from bluewtach_999.modules.clinical.pre_alert import PreAlertService
from bluewtach_999.modules.incidents.service import IncidentService
from bluewtach_999.modules.vehicles.units import UnitService


class _FakeOption:
    def __init__(self, hospital_id: str) -> None:
        self.hospital_id = hospital_id
        self.custody_id = None
        self.facility_type = None
        self.distance_m = 1.0
        self.reason = "stub"


class _FakeDestination:
    def __init__(self, hospital_id: str) -> None:
        self._pick = _FakeOption(hospital_id)

    def select_hospital(self, _loc: LatLon, _flag: PathwayFlag) -> _FakeOption:
        return self._pick


def _wire(hospital_id: str = "HOS-TEST") -> tuple[
    EventBus,
    IncidentService,
    UnitService,
    ClinicalAssessmentService,
    PreAlertService,
]:
    bus = EventBus()
    inc = IncidentService(event_bus=bus)
    units = UnitService(event_bus=bus)
    assess = ClinicalAssessmentService(event_bus=bus, incidents=inc)
    pre = PreAlertService(
        event_bus=bus,
        incidents=inc,
        units=units,
        destination=_FakeDestination(hospital_id),
        hospitals=None,
    )
    return bus, inc, units, assess, pre


def _profile() -> VehicleProfile:
    return VehicleProfile(
        vehicle_profile="dca",
        service=Service.AMBULANCE,
        category="double_crewed_ambulance",
        performance=VehiclePerformance(
            maximum_speed_kmh=140.0,
            acceleration_mps2=3.0,
            deceleration_mps2=5.0,
            turning_factor=0.7,
        ),
        dimensions=VehicleDimensions(length_m=6.0, width_m=2.2, height_m=2.8),
        mass=VehicleMass(tonnes=3.5),
    )


def _attach_unit(units: UnitService, unit_id: str) -> Unit:
    unit = Unit(
        unit_id=unit_id,
        service=Service.AMBULANCE,
        vehicle_profile=_profile(),
        home_station="test",
        location=LatLon(lat=53.96, lon=-1.08),
        status=UnitStatus.AVAILABLE,
    )
    units.register(unit)
    return unit


def test_auto_draft_fires_on_ready_for_transport() -> None:
    bus, inc, units, assess, _pre = _wire(hospital_id="HOS-STEMI")
    drafts: list[Any] = []
    bus.subscribe(TOPIC_PRE_ALERT_DRAFT, drafts.append)

    incident = inc.create(
        Service.AMBULANCE, LatLon(lat=53.96, lon=-1.08), "Chest pain"
    )
    incident.patient = Patient(age=68, sex="M", presenting_condition="chest pain")
    a = ClinicalAssessment.new(by_unit_id="AMB-01")
    a.observations = Observations(gcs=15, hr=102, sbp=138, dbp=82, rr=20, spo2=96)
    a.st_elevation = True
    assess.record(incident.incident_id, a)

    unit = _attach_unit(units, "AMB-01")
    unit.current_incident = incident.incident_id

    bus.publish(
        TOPIC_INCIDENT_READY_FOR_TRANSPORT,
        {"incident_id": incident.incident_id, "unit_id": unit.unit_id},
    )

    assert drafts, "pre_alert_draft must fire on ready_for_transport"
    draft = drafts[0]
    assert draft.hospital_id == "HOS-STEMI"
    assert draft.pathway_flag == PathwayFlag.STEMI
    assert "GCS 15" in draft.signs_summary
    assert "HR 102" in draft.signs_summary
    assert incident.pre_alert is not None
    assert incident.destination_hospital_id == "HOS-STEMI"


def test_send_fires_pre_alert_sent_and_hospital_pre_alert() -> None:
    bus, inc, _units, assess, pre = _wire(hospital_id="HOS-YRK")
    sent: list[Any] = []
    hospital_side: list[Any] = []
    bus.subscribe(TOPIC_PRE_ALERT_SENT, sent.append)
    bus.subscribe(TOPIC_HOSPITAL_PRE_ALERT, hospital_side.append)

    incident = inc.create(
        Service.AMBULANCE, LatLon(lat=53.96, lon=-1.08), "Stroke"
    )
    incident.patient = Patient(age=74, sex="F", presenting_condition="stroke")
    a = ClinicalAssessment.new(by_unit_id="AMB-02")
    a.observations = Observations(gcs=14)
    a.fast_positive = True
    assess.record(incident.incident_id, a)

    pre.draft_for_incident(incident.incident_id)
    final = pre.send(
        incident.incident_id,
        updates={"time_of_onset": "20 min ago", "treatment_given": "O2, IV access"},
    )
    assert final.time_of_onset == "20 min ago"
    assert final.pathway_flag == PathwayFlag.STROKE
    assert sent and hospital_side
    assert sent[0].hospital_id == "HOS-YRK"


def test_send_without_prior_draft_drafts_implicitly() -> None:
    _bus, inc, _units, _assess, pre = _wire(hospital_id="HOS-LGI")
    incident = inc.create(
        Service.AMBULANCE, LatLon(lat=53.96, lon=-1.08), "RTC"
    )
    incident.patient = Patient(pathway_flag=PathwayFlag.MAJOR_TRAUMA)
    final = pre.send(incident.incident_id)
    assert final.hospital_id == "HOS-LGI"
    assert incident.pre_alert is final
