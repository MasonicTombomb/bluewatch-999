"""Phase 17 — attendance-card application + fulfilment progress.

Builds a hand-wired dispatch stack with a fake GIS so we can test
``apply_attendance_card`` and ``attendance_progress`` without the York
road network.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import Priority, Service, UnitStatus
from bluewtach_999.core.models import LatLon, Route, Unit
from bluewtach_999.core.models.vehicle import (
    CrewRequirement,
    VehicleDimensions,
    VehicleMass,
    VehiclePerformance,
    VehicleProfile,
)
from bluewtach_999.core.models.vehicle import EquipmentItem as VehicleEquipment
from bluewtach_999.modules.dispatch.attendance import AttendanceService
from bluewtach_999.modules.dispatch.service import DispatchService
from bluewtach_999.modules.incidents.service import IncidentService
from bluewtach_999.modules.stations.service import StationService
from bluewtach_999.modules.vehicles.units import UnitService


def _data_root() -> Path:
    return Path(__file__).resolve().parents[1] / "data"


@dataclass
class _FakeGIS:
    """Minimal GIS stub — synthesises a one-segment route."""

    def calculate_route(
        self,
        *,
        origin: LatLon,
        destination: LatLon,
        vehicle_profile: object,
        response_level: object,
    ) -> Route:
        from bluewtach_999.core.models import RouteSegment

        seg = RouteSegment(
            edge_key=(0, 1, 0),
            geometry=[origin, destination],
            distance_m=100.0,
            estimated_speed_mps=10.0,
            highway="service",
        )
        return Route(segments=[seg])


def _profile(
    name: str,
    category: str,
    *,
    service: Service = Service.FIRE_RESCUE,
    equipment: list[str] | None = None,
) -> VehicleProfile:
    return VehicleProfile(
        vehicle_profile=name,
        service=service,
        category=category,
        performance=VehiclePerformance(
            maximum_speed_kmh=120.0,
            acceleration_mps2=3.0,
            deceleration_mps2=5.0,
            turning_factor=0.7,
        ),
        dimensions=VehicleDimensions(length_m=7.5, width_m=2.4, height_m=3.3),
        mass=VehicleMass(tonnes=12.0),
        crew_requirements=CrewRequirement(),
        equipment=[VehicleEquipment(item=i) for i in (equipment or [])],
    )


def _unit(
    unit_id: str,
    category: str,
    *,
    service: Service = Service.FIRE_RESCUE,
    equipment: list[str] | None = None,
    location: LatLon | None = None,
) -> Unit:
    return Unit(
        unit_id=unit_id,
        service=service,
        vehicle_profile=_profile(
            unit_id, category, service=service, equipment=equipment
        ),
        home_station=f"station-{unit_id}",
        location=location or LatLon(lat=53.96, lon=-1.08),
        status=UnitStatus.AVAILABLE,
    )


@pytest.fixture
def stack() -> tuple[DispatchService, AttendanceService, IncidentService, UnitService]:
    bus = EventBus()
    units = UnitService(event_bus=bus)
    incidents = IncidentService(event_bus=bus)
    config = ConfigManager(roots=[_data_root()])
    stations = StationService(config=config, event_bus=bus, unit_service=units)
    attendance = AttendanceService(config=config, units=units, incidents=incidents)
    attendance.load()
    dispatch = DispatchService(
        event_bus=bus,
        gis=_FakeGIS(),
        units=units,
        stations=stations,
        incidents=incidents,
        attendance=attendance,
        config=config,
    )
    dispatch.load_catalogues()
    return dispatch, attendance, incidents, units


def _populate_fire_fleet(units: UnitService) -> None:
    units.register(
        _unit(
            "wrl-1",
            "heavy_fire_appliance",
            equipment=["breathing_apparatus_scott"],
        )
    )
    units.register(
        _unit(
            "wrl-2",
            "heavy_fire_appliance",
            equipment=["breathing_apparatus_scott"],
        )
    )
    units.register(
        _unit(
            "wrl-3",
            "heavy_fire_appliance",
            equipment=["breathing_apparatus_scott"],
        )
    )
    units.register(_unit("alp-1", "aerial_appliance"))
    units.register(
        _unit(
            "rescue-1",
            "heavy_rescue",
            equipment=["hydraulic_cutter", "hydraulic_spreader"],
        )
    )
    units.register(_unit("cmd-1", "command_support"))


def test_apply_card_assigns_every_slot(
    stack: tuple[DispatchService, AttendanceService, IncidentService, UnitService],
) -> None:
    dispatch, _attendance, incidents, units = stack
    _populate_fire_fleet(units)
    inc = incidents.create(
        Service.FIRE_RESCUE,
        LatLon(lat=53.96, lon=-1.08),
        "dwelling fire",
        priority=Priority.P1,
        code="FIRE RED",
    )
    assigned = dispatch.apply_attendance_card(inc.incident_id)
    assigned_cats = {u.vehicle_profile.category for u in assigned}
    # 3 pumps + aerial + rescue + command = 6 units
    assert len(assigned) == 6
    assert assigned_cats == {
        "heavy_fire_appliance",
        "aerial_appliance",
        "heavy_rescue",
        "command_support",
    }
    # Incident carries card id + pooled required_equipment.
    inc = incidents.get(inc.incident_id)
    assert inc.attendance_card_id == "fire_red_p1_dwelling"
    assert "hydraulic_cutter" in inc.required_equipment
    assert "breathing_apparatus_scott" in inc.required_equipment


def test_partial_card_leaves_optional_slot_unfilled(
    stack: tuple[DispatchService, AttendanceService, IncidentService, UnitService],
) -> None:
    dispatch, _attendance, incidents, units = stack
    # Only two WrLs available — mandatory slot wants 2, no hazmat unit.
    units.register(
        _unit(
            "wrl-1",
            "heavy_fire_appliance",
            equipment=["breathing_apparatus_scott"],
        )
    )
    units.register(
        _unit(
            "wrl-2",
            "heavy_fire_appliance",
            equipment=["breathing_apparatus_scott"],
        )
    )
    inc = incidents.create(
        Service.FIRE_RESCUE,
        LatLon(lat=53.96, lon=-1.08),
        "developed fire",
        priority=Priority.P2,
        code="FIRE ORANGE",
    )
    assigned = dispatch.apply_attendance_card(inc.incident_id)
    # Two mandatory pumps fill; optional hazmat slot has no takers.
    assert len(assigned) == 2
    assert all(u.vehicle_profile.category == "heavy_fire_appliance" for u in assigned)

    progress = dispatch.attendance_progress(inc.incident_id)
    assert progress is not None
    mandatory_slots = [s for s in progress.slots if s.mandatory]
    assert all(s.assigned >= s.required for s in mandatory_slots)
    assert progress.all_assigned is True


def test_substitution_used_when_primary_unavailable(
    stack: tuple[DispatchService, AttendanceService, IncidentService, UnitService],
) -> None:
    dispatch, _attendance, incidents, units = stack
    # No DCA; only an RRV (substitution sits on the RRV slot not the DCA slot,
    # so the mandatory DCA slot fails and we use the substitution path by
    # putting an RRV where the DCA would sit via the substitutions on the
    # optional slot).
    units.register(
        _unit(
            "dca-1",
            "double_crewed_ambulance",
            service=Service.AMBULANCE,
            equipment=["defib_monitor_12_lead", "i_gel_airway"],
        )
    )
    units.register(
        _unit(
            "mru-1",
            "motorcycle_response_unit",
            service=Service.AMBULANCE,
            equipment=["aed"],
        )
    )
    inc = incidents.create(
        Service.AMBULANCE,
        LatLon(lat=53.96, lon=-1.08),
        "cardiac arrest",
        priority=Priority.P1,
        code="AMB RED",
    )
    assigned = dispatch.apply_attendance_card(inc.incident_id)
    # The DCA slot fills with dca-1 and the optional RRV slot falls back
    # to the motorcycle_response_unit substitution.
    categories = {u.vehicle_profile.category for u in assigned}
    assert "double_crewed_ambulance" in categories
    assert "motorcycle_response_unit" in categories
