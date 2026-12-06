"""Phase 12 clinical assessment tests."""

from __future__ import annotations

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import PathwayFlag, Service
from bluewtach_999.core.models import (
    ClinicalAssessment,
    LatLon,
    Observations,
    Patient,
)
from bluewtach_999.modules.clinical.assessment import (
    ClinicalAssessmentService,
    infer_pathway,
)
from bluewtach_999.modules.incidents.service import IncidentService


def _bootstrap() -> tuple[IncidentService, ClinicalAssessmentService]:
    bus = EventBus()
    inc = IncidentService(event_bus=bus)
    cs = ClinicalAssessmentService(event_bus=bus, incidents=inc)
    return inc, cs


def test_gcs_low_flips_major_trauma() -> None:
    a = ClinicalAssessment.new(by_unit_id="AMB-01")
    a.observations = Observations(gcs=6)
    assert infer_pathway(a) == PathwayFlag.MAJOR_TRAUMA


def test_st_elevation_flips_stemi() -> None:
    a = ClinicalAssessment.new(by_unit_id="AMB-01")
    a.observations = Observations(gcs=15)
    a.st_elevation = True
    assert infer_pathway(a) == PathwayFlag.STEMI


def test_fast_positive_flips_stroke() -> None:
    a = ClinicalAssessment.new(by_unit_id="AMB-01")
    a.observations = Observations(gcs=15)
    a.fast_positive = True
    assert infer_pathway(a) == PathwayFlag.STROKE


def test_mechanism_flips_major_trauma() -> None:
    a = ClinicalAssessment.new(by_unit_id="AMB-01")
    a.observations = Observations(gcs=15)
    a.mechanism_of_injury = "fall from height"
    assert infer_pathway(a) == PathwayFlag.MAJOR_TRAUMA


def test_assessments_are_append_only_and_update_patient() -> None:
    inc, cs = _bootstrap()
    incident = inc.create(
        Service.AMBULANCE,
        LatLon(lat=53.96, lon=-1.08),
        "Chest pain",
    )
    incident.patient = Patient(presenting_condition="Chest pain")

    a1 = ClinicalAssessment.new(by_unit_id="AMB-YRK-01")
    a1.observations = Observations(gcs=15)
    cs.record(incident.incident_id, a1)

    a2 = ClinicalAssessment.new(by_unit_id="AMB-YRK-01")
    a2.observations = Observations(gcs=15)
    a2.st_elevation = True
    cs.record(incident.incident_id, a2)

    refreshed = inc.get(incident.incident_id)
    assert len(refreshed.clinical_assessments) == 2
    assert refreshed.clinical_assessments[0].revision == 1
    assert refreshed.clinical_assessments[1].revision == 2
    assert refreshed.clinical_assessments[-1].pathway_flag == PathwayFlag.STEMI
    assert refreshed.patient is not None
    assert refreshed.patient.pathway_flag == PathwayFlag.STEMI
