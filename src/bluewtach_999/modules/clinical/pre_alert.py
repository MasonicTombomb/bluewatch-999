"""PreAlertService — ATMIST draft + send pipeline (Phase 12 UI pass).

Flow:

1. The dwell driver (or a manual trigger) fires ``incident.ready_for_transport``.
2. :meth:`draft_for_incident` builds a draft :class:`PreAlert` from
   the incident's latest :class:`ClinicalAssessment`, the patient
   and the destination picker's current best hospital.
3. The draft is stored on the incident and ``hospital.pre_alert_draft``
   fires so the UI can open a dialog.
4. The dispatcher (or the eventual radio terminal) finalises the
   draft and calls :meth:`send` — the committed pre-alert goes on
   ``hospital.pre_alert_sent`` and lands in the hospital service's
   logs.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import FacilityType, PathwayFlag
from ...core.events import (
    TOPIC_HOSPITAL_PRE_ALERT,
    TOPIC_INCIDENT_READY_FOR_TRANSPORT,
    TOPIC_PRE_ALERT_DRAFT,
    TOPIC_PRE_ALERT_SENT,
)
from ...core.models import PreAlert
from ..incidents.service import IncidentService
from ..vehicles.units import UnitService

_log = get_logger(__name__)


def _format_signs(assessment: Any) -> str:
    if assessment is None:
        return "—"
    obs = assessment.observations
    parts: list[str] = []
    if obs.gcs is not None:
        parts.append(f"GCS {obs.gcs}")
    if obs.hr is not None:
        parts.append(f"HR {obs.hr}")
    if obs.sbp is not None:
        parts.append(f"BP {obs.sbp}/{obs.dbp or '—'}")
    if obs.rr is not None:
        parts.append(f"RR {obs.rr}")
    if obs.spo2 is not None:
        parts.append(f"SpO₂ {obs.spo2}%")
    return ", ".join(parts) if parts else "no obs recorded"


@dataclass
class PreAlertService:
    event_bus: EventBus
    incidents: IncidentService
    units: UnitService
    destination: Any  # DestinationService (optional at test time)
    hospitals: Any  # HospitalService
    _auto_draft: bool = True

    def __post_init__(self) -> None:
        if self._auto_draft:
            self.event_bus.subscribe(
                TOPIC_INCIDENT_READY_FOR_TRANSPORT,
                self._on_ready_for_transport,
            )

    # ------------------------------------------------------------------
    # Draft
    # ------------------------------------------------------------------

    def _on_ready_for_transport(self, payload: object) -> None:
        if not isinstance(payload, dict):
            return
        incident_id = str(payload.get("incident_id", "") or "")
        unit_id = str(payload.get("unit_id", "") or "")
        if not incident_id or not unit_id:
            return
        # Dedupe: one pre-alert per incident, not one per on-scene unit.
        # If a draft already exists (or has been sent) the dispatcher
        # is already looking at one — don't fan out another dialog.
        try:
            incident = self.incidents.get(incident_id)
        except Exception:
            return
        if incident.pre_alert is not None:
            return
        try:
            self.draft_for_incident(incident_id, by_unit_id=unit_id)
        except Exception as err:
            _log.warning(
                "pre_alert_auto_draft_failed",
                incident_id=incident_id,
                error=str(err),
            )

    def draft_for_incident(
        self, incident_id: str, *, by_unit_id: str | None = None
    ) -> PreAlert:
        incident = self.incidents.get(incident_id)
        assessment = (
            incident.clinical_assessments[-1]
            if incident.clinical_assessments
            else None
        )
        patient = incident.patient
        pathway = (
            assessment.pathway_flag
            if assessment is not None
            else (patient.pathway_flag if patient else PathwayFlag.NONE)
        )

        hospital_id = incident.destination_hospital_id
        if hospital_id is None and self.destination is not None:
            unit = self.units.get(by_unit_id) if by_unit_id else None
            location = unit.location if unit is not None else incident.location
            option = self.destination.select_hospital(location, pathway)
            if option is not None and option.hospital_id is not None:
                hospital_id = option.hospital_id
                incident.destination_hospital_id = hospital_id

        signs = _format_signs(assessment)
        mechanism = (
            assessment.mechanism_of_injury
            if assessment is not None and assessment.mechanism_of_injury
            else "not stated"
        )
        presumptive = (
            assessment.presumptive
            if assessment is not None and assessment.presumptive
            else (patient.presenting_condition if patient else "unspecified")
        )
        draft = PreAlert(
            incident_id=incident_id,
            hospital_id=hospital_id or "",
            age=(patient.age if patient else None),
            sex=(patient.sex if patient else None),
            time_of_onset="unknown",
            mechanism=mechanism,
            injuries_or_condition=presumptive,
            signs_summary=signs,
            treatment_given="see assessment",
            pathway_flag=pathway,
        )
        incident.pre_alert = draft
        self.event_bus.publish(TOPIC_PRE_ALERT_DRAFT, draft)
        _log.info(
            "pre_alert_drafted",
            incident_id=incident_id,
            hospital_id=hospital_id,
            pathway=pathway.value,
        )
        return draft

    # ------------------------------------------------------------------
    # Send
    # ------------------------------------------------------------------

    def send(
        self, incident_id: str, updates: dict[str, Any] | None = None
    ) -> PreAlert:
        incident = self.incidents.get(incident_id)
        draft = incident.pre_alert
        if draft is None:
            draft = self.draft_for_incident(incident_id)
        final = replace(draft, sent_at=datetime.now(UTC))
        if updates:
            for key, value in updates.items():
                if hasattr(final, key):
                    setattr(final, key, value)
        incident.pre_alert = final
        self.event_bus.publish(TOPIC_PRE_ALERT_SENT, final)
        # Mirror the legacy hospital-side topic for any existing
        # subscriber.
        self.event_bus.publish(TOPIC_HOSPITAL_PRE_ALERT, final)
        _log.info(
            "pre_alert_sent",
            incident_id=incident_id,
            hospital_id=final.hospital_id,
            pathway=final.pathway_flag.value,
        )
        # Ensure the ED facility is also listed on the destination so the
        # UI can route to it without re-querying the picker.
        if (
            final.hospital_id
            and self.hospitals is not None
            and incident.destination_hospital_id is None
        ):
            incident.destination_hospital_id = final.hospital_id
        _ = FacilityType  # kept for future facility-attached pre-alerts
        return final
