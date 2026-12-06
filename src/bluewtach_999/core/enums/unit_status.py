from __future__ import annotations

from enum import StrEnum


class UnitStatus(StrEnum):
    """Centrally defined unit statuses shared by every service (roadmap §4.2).

    Phase 12 extends the post-scene chain for ambulance patient
    transport (``TREATING → PACKAGED → EN_ROUTE_HOSPITAL → AT_HOSPITAL
    → HANDOVER → AVAILABLE``) and for police custody transport
    (``TRANSPORTING_CUSTODY → AT_CUSTODY → BOOKED_OUT``).
    """

    AVAILABLE = "available"
    ASSIGNED = "assigned"
    MOBILISING = "mobilising"
    EN_ROUTE = "en_route"
    ON_SCENE = "on_scene"
    TREATING = "treating"
    PACKAGED = "packaged"
    EN_ROUTE_HOSPITAL = "en_route_hospital"
    AT_HOSPITAL = "at_hospital"
    HANDOVER = "handover"
    TRANSPORTING_CUSTODY = "transporting_custody"
    AT_CUSTODY = "at_custody"
    BOOKED_OUT = "booked_out"
    RETURNING = "returning"
    REFUELLING = "refuelling"
    OUT_OF_SERVICE = "out_of_service"
    UNAVAILABLE = "unavailable"
