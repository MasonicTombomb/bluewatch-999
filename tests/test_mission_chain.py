"""Phase 18 — ChainDriver: follow-on incidents from a source."""

from __future__ import annotations

from pathlib import Path

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.events import (
    TOPIC_INCIDENT_ESCALATED,
    IncidentEscalated,
)
from bluewtach_999.core.models import LatLon
from bluewtach_999.modules.calls.service import CallService
from bluewtach_999.modules.incidents.service import IncidentService
from bluewtach_999.modules.scenarios.chains import (
    TOPIC_CHAIN_SPAWNED,
    ChainDriver,
    _offset_latlon,
)
from bluewtach_999.modules.simulation.rng import SimulationRng
from bluewtach_999.modules.simulation.scheduler import Scheduler
from bluewtach_999.modules.vehicles.units import UnitService


def _data_root() -> Path:
    return Path(__file__).resolve().parents[1] / "data"


def _stack(seed: int = 7) -> tuple[ChainDriver, EventBus, Scheduler, CallService, IncidentService, UnitService, list[dict]]:
    bus = EventBus()
    config = ConfigManager(roots=[_data_root()])
    units = UnitService(event_bus=bus)
    incidents = IncidentService(event_bus=bus)
    calls = CallService(config=config, event_bus=bus, incidents=incidents)
    calls.load_catalogue()
    scheduler = Scheduler(event_bus=bus)
    driver = ChainDriver(
        event_bus=bus,
        scheduler=scheduler,
        calls=calls,
        incidents=incidents,
        units=units,
        rng=SimulationRng(seed=seed),
        config=config,
    )
    driver.load()
    driver.subscribe()
    spawned: list[dict] = []
    bus.subscribe(TOPIC_CHAIN_SPAWNED, spawned.append)
    return driver, bus, scheduler, calls, incidents, units, spawned


def test_offset_latlon_produces_point_at_correct_distance() -> None:
    origin = LatLon(lat=53.96, lon=-1.08)
    moved = _offset_latlon(origin, bearing_deg=90.0, distance_m=100.0)
    # Due-east move of 100 m should keep lat almost identical.
    assert abs(moved.lat - origin.lat) < 1e-5
    # And nudge longitude slightly to the east.
    assert moved.lon > origin.lon


def test_persons_reporting_fire_spawns_followup_ambulance_call() -> None:
    _driver, bus, scheduler, calls, incidents, _units, spawned = _stack()

    # Start a shipped dwelling-fire call (tagged structural_fire +
    # persons_reporting).
    incident = calls.start_call(
        "fire_kitchen_persons_reporting",
        LatLon(lat=53.96, lon=-1.08),
    )
    # Fire the escalation that the chain's trigger listens for.
    bus.publish(
        TOPIC_INCIDENT_ESCALATED,
        IncidentEscalated(
            incident_id=incident.incident_id,
            stage_id="initial",
            new_priority="P1",
            additional_resources={},
            note=None,
        ),
    )

    # Chain has a 180s delay — advance the scheduler.
    scheduler.on_tick(179.0)
    assert spawned == []
    scheduler.on_tick(2.0)
    # By 181s the scheduled event has fired and started the follow-on call.
    assert len(spawned) == 1
    event = spawned[0]
    assert event["rule_id"] == "structural_fire_persons_reporting_spawns_amb"
    assert event["source_incident_id"] == incident.incident_id
    # The spawned incident is a real one.
    spawned_incident = incidents.get(event["spawned_incident_id"])
    assert spawned_incident.incident_id != incident.incident_id


def test_chain_rule_fires_at_most_once_per_source() -> None:
    _driver, bus, scheduler, calls, _incidents, _units, spawned = _stack()

    incident = calls.start_call(
        "fire_kitchen_persons_reporting",
        LatLon(lat=53.96, lon=-1.08),
    )
    for _ in range(3):
        bus.publish(
            TOPIC_INCIDENT_ESCALATED,
            IncidentEscalated(
                incident_id=incident.incident_id,
                stage_id="initial",
                new_priority="P1",
                additional_resources={},
                note=None,
            ),
        )
    scheduler.on_tick(200.0)
    assert len(spawned) == 1


def test_wrong_tag_does_not_trigger() -> None:
    _driver, bus, scheduler, calls, _, _, spawned = _stack()

    # Elderly-fall ambulance call does not match any shipped chain's tags.
    incident = calls.start_call(
        "amb_fall_elderly",
        LatLon(lat=53.96, lon=-1.08),
    )
    bus.publish(
        TOPIC_INCIDENT_ESCALATED,
        IncidentEscalated(
            incident_id=incident.incident_id,
            stage_id="initial",
            new_priority="P2",
            additional_resources={},
            note=None,
        ),
    )
    scheduler.on_tick(300.0)
    assert spawned == []
