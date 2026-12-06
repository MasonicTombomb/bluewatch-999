"""CoastguardService — opt-in HM Coastguard registry (Phase 13).

Loads ``data/coastguard/**`` only when ``enabled`` is True. Exposes
a tiny read-only API — enough to prove the module compiles and
registers stations without touching the main York dispatch flow.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ...app.config_manager import ConfigManager
from ...app.logging_manager import get_logger
from ...core.models import CoastguardStation

_log = get_logger(__name__)


class CoastguardError(Exception):
    pass


@dataclass
class CoastguardService:
    config: ConfigManager
    enabled: bool = False
    _stations: dict[str, CoastguardStation] = field(default_factory=dict)

    def load_all(self) -> None:
        if not self.enabled:
            return
        for station in self.config.load_all("coastguard", CoastguardStation):
            if station.station_id in self._stations:
                raise CoastguardError(
                    f"Duplicate coastguard station {station.station_id!r}"
                )
            self._stations[station.station_id] = station
        _log.info("coastguard_loaded", count=len(self._stations))

    def all(self) -> list[CoastguardStation]:
        return list(self._stations.values())

    def get(self, station_id: str) -> CoastguardStation:
        try:
            return self._stations[station_id]
        except KeyError as err:
            raise CoastguardError(
                f"Unknown coastguard station {station_id!r}"
            ) from err

    @property
    def is_loaded(self) -> bool:
        return bool(self._stations)
