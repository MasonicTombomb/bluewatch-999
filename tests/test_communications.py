"""Phase 8 communications tests.

Verify the radio-message pipeline in isolation (no Qt, no GIS):

- A unit-status transition produces exactly one radio message with
  the right template.
- Manually-sent emergency messages fire ``radio.emergency``.
- ``messages_for_unit`` / ``messages_on_channel`` /
  ``messages_for_incident`` return correctly filtered views.
"""

from __future__ import annotations

from typing import Any

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import (
    MessageType,
    RadioChannel,
    Service,
    UnitStatus,
)
from bluewtach_999.core.events import (
    TOPIC_RADIO_EMERGENCY,
    TOPIC_RADIO_MESSAGE,
)
from bluewtach_999.core.models import LatLon, Unit
from bluewtach_999.core.models.vehicle import (
    VehicleDimensions,
    VehicleMass,
    VehiclePerformance,
    VehicleProfile,
)
from bluewtach_999.modules.communications.service import CommunicationsService
from bluewtach_999.modules.vehicles.units import UnitService


def _profile() -> VehicleProfile:
    return VehicleProfile(
        vehicle_profile="t_car",
        service=Service.POLICE,
        category="response_car",
        performance=VehiclePerformance(
            maximum_speed_kmh=200.0,
            acceleration_mps2=4.0,
            deceleration_mps2=8.0,
            turning_factor=0.8,
        ),
        dimensions=VehicleDimensions(length_m=4.8, width_m=1.9, height_m=1.5),
        mass=VehicleMass(tonnes=2.0),
    )


def _wire() -> tuple[EventBus, UnitService, CommunicationsService]:
    bus = EventBus()
    units = UnitService(event_bus=bus)
    comms = CommunicationsService(event_bus=bus, units=units)
    return bus, units, comms


def _register_unit(units: UnitService, unit_id: str = "POL-T-01") -> Unit:
    unit = Unit(
        unit_id=unit_id,
        service=Service.POLICE,
        vehicle_profile=_profile(),
        home_station="test",
        location=LatLon(lat=53.95, lon=-1.08),
        status=UnitStatus.AVAILABLE,
    )
    units.register(unit)
    return unit


def test_status_transition_produces_one_radio_message() -> None:
    bus, units, _comms = _wire()
    seen: list[Any] = []
    bus.subscribe(TOPIC_RADIO_MESSAGE, seen.append)

    unit = _register_unit(units)
    unit.current_incident = "INC-0001"
    units.set_status(unit.unit_id, UnitStatus.ASSIGNED)

    status_lines = [m for m in seen if m.message_type == MessageType.STATUS]
    assert len(status_lines) == 1
    msg = status_lines[0]
    assert msg.channel == RadioChannel.POLICE_PRIMARY
    assert msg.from_unit == unit.unit_id
    assert msg.incident_id == "INC-0001"
    assert "assigned" in msg.text.lower()
    assert msg.status_change is not None
    assert msg.status_change.current == UnitStatus.ASSIGNED


def test_each_status_in_lifecycle_fires_one_message() -> None:
    _bus, units, comms = _wire()
    unit = _register_unit(units)
    unit.current_incident = "INC-0010"
    for s in (
        UnitStatus.ASSIGNED,
        UnitStatus.MOBILISING,
        UnitStatus.EN_ROUTE,
        UnitStatus.ON_SCENE,
    ):
        units.set_status(unit.unit_id, s)

    messages = [m for m in comms.all() if m.message_type == MessageType.STATUS]
    assert len(messages) == 4
    assert [m.status_change.current for m in messages] == [
        UnitStatus.ASSIGNED,
        UnitStatus.MOBILISING,
        UnitStatus.EN_ROUTE,
        UnitStatus.ON_SCENE,
    ]


def test_emergency_message_fires_radio_emergency_topic() -> None:
    bus, _units, comms = _wire()
    alerts: list[Any] = []
    bus.subscribe(TOPIC_RADIO_EMERGENCY, alerts.append)

    comms.log(
        channel=RadioChannel.POLICE_PRIMARY,
        from_unit="POL-YRK-02",
        text="URGENT ASSISTANCE, officer down",
        message_type=MessageType.EMERGENCY,
    )
    assert alerts
    assert alerts[0].is_emergency


def test_filter_views() -> None:
    _bus, units, comms = _wire()
    _register_unit(units, "POL-T-01")
    _register_unit(units, "POL-T-02")
    units.get("POL-T-02").current_incident = "INC-0020"

    comms.log(
        channel=RadioChannel.POLICE_PRIMARY,
        from_unit="POL-T-01",
        to="CONTROL",
        text="Available",
        incident_id="INC-0010",
    )
    comms.log(
        channel=RadioChannel.POLICE_TACTICAL,
        from_unit="POL-T-02",
        to="POL-T-01",
        text="Standby",
        incident_id="INC-0020",
    )

    on_primary = comms.messages_on_channel(RadioChannel.POLICE_PRIMARY)
    assert len(on_primary) == 1
    assert on_primary[0].from_unit == "POL-T-01"

    for_unit = comms.messages_for_unit("POL-T-01")
    assert len(for_unit) == 2  # sender on one, recipient on the other

    by_incident = comms.messages_for_incident("INC-0020")
    assert len(by_incident) == 1
    assert by_incident[0].channel == RadioChannel.POLICE_TACTICAL
