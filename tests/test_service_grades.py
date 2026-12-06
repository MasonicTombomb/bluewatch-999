"""Phase 6 service-grade catalogue validation.

Every grade YAML must load, every grade must map onto an existing
:class:`ResponseLevel`, and every service must carry at least one
``major_incident: true`` grade so the ICS layer has a declared
trigger it can own.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from bluewtach_999.app.config_manager import ConfigManager, project_data_dir
from bluewtach_999.core.enums import ResponseLevel, Service
from bluewtach_999.core.models import ServiceGradeCatalogue


def _grade_paths() -> list[Path]:
    root = project_data_dir() / "service_grades"
    return sorted([*root.rglob("*.yaml"), *root.rglob("*.yml")])


@pytest.mark.parametrize("path", _grade_paths(), ids=lambda p: p.stem)
def test_service_grade_yaml_loads(path: Path) -> None:
    cfg = ConfigManager()
    catalogue = cfg.load(
        path.relative_to(project_data_dir()), ServiceGradeCatalogue
    )
    assert catalogue.service in Service
    assert catalogue.grades
    for grade in catalogue.grades:
        assert grade.grade_id, "grade_id must be non-empty"
        assert grade.response_level in set(ResponseLevel)
        assert grade.target_attendance_seconds > 0


def test_all_three_services_have_grades() -> None:
    cfg = ConfigManager()
    seen: set[Service] = set()
    for cat in cfg.load_all("service_grades", ServiceGradeCatalogue):
        seen.add(cat.service)
    assert seen >= {Service.POLICE, Service.FIRE_RESCUE, Service.AMBULANCE}


def test_each_service_declares_at_least_one_major_grade() -> None:
    cfg = ConfigManager()
    by_service: dict[Service, list[bool]] = {}
    for cat in cfg.load_all("service_grades", ServiceGradeCatalogue):
        by_service.setdefault(cat.service, []).extend(
            g.major_incident for g in cat.grades
        )
    for service, flags in by_service.items():
        assert any(flags), f"{service} catalogue has no major_incident grade"


def test_grade_lookup_round_trip() -> None:
    cfg = ConfigManager()
    for cat in cfg.load_all("service_grades", ServiceGradeCatalogue):
        for g in cat.grades:
            assert cat.grade(g.grade_id).grade_id == g.grade_id
