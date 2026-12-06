"""Shared enum definitions used across services, UI and persistence."""

from .call_status import CallStatus
from .caller_behaviour import CallerBehaviour
from .clinical import ArrestReason, FacilityType, PathwayFlag
from .incident_status import IncidentStatus
from .message_type import MessageType
from .priority import Priority
from .radio_channel import RadioChannel
from .rank import SENIORITY, AmbulanceRank, FireRank, PoliceRank, Rank, seniority
from .response_level import ResponseLevel
from .service import Service
from .unit_status import UnitStatus

__all__ = [
    "SENIORITY",
    "AmbulanceRank",
    "ArrestReason",
    "CallStatus",
    "CallerBehaviour",
    "FacilityType",
    "FireRank",
    "IncidentStatus",
    "MessageType",
    "PathwayFlag",
    "PoliceRank",
    "Priority",
    "RadioChannel",
    "Rank",
    "ResponseLevel",
    "Service",
    "UnitStatus",
    "seniority",
]
