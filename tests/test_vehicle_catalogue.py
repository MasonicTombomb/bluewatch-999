"""Every shipped vehicle YAML must load, validate and parse correctly.

Also sanity-checks a few invariants that routing/dispatch will later rely on
so a YAML with, e.g., negative dimensions or a wildly implausible top speed
fails at test time rather than at runtime.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from bluewtach_999.app.config_manager import ConfigManager, project_data_dir
from bluewtach_999.core.enums import Service
from bluewtach_999.core.models import VehicleProfile


def _all_vehicle_paths() -> list[Path]:
    root = project_data_dir() / "vehicles"
    return sorted([*root.rglob("*.yaml"), *root.rglob("*.yml")])


@pytest.mark.parametrize("path", _all_vehicle_paths(), ids=lambda p: p.stem)
def test_vehicle_yaml_loads(path: Path) -> None:
    config = ConfigManager()
    rel = path.relative_to(project_data_dir())
    vehicle = config.load(rel, VehicleProfile)

    # Structural sanity
    assert vehicle.vehicle_profile, "vehicle_profile id must be non-empty"
    assert vehicle.service in Service
    assert vehicle.category

    # Performance envelope sanity
    assert 10 <= vehicle.performance.maximum_speed_kmh <= 350
    if vehicle.performance.cruise_speed_kmh:
        assert vehicle.performance.cruise_speed_kmh <= vehicle.performance.maximum_speed_kmh

    # Dimensions sanity — a vehicle longer than 15 m is probably a mistake,
    # and wider than 3 m breaks most UK roads.
    assert 0.5 < vehicle.dimensions.length_m < 15
    assert 0.3 < vehicle.dimensions.width_m < 3.2
    assert 0.9 < vehicle.dimensions.height_m < 5

    # Mass sanity
    assert 0.05 < vehicle.mass.tonnes < 45


def test_catalogue_covers_three_services() -> None:
    cfg = ConfigManager()
    by_service: dict[Service, int] = {}
    for path in _all_vehicle_paths():
        v = cfg.load(path.relative_to(project_data_dir()), VehicleProfile)
        by_service[v.service] = by_service.get(v.service, 0) + 1
    assert by_service.get(Service.POLICE, 0) >= 3
    assert by_service.get(Service.FIRE_RESCUE, 0) >= 3
    assert by_service.get(Service.AMBULANCE, 0) >= 3


def test_vehicle_profile_ids_are_unique() -> None:
    cfg = ConfigManager()
    seen: dict[str, Path] = {}
    for path in _all_vehicle_paths():
        v = cfg.load(path.relative_to(project_data_dir()), VehicleProfile)
        assert v.vehicle_profile not in seen, (
            f"Duplicate vehicle_profile {v.vehicle_profile!r} in "
            f"{path} and {seen[v.vehicle_profile]}"
        )
        seen[v.vehicle_profile] = path
