"""TrafficService — diurnal highway-class speed multipliers (Phase 11).

The service reads ``data/config/traffic.yaml`` on bootstrap, tracks
sim-time, and exposes a cheap per-highway-class multiplier that the
routing engine applies at weight-computation time.

Keeping this layered on top of the edge-modifier store (rather than
materialising a per-edge modifier for every edge every hour) means
the 14k-edge York graph pays a single dict lookup per candidate
edge, not an hourly sweep.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from ...app.config_manager import ConfigManager
from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.models import TrafficProfile

_log = get_logger(__name__)

TOPIC_TRAFFIC_HOUR_CHANGED = "traffic.hour_changed"


@dataclass
class TrafficService:
    event_bus: EventBus
    config: ConfigManager
    _profile: TrafficProfile | None = field(default=None, init=False)
    _elapsed_sim_s: float = field(default=0.0, init=False)
    _enabled: bool = field(default=True, init=False)
    _last_published_hour: int = field(default=-1, init=False)
    _lock: threading.RLock = field(default_factory=threading.RLock, init=False)

    def load(self) -> None:
        try:
            self._profile = self.config.load(
                "config/traffic.yaml", TrafficProfile
            )
        except Exception as err:
            _log.warning("traffic_profile_load_failed", error=str(err))
            self._profile = None

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._enabled = enabled

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def current_hour(self) -> int:
        return int(self._elapsed_sim_s // 3600.0) % 24

    def multiplier(self, highway_class: str) -> float:
        if not self._enabled or self._profile is None:
            return 1.0
        return self._profile.multiplier(self.current_hour, highway_class)

    def on_tick(self, dt_s: float) -> None:
        with self._lock:
            self._elapsed_sim_s += dt_s
            hour = self.current_hour
        if hour != self._last_published_hour:
            self._last_published_hour = hour
            self.event_bus.publish(TOPIC_TRAFFIC_HOUR_CHANGED, hour)
