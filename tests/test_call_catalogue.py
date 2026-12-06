"""Every shipped call YAML must load, validate, and have meaningful content.

These assertions catch schema drift (an author forgets a field, mistypes
a service) and content gaps (a call with zero questions would soft-lock
the UI) before any launch.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from bluewtach_999.app.config_manager import ConfigManager, project_data_dir
from bluewtach_999.core.enums import Service
from bluewtach_999.core.models import Call


def _all_call_paths() -> list[Path]:
    root = project_data_dir() / "calls"
    return sorted([*root.rglob("*.yaml"), *root.rglob("*.yml")])


@pytest.mark.parametrize("path", _all_call_paths(), ids=lambda p: p.stem)
def test_call_yaml_loads(path: Path) -> None:
    cfg = ConfigManager()
    call = cfg.load(path.relative_to(project_data_dir()), Call)

    assert call.call_id and call.title and call.opening_line
    assert call.service in Service
    # At least one question, each with at least one answer.
    assert len(call.questions) >= 1
    for q in call.questions:
        assert len(q.answers) >= 1
    # At least one recommended vehicle category.
    assert call.dispatch.recommended_vehicle_categories, (
        f"{call.call_id!r} must recommend at least one vehicle"
    )
    # Progression is linear and starts with a stage named 'initial' by convention.
    if call.progression:
        assert call.progression[0].stage_id, f"{call.call_id!r} first stage needs an id"


def test_catalogue_covers_three_services() -> None:
    cfg = ConfigManager()
    by_service: dict[Service, int] = {}
    for path in _all_call_paths():
        call = cfg.load(path.relative_to(project_data_dir()), Call)
        by_service[call.service] = by_service.get(call.service, 0) + 1
    assert by_service.get(Service.POLICE, 0) >= 3
    assert by_service.get(Service.FIRE_RESCUE, 0) >= 3
    assert by_service.get(Service.AMBULANCE, 0) >= 3


def test_call_ids_are_unique() -> None:
    cfg = ConfigManager()
    seen: dict[str, Path] = {}
    for path in _all_call_paths():
        call = cfg.load(path.relative_to(project_data_dir()), Call)
        assert call.call_id not in seen, (
            f"Duplicate call_id {call.call_id!r} in {path} and {seen[call.call_id]}"
        )
        seen[call.call_id] = path
