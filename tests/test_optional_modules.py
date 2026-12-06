"""Phase 13 optional-module loading tests.

Confirm the coastguard and mountain-rescue services honour their
``enabled`` flag and load the shipped datasets when turned on,
without disturbing the main York build when they stay off.
"""

from __future__ import annotations

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.core.models import OptionalModulesConfig, TerrainTag
from bluewtach_999.modules.coastguard.service import CoastguardService
from bluewtach_999.modules.mountain_rescue.service import MountainRescueService


def test_modules_config_defaults_to_both_off() -> None:
    cfg = ConfigManager()
    loaded = cfg.load("config/modules.yaml", OptionalModulesConfig)
    assert loaded.coastguard is False
    assert loaded.mountain_rescue is False


def test_coastguard_service_disabled_loads_nothing() -> None:
    svc = CoastguardService(config=ConfigManager(), enabled=False)
    svc.load_all()
    assert svc.all() == []
    assert svc.is_loaded is False


def test_coastguard_service_enabled_loads_whitby() -> None:
    svc = CoastguardService(config=ConfigManager(), enabled=True)
    svc.load_all()
    stations = svc.all()
    assert any(s.station_id == "CG-WHT-01" for s in stations)
    station = svc.get("CG-WHT-01")
    assert any(a.asset_type == "land_rover" for a in station.assets)
    assert svc.is_loaded is True


def test_mountain_rescue_service_disabled_loads_nothing() -> None:
    svc = MountainRescueService(config=ConfigManager(), enabled=False)
    svc.load_all()
    assert svc.all() == []


def test_mountain_rescue_service_enabled_loads_dales() -> None:
    svc = MountainRescueService(config=ConfigManager(), enabled=True)
    svc.load_all()
    teams = svc.all()
    assert any(t.team_id == "MRT-UWF-01" for t in teams)
    # Fell-capable assets filter correctly.
    fell_assets = svc.assets_for_terrain(TerrainTag.FELL)
    assert fell_assets
    assert any(team_id == "MRT-UWF-01" for team_id, _asset_id in fell_assets)


def test_enabling_a_module_does_not_break_the_york_build() -> None:
    """A cheap smoke: the coastguard load does not raise even on an
    empty filesystem region — both services can be instantiated and
    loaded without a main Application context."""
    cfg = ConfigManager()
    cg = CoastguardService(config=cfg, enabled=True)
    mrt = MountainRescueService(config=cfg, enabled=True)
    cg.load_all()
    mrt.load_all()
    assert cg.is_loaded
    assert mrt.is_loaded
