"""Phase 18 — MissionGenerator: deterministic Poisson stream + bias."""

from __future__ import annotations

from pathlib import Path

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import Service
from bluewtach_999.modules.calls.service import CallService
from bluewtach_999.modules.incidents.service import IncidentService
from bluewtach_999.modules.scenarios.generator import (
    TOPIC_INCIDENT_GENERATED,
    GeneratedIncident,
    MissionGenerator,
)
from bluewtach_999.modules.simulation.rng import SimulationRng


def _data_root() -> Path:
    return Path(__file__).resolve().parents[1] / "data"


def _stack(seed: int) -> tuple[MissionGenerator, EventBus, list[GeneratedIncident]]:
    bus = EventBus()
    config = ConfigManager(roots=[_data_root()])
    incidents = IncidentService(event_bus=bus)
    calls = CallService(config=config, event_bus=bus, incidents=incidents)
    calls.load_catalogue()
    rng = SimulationRng(seed=seed)
    gen = MissionGenerator(
        event_bus=bus, rng=rng, calls=calls, config=config, region_id="york"
    )
    gen.load()
    fired: list[GeneratedIncident] = []
    bus.subscribe(TOPIC_INCIDENT_GENERATED, fired.append)
    return gen, bus, fired


def test_catalogues_load() -> None:
    gen, _, _ = _stack(seed=1)
    # Call catalogue is indexed by service.
    assert Service.POLICE in gen._call_ids_by_service
    assert Service.FIRE_RESCUE in gen._call_ids_by_service
    assert Service.AMBULANCE in gen._call_ids_by_service


def test_same_seed_produces_byte_identical_timeline() -> None:
    def run(seed: int) -> list[tuple[str, str, float, float]]:
        gen, _, fired = _stack(seed=seed)
        # 60 minutes of sim at hour 17 (evening peak).
        for _ in range(60):
            gen.on_tick(dt_s=60.0, sim_hour=17)
        return [
            (g.call_id, g.service.value, round(g.location.lat, 6), round(g.location.lon, 6))
            for g in fired
        ]

    timeline_a = run(seed=42)
    timeline_b = run(seed=42)
    timeline_c = run(seed=43)
    assert timeline_a == timeline_b
    assert timeline_a != timeline_c
    # Evening peak should spawn at least a handful of calls in an hour.
    assert len(timeline_a) > 0


def test_disabled_generator_spawns_nothing() -> None:
    gen, _, fired = _stack(seed=1)
    gen.set_enabled(False)
    for _ in range(60):
        gen.on_tick(dt_s=60.0, sim_hour=17)
    assert fired == []


def test_rate_zero_at_impossible_hour_is_handled() -> None:
    """A service with low-rate hours still works — sanity check."""
    gen, _, fired = _stack(seed=1)
    # Hour 4 (deep night) — rates are low. Still deterministic.
    for _ in range(60):
        gen.on_tick(dt_s=60.0, sim_hour=4)
    gen2, _, fired2 = _stack(seed=1)
    for _ in range(60):
        gen2.on_tick(dt_s=60.0, sim_hour=4)
    assert [g.call_id for g in fired] == [g.call_id for g in fired2]
