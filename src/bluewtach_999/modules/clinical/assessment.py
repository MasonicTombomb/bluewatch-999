"""ClinicalAssessmentService — record on-scene assessment + infer pathway.

Phase 12 keeps the inference rules simple and auditable:

- GCS ≤ 8 or a flagged mechanism → `major_trauma`.
- Explicit ST-elevation → `stemi`.
- FAST-positive → `stroke`.
- Otherwise honour the ``pathway_flag`` the caller set (or `NONE`).

Assessments are append-only: each save creates a new revision
appended to the incident's ``clinical_assessments`` list.
"""

from __future__ import annotations

from dataclasses import dataclass

from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import PathwayFlag
from ...core.events import TOPIC_CLINICAL_ASSESSMENT
from ...core.models import ClinicalAssessment
from ..incidents.service import IncidentService

_log = get_logger(__name__)


_MAJOR_TRAUMA_MECHANISMS = {
    "high-speed rtc",
    "high speed rtc",
    "penetrating",
    "fall from height",
    "crush",
    "entrapment",
}


def infer_pathway(assessment: ClinicalAssessment) -> PathwayFlag:
    """Pure function — derives a pathway flag from the raw fields."""
    obs = assessment.observations
    gcs = obs.gcs if obs.gcs is not None else 15
    mech = assessment.mechanism_of_injury.casefold()
    if (
        gcs <= 8
        or any(m in mech for m in _MAJOR_TRAUMA_MECHANISMS)
        or not assessment.airway_ok
    ):
        return PathwayFlag.MAJOR_TRAUMA
    if assessment.st_elevation:
        return PathwayFlag.STEMI
    if assessment.fast_positive:
        return PathwayFlag.STROKE
    return assessment.pathway_flag


@dataclass
class ClinicalAssessmentService:
    event_bus: EventBus
    incidents: IncidentService

    def record(self, incident_id: str, assessment: ClinicalAssessment) -> ClinicalAssessment:
        incident = self.incidents.get(incident_id)
        revision = len(incident.clinical_assessments) + 1
        assessment.revision = revision
        assessment.pathway_flag = infer_pathway(assessment)
        incident.clinical_assessments.append(assessment)
        # Patient inherits the latest pathway flag so the destination
        # picker sees it without consulting the assessment stack.
        if incident.patient is not None:
            incident.patient.pathway_flag = assessment.pathway_flag
        self.event_bus.publish(
            TOPIC_CLINICAL_ASSESSMENT,
            {
                "incident_id": incident_id,
                "revision": revision,
                "pathway": assessment.pathway_flag.value,
            },
        )
        _log.info(
            "clinical_assessment_recorded",
            incident_id=incident_id,
            revision=revision,
            pathway=assessment.pathway_flag.value,
        )
        return assessment

    def latest(self, incident_id: str) -> ClinicalAssessment | None:
        incident = self.incidents.get(incident_id)
        return incident.clinical_assessments[-1] if incident.clinical_assessments else None
