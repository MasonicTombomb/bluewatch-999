"""Phase 5 code catalogue validation.

Every code YAML must load and each listed vehicle ``category`` must be
present in at least one shipped vehicle profile; otherwise the
recommendation engine would surface categories dispatch can't satisfy.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from bluewtach_999.app.config_manager import ConfigManager, project_data_dir
from bluewtach_999.core.enums import Priority, Service
from bluewtach_999.core.models import (
    PriorityCatalogue,
    ServiceCodeCatalogue,
    VehicleProfile,
)


def _code_paths() -> list[Path]:
    root = project_data_dir() / "codes"
    return sorted([*root.rglob("*.yaml"), *root.rglob("*.yml")])


def _vehicle_categories() -> set[str]:
    cfg = ConfigManager()
    return {v.category for v in cfg.load_all("vehicles", VehicleProfile)}


def test_priorities_yaml_loads() -> None:
    cfg = ConfigManager()
    catalogue = cfg.load("config/priorities.yaml", PriorityCatalogue)
    assert len(catalogue.bands) == 5
    bands = {b.priority for b in catalogue.bands}
    assert bands == set(Priority)


@pytest.mark.parametrize("path", _code_paths(), ids=lambda p: p.stem)
def test_code_catalogue_yaml_loads(path: Path) -> None:
    cfg = ConfigManager()
    catalogue = cfg.load(
        path.relative_to(project_data_dir()), ServiceCodeCatalogue
    )
    assert catalogue.service in Service
    assert catalogue.codes, "catalogue must declare at least one code"
    vehicle_cats = _vehicle_categories()
    for code in catalogue.codes:
        assert code.service == catalogue.service
        assert code.code, "code id must be non-empty"
        assert code.colour, "colour must be set"
        # every listed category must map to a real vehicle profile
        for bucket in code.resources_by_priority.values():
            for cat in list(bucket.required) + list(bucket.preferred):
                assert cat in vehicle_cats, (
                    f"Code {code.code!r} references vehicle category "
                    f"{cat!r} but no shipped vehicle has it"
                )


def test_catalogue_covers_three_services() -> None:
    cfg = ConfigManager()
    seen: set[Service] = set()
    for cat in cfg.load_all("codes", ServiceCodeCatalogue):
        seen.add(cat.service)
    assert seen >= {Service.POLICE, Service.FIRE_RESCUE, Service.AMBULANCE}


def test_code_disclaimer_present() -> None:
    cfg = ConfigManager()
    for cat in cfg.load_all("codes", ServiceCodeCatalogue):
        for code in cat.codes:
            assert "Bluewatch" in code.disclaimer
            assert "not a real" in code.disclaimer.lower()
