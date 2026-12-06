"""WeatherService — current weather regime (Phase 11)."""

from __future__ import annotations

from dataclasses import dataclass, field

from ...app.config_manager import ConfigManager
from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.models import WeatherCatalogue, WeatherRegime

_log = get_logger(__name__)

TOPIC_WEATHER_CHANGED = "weather.changed"


@dataclass
class WeatherService:
    event_bus: EventBus
    config: ConfigManager
    _catalogue: WeatherCatalogue | None = field(default=None, init=False)
    _current_id: str = field(default="clear", init=False)

    def load(self) -> None:
        try:
            self._catalogue = self.config.load(
                "config/weather.yaml", WeatherCatalogue
            )
            self._current_id = self._catalogue.default_regime
        except Exception as err:
            _log.warning("weather_catalogue_load_failed", error=str(err))
            self._catalogue = None
            self._current_id = "clear"

    def set_regime(self, regime_id: str) -> None:
        if self._catalogue is None:
            raise RuntimeError("weather catalogue not loaded")
        _ = self._catalogue.regime(regime_id)  # raises if unknown
        self._current_id = regime_id
        self.event_bus.publish(TOPIC_WEATHER_CHANGED, regime_id)
        _log.info("weather_regime_changed", regime_id=regime_id)

    @property
    def current_id(self) -> str:
        return self._current_id

    def current(self) -> WeatherRegime | None:
        if self._catalogue is None:
            return None
        return self._catalogue.regime(self._current_id)

    @property
    def speed_multiplier(self) -> float:
        r = self.current()
        return r.speed_multiplier if r else 1.0

    @property
    def deceleration_multiplier(self) -> float:
        r = self.current()
        return r.deceleration_multiplier if r else 1.0
