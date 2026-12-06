"""Phase 11 traffic + weather catalogue tests."""

from __future__ import annotations

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.models import TrafficProfile, WeatherCatalogue
from bluewtach_999.modules.traffic.service import (
    TOPIC_TRAFFIC_HOUR_CHANGED,
    TrafficService,
)
from bluewtach_999.modules.traffic.weather import (
    TOPIC_WEATHER_CHANGED,
    WeatherService,
)


def test_traffic_catalogue_loads() -> None:
    cfg = ConfigManager()
    profile = cfg.load("config/traffic.yaml", TrafficProfile)
    assert set(profile.hours.keys()) == {str(h) for h in range(24)}
    # 08:00 rush — motorway + arterials heavily depressed.
    assert profile.multiplier(8, "motorway") < 0.6
    # 17:00 rush — same.
    assert profile.multiplier(17, "primary") < 0.6
    # 03:00 overnight — free flow.
    assert profile.multiplier(3, "motorway") == 1.0


def test_weather_catalogue_loads() -> None:
    cfg = ConfigManager()
    cat = cfg.load("config/weather.yaml", WeatherCatalogue)
    assert cat.default_regime == "clear"
    assert cat.regime("snow").speed_multiplier < cat.regime("clear").speed_multiplier
    assert cat.regime("snow").deceleration_multiplier < 1.0
    assert cat.regime("fog").visibility < 0.5


def test_traffic_service_samples_hour_from_sim_time() -> None:
    bus = EventBus()
    cfg = ConfigManager()
    svc = TrafficService(event_bus=bus, config=cfg)
    svc.load()
    hours: list[int] = []
    bus.subscribe(TOPIC_TRAFFIC_HOUR_CHANGED, hours.append)

    assert svc.current_hour == 0
    svc.on_tick(8 * 3600.0 + 60.0)  # 08:01
    assert svc.current_hour == 8
    assert svc.multiplier("motorway") < 0.6
    # Advancing within the same hour should not publish again.
    svc.on_tick(60.0)
    assert hours.count(8) == 1


def test_weather_service_regime_swap() -> None:
    bus = EventBus()
    cfg = ConfigManager()
    svc = WeatherService(event_bus=bus, config=cfg)
    svc.load()
    changes: list[str] = []
    bus.subscribe(TOPIC_WEATHER_CHANGED, changes.append)

    assert svc.current_id == "clear"
    assert svc.speed_multiplier == 1.0
    svc.set_regime("snow")
    assert svc.current_id == "snow"
    assert svc.speed_multiplier < 1.0
    assert svc.deceleration_multiplier < 1.0
    assert changes == ["snow"]
