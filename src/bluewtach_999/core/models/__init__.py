"""Domain data models (dataclasses + Pydantic schemas)."""

from .attendance_card import (
    AttendanceCard,
    AttendanceCardCatalogue,
    AttendanceCardSlot,
)
from .call import (
    Call,
    CallAnswer,
    CallDispatch,
    CallerProfile,
    CallQuestion,
    CallScenario,
    IncidentStage,
    OnSceneDwell,
    ScenarioFire,
    ScenarioPatient,
    ScenarioSuspect,
    StageEffect,
)
from .call_frequency import CallFrequencyCatalogue, ServiceFrequency
from .call_script import CallScript, CallScriptStep
from .chain_rule import (
    ChainCatalogue,
    ChainOffset,
    ChainRule,
    ChainTrigger,
)
from .clinical import ClinicalAssessment, Observations, Patient, PreAlert
from .coastguard import (
    CoastguardAsset,
    CoastguardAssetType,
    CoastguardLocation,
    CoastguardStation,
)
from .custody import CustodyFacility, CustodyLocation, CustodySuite, Detainee
from .edge_modifier import EdgeKey, EdgeModifier, edge_key_from_str, edge_key_str
from .equipment import EquipmentCatalogue, EquipmentCatalogueItem
from .geo import LatLon, SnappedPoint
from .hospital import Hospital, HospitalFacility, HospitalLocation
from .incident import EscalationRecord, Incident, TranscriptEntry
from .incident_command import (
    CommandSector,
    IncidentCommand,
    ResourceCommitment,
    StagingArea,
)
from .incident_hotspot import Hotspot, HotspotCatalogue
from .modules_config import OptionalModulesConfig
from .mountain_rescue import (
    MountainRescueAsset,
    MountainRescueLocation,
    MountainRescueTeam,
    TerrainTag,
)
from .pathway import PathwayCatalogue, SpecialistPathway
from .personnel import (
    Fatigue,
    Person,
    PersonnelRoster,
    Qualification,
    ShiftPattern,
    ShiftType,
)
from .radio_message import RadioMessage, StatusChangePayload
from .region import BoundingBox, DefaultView, Region
from .response_profile import ResponseProfile, ServiceResponseProfiles
from .road_profile import HighwayProfile, RoadProfiles
from .route import Route, RouteSegment
from .service_code import (
    DEFAULT_DISCLAIMER,
    PriorityBand,
    PriorityCatalogue,
    PriorityResources,
    ServiceCode,
    ServiceCodeCatalogue,
)
from .service_grade import ServiceGrade, ServiceGradeCatalogue
from .station import Station, StationFacilities, StationLocation, StationUnitSpec
from .theme import (
    PriorityPalette,
    ServicePalette,
    StatusPalette,
    SurfacePalette,
    TextPalette,
    Theme,
)
from .traffic import TrafficProfile, WeatherCatalogue, WeatherRegime
from .triage import TriageCatalogue, TriageDeterminant
from .unit import Unit
from .vehicle import (
    RoadPreferences,
    VehicleDimensions,
    VehicleMass,
    VehiclePerformance,
    VehicleProfile,
)

__all__ = [
    "DEFAULT_DISCLAIMER",
    "AttendanceCard",
    "AttendanceCardCatalogue",
    "AttendanceCardSlot",
    "BoundingBox",
    "Call",
    "CallAnswer",
    "CallDispatch",
    "CallFrequencyCatalogue",
    "CallQuestion",
    "CallScenario",
    "CallScript",
    "CallScriptStep",
    "CallerProfile",
    "ChainCatalogue",
    "ChainOffset",
    "ChainRule",
    "ChainTrigger",
    "ClinicalAssessment",
    "CoastguardAsset",
    "CoastguardAssetType",
    "CoastguardLocation",
    "CoastguardStation",
    "CommandSector",
    "CustodyFacility",
    "CustodyLocation",
    "CustodySuite",
    "DefaultView",
    "Detainee",
    "EdgeKey",
    "EdgeModifier",
    "EquipmentCatalogue",
    "EquipmentCatalogueItem",
    "EscalationRecord",
    "Fatigue",
    "HighwayProfile",
    "Hospital",
    "HospitalFacility",
    "HospitalLocation",
    "Hotspot",
    "HotspotCatalogue",
    "Incident",
    "IncidentCommand",
    "IncidentStage",
    "LatLon",
    "MountainRescueAsset",
    "MountainRescueLocation",
    "MountainRescueTeam",
    "Observations",
    "OnSceneDwell",
    "OptionalModulesConfig",
    "PathwayCatalogue",
    "Patient",
    "Person",
    "PersonnelRoster",
    "PreAlert",
    "PriorityBand",
    "PriorityCatalogue",
    "PriorityPalette",
    "PriorityResources",
    "Qualification",
    "RadioMessage",
    "Region",
    "ResourceCommitment",
    "ResponseProfile",
    "RoadPreferences",
    "RoadProfiles",
    "Route",
    "RouteSegment",
    "ScenarioFire",
    "ScenarioPatient",
    "ScenarioSuspect",
    "ServiceCode",
    "ServiceCodeCatalogue",
    "ServiceFrequency",
    "ServiceGrade",
    "ServiceGradeCatalogue",
    "ServicePalette",
    "ServiceResponseProfiles",
    "ShiftPattern",
    "ShiftType",
    "SnappedPoint",
    "SpecialistPathway",
    "StageEffect",
    "StagingArea",
    "Station",
    "StationFacilities",
    "StationLocation",
    "StationUnitSpec",
    "StatusChangePayload",
    "StatusPalette",
    "SurfacePalette",
    "TerrainTag",
    "TextPalette",
    "Theme",
    "TrafficProfile",
    "TranscriptEntry",
    "TriageCatalogue",
    "TriageDeterminant",
    "Unit",
    "VehicleDimensions",
    "VehicleMass",
    "VehiclePerformance",
    "VehicleProfile",
    "WeatherCatalogue",
    "WeatherRegime",
    "edge_key_from_str",
    "edge_key_str",
]
