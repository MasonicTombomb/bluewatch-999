"""MissionGenerator — stream of calls at a realistic rate (Phase 18).

Each ``on_tick(dt_s, sim_hour)`` looks up the per-service mean rate for
``sim_hour``, converts it to an expected count for ``dt_s`` seconds,
samples a Poisson jitter via the simulation RNG, then starts that many
calls by:

1. Picking a hotspot from the shipped York catalogue, weighted by the
   hotspot's ``weight`` and filtered by ``service_affinity``.
2. Picking a ``call_id`` from the ``CallService`` catalogue for that
   service, uniformly.
3. Starting the call through ``CallService.start_call`` (which creates
   the backing incident and triages it).

Deterministic given the same RNG state + the same ``dt_s`` / ``sim_hour``
sequence. Publishes ``incident.generated`` for observers.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ...app.config_manager import ConfigError, ConfigManager
from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import Service
from ...core.models import (
    CallFrequencyCatalogue,
    HotspotCatalogue,
    LatLon,
)
from ..calls.service import CallService
from ..simulation.rng import SimulationRng

_log = get_logger(__name__)

TOPIC_INCIDENT_GENERATED = "incident.generated"


@dataclass(frozen=True, slots=True)
class GeneratedIncident:
    """Lightweight payload for ``incident.generated``."""

    incident_id: str
    call_id: str
    service: Service
    location: LatLon
    sim_hour: int


@dataclass
class MissionGenerator:
    """Spawns calls on a per-hour Poisson rate."""

    event_bus: EventBus
    rng: SimulationRng
    calls: CallService
    config: ConfigManager | None = None
    region_id: str = "york"

    _frequencies: CallFrequencyCatalogue | None = None
    _hotspots: HotspotCatalogue | None = None
    _call_ids_by_service: dict[Service, list[str]] = field(default_factory=dict)
    _enabled: bool = True
    _loaded: bool = False
    _spawned: int = 0

    # ------------------------------------------------------------------
    # Catalogue
    # ------------------------------------------------------------------

    def load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if self.config is None:
            return
        try:
            self._frequencies = self.config.load(
                "config/call_frequencies.yaml", CallFrequencyCatalogue
            )
        except ConfigError as err:
            _log.warning("call_frequencies_load_failed", error=str(err))
            self._frequencies = None
        try:
            self._hotspots = self.config.load(
                f"incident_hotspots/{self.region_id}.yaml", HotspotCatalogue
            )
        except ConfigError as err:
            _log.warning(
                "hotspots_load_failed",
                region=self.region_id,
                error=str(err),
            )
            self._hotspots = None
        # Pre-index the call catalogue by service so we can pick uniformly.
        for call in self.calls.all_calls():
            self._call_ids_by_service.setdefault(call.service, []).append(
                call.call_id
            )
        _log.info(
            "mission_generator_loaded",
            services=[s.value for s in self._call_ids_by_service],
            frequencies=self._frequencies is not None,
            hotspots=self._hotspots is not None,
        )

    # ------------------------------------------------------------------
    # Public controls
    # ------------------------------------------------------------------

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)

    @property
    def total_spawned(self) -> int:
        return self._spawned

    # ------------------------------------------------------------------
    # Tick
    # ------------------------------------------------------------------

    def on_tick(self, dt_s: float, sim_hour: int) -> list[GeneratedIncident]:
        """Spawn zero or more calls for this tick. Returns what fired."""
        self.load()
        if not self._enabled or dt_s <= 0:
            return []
        if self._frequencies is None or self._hotspots is None:
            return []
        fired: list[GeneratedIncident] = []
        hour = int(sim_hour) % 24
        for freq in self._frequencies.services:
            rate_per_hour = freq.rate_at(hour)
            if rate_per_hour <= 0:
                continue
            if freq.service not in self._call_ids_by_service:
                continue
            expected = rate_per_hour * (dt_s / 3600.0)
            count = self._sample_poisson(expected)
            for _ in range(count):
                gen = self._spawn_one(freq.service, hour)
                if gen is not None:
                    fired.append(gen)
        return fired

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _spawn_one(
        self, service: Service, sim_hour: int
    ) -> GeneratedIncident | None:
        assert self._hotspots is not None
        hotspots = self._hotspots.for_service(service)
        if not hotspots:
            return None
        call_ids = self._call_ids_by_service.get(service, [])
        if not call_ids:
            return None

        weights = [h.weight for h in hotspots]
        hotspot = self.rng.choices(hotspots, weights=weights, k=1)[0]
        call_id = self.rng.choice(sorted(call_ids))

        try:
            incident = self.calls.start_call(call_id, hotspot.as_latlon())
        except Exception as err:
            _log.warning(
                "mission_generator_start_call_failed",
                call_id=call_id,
                hotspot=hotspot.name,
                error=str(err),
            )
            return None

        self._spawned += 1
        payload = GeneratedIncident(
            incident_id=incident.incident_id,
            call_id=call_id,
            service=service,
            location=hotspot.as_latlon(),
            sim_hour=sim_hour,
        )
        self.event_bus.publish(TOPIC_INCIDENT_GENERATED, payload)
        _log.info(
            "mission_generator_spawn",
            incident_id=incident.incident_id,
            call_id=call_id,
            hotspot=hotspot.name,
            sim_hour=sim_hour,
        )
        return payload

    def _sample_poisson(self, expected: float) -> int:
        """Knuth's small-lambda Poisson sampler.

        Fast and deterministic given the shared RNG state. Expected is
        clamped to a generous cap so a misconfigured catalogue can't
        burn the sim tick on an infinite loop.
        """
        if expected <= 0:
            return 0
        lam = min(expected, 50.0)
        l_exp = math.exp(-lam)
        k = 0
        p = 1.0
        while True:
            k += 1
            p *= self.rng.random()
            if p <= l_exp:
                return k - 1
