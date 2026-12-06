"""Phase 10 theme-catalogue validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from bluewtach_999.app.config_manager import ConfigManager, project_data_dir
from bluewtach_999.core.models import Theme


def _theme_paths() -> list[Path]:
    root = project_data_dir() / "config" / "themes"
    return sorted(root.rglob("*.yaml"))


@pytest.mark.parametrize("path", _theme_paths(), ids=lambda p: p.stem)
def test_theme_yaml_loads(path: Path) -> None:
    cfg = ConfigManager()
    theme = cfg.load(path.relative_to(project_data_dir()), Theme)
    assert theme.theme_id == path.stem
    assert theme.display_name
    # Every palette key must be a hex colour.
    for color in (
        theme.accent,
        theme.surface.base,
        theme.surface.panel,
        theme.surface.panel_alt,
        theme.surface.border,
        theme.text.primary,
        theme.text.muted,
        theme.text.subtle,
        theme.status.ok,
        theme.status.warn,
        theme.status.active,
        theme.status.scene,
        theme.status.muted,
        theme.priority.p1,
        theme.priority.p2,
        theme.priority.p3,
        theme.priority.p4,
        theme.priority.p5,
        theme.service.police,
        theme.service.fire_rescue,
        theme.service.ambulance,
    ):
        assert color.startswith("#") and len(color) in (4, 7, 9)


def test_catalogue_covers_all_core_variants() -> None:
    cfg = ConfigManager()
    ids = {t.theme_id for t in cfg.load_all("config/themes", Theme)}
    assert ids >= {"dark", "light", "high_contrast", "monochrome"}


def test_theme_priority_and_status_lookup() -> None:
    from bluewtach_999.core.enums import Priority, Service, UnitStatus

    cfg = ConfigManager()
    theme = cfg.load(Path("config") / "themes" / "dark.yaml", Theme)
    assert theme.priority_for(Priority.P1) == theme.priority.p1
    assert theme.priority_for("p5") == theme.priority.p5
    assert theme.service_for(Service.FIRE_RESCUE) == theme.service.fire_rescue
    assert theme.status_for(UnitStatus.ON_SCENE) == theme.status.scene
    assert theme.status_for(UnitStatus.AVAILABLE) == theme.status.ok


def test_build_stylesheet_substitutes_palette() -> None:
    from bluewtach_999.ui.theme import build_stylesheet

    cfg = ConfigManager()
    theme = cfg.load(Path("config") / "themes" / "high_contrast.yaml", Theme)
    css = build_stylesheet(theme)
    assert theme.accent in css
    assert theme.surface.base in css
    assert theme.text.primary in css
    # Zoom scales the font — defaults to 12pt in the YAML.
    assert "13pt" in css or "13.0pt" in css
