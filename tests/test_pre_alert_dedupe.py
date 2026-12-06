"""Phase 12 polish — pre-alert dedupe.

Multiple on-scene units firing ``incident.ready_for_transport`` for
the same incident must not produce one pre-alert draft per unit.
"""

from __future__ import annotations

from datetime import UTC, datetime

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import PathwayFlag, Service, UnitStatus
from bluewtach_999.core.events import (
    TOPIC_INCIDENT_READY_FOR_TRANSPORT,
    TOPIC_PRE_ALERT_DRAFT,
)
from bluewtach_999.core.models import (
    ClinicalAssessment,
    LatLon,
    Observations,
    Patient,
    Unit,
)
from bluewtach_999.core.models.vehicle import (
    CrewRequirement,
    VehicleDimensions,
    VehicleMass,
    VehiclePerformance,
    VehicleProfile,
)
from bluewtach_999.modules.clinical.pre_alert import PreAlertService
from bluewtach_999.modules.incidents.service import IncidentService
from bluewtach_999.modules.vehicles.units import UnitService


def _unit(uid: str) -> Unit:
    return Unit(
        unit_id=uid,
        service=Service.AMBULANCE,
        vehicle_profile=VehicleProfile(
            vehicle_profile=uid,
            service=Service.AMBULANCE,
            category="double_crewed_ambulance",
            performance=VehiclePerformance(
                maximum_speed_kmh=120.0,
                acceleration_mps2=3.0,
                deceleration_mps2=5.0,
                turning_factor=0.7,
            ),
            dimensions=VehicleDimensions(length_m=7.0, width_m=2.4, height_m=3.0),
            mass=VehicleMass(tonnes=5.0),
            crew_requirements=CrewRequirement(),
        ),
        home_station="york-hazel",
        location=LatLon(lat=53.96, lon=-1.08),
        status=UnitStatus.ON_SCENE,
    )


def test_multiple_units_ready_fires_one_draft_per_incident() -> None:
    bus = EventBus()
    incidents = IncidentService(event_bus=bus)
    units = UnitService(event_bus=bus)
    units.register(_unit("dca-1"))
    units.register(_unit("rrv-1"))

    pre = PreAlertService(
        event_bus=bus,
        incidents=incidents,
        units=units,
        destination=None,
        hospitals=None,
    )
    assert pre._auto_draft is True

    drafts: list[object] = []
    bus.subscribe(TOPIC_PRE_ALERT_DRAFT, drafts.append)

    incident = incidents.create(
        Service.AMBULANCE,
        LatLon(lat=53.96, lon=-1.08),
        "chest pain",
    )
    incident.patient = Patient(
        presenting_condition="STEMI", pathway_flag=PathwayFlag.STEMI
    )
    assessment = ClinicalAssessment(
        revision=1,
        recorded_at=datetime.now(UTC),
        by_unit_id="dca-1",
        observations=Observations(hr=110, sbp=90),
        presumptive="STEMI",
        pathway_flag=PathwayFlag.STEMI,
    )
    incident.clinical_assessments.append(assessment)

    # Two units, ready in quick succession.
    for uid in ("dca-1", "rrv-1"):
        bus.publish(
            TOPIC_INCIDENT_READY_FOR_TRANSPORT,
            {"incident_id": incident.incident_id, "unit_id": uid},
        )

    assert len(drafts) == 1
    assert incident.pre_alert is not None
