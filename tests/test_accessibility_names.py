"""Phase 10 accessibility checks.

Assert that every shipped SVG icon is present and tintable, and that
the theme engine refreshes module-level colour constants on switch.
UI widget tree traversal needs a live Qt app and sits in the manual
smoke; this test keeps the contract-level guarantees headless.
"""

from __future__ import annotations

from pathlib import Path

from bluewtach_999.core.enums import Service, UnitStatus
from bluewtach_999.ui import theme as theme_module

ICONS_DIR = (
    Path(__file__).resolve().parent.parent
    / "src"
    / "bluewtach_999"
    / "resources"
    / "icons"
)

REQUIRED_ICONS = {
    "pin",
    "close",
    "focus",
    "pause",
    "play",
    "step",
    "radio",
    "command",
    "personnel",
    "map",
    "incident",
    "station",
    "call",
}


def test_every_required_icon_ships() -> None:
    found = {p.stem for p in ICONS_DIR.glob("*.svg")}
    missing = REQUIRED_ICONS - found
    assert not missing, f"missing icons: {sorted(missing)}"


def test_every_svg_has_color_placeholder() -> None:
    for path in ICONS_DIR.glob("*.svg"):
        body = path.read_text(encoding="utf-8")
        assert "{{color}}" in body, f"{path.name} missing {{{{color}}}} token"


def test_theme_manager_refreshes_module_constants() -> None:
    from bluewtach_999.app.config_manager import ConfigManager

    cfg = ConfigManager()
    manager = theme_module.ThemeManager(config=cfg)
    manager.set_theme("light")
    assert manager.active.accent == theme_module.ACCENT
    assert (
        theme_module.service_colour(Service.POLICE)
        == manager.active.service.police
    )
    assert (
        theme_module.status_colour(UnitStatus.ON_SCENE)
        == manager.active.status.scene
    )

    manager.set_theme("high_contrast")
    assert manager.active.surface.base == theme_module.BG_BASE
    assert (
        theme_module.priority_colour("P1") == manager.active.priority.p1
    )


def test_fallback_theme_loads_when_id_missing() -> None:
    from bluewtach_999.app.config_manager import ConfigManager

    cfg = ConfigManager()
    loaded = theme_module.load_theme("not-a-real-theme", config=cfg)
    assert loaded.theme_id == "dark"
