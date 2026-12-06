"""Theme engine (Phase 10, roadmap §13).

The active theme is a :class:`Theme` loaded from YAML; the module
exposes the legacy flat colour constants other widgets import so
calls like ``theme.ACCENT`` continue to work. Switching themes with
:class:`ThemeManager` rebuilds the stylesheet, refreshes the
constants and emits the ``theme.changed`` bus event.

Fall back is in-process: if the YAML catalogue can't be found we use a
baked-in dark palette so the UI still renders.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

from ..app.config_manager import ConfigManager
from ..app.event_bus import EventBus
from ..app.logging_manager import get_logger
from ..core.enums import Service, UnitStatus
from ..core.models import Theme

_log = get_logger(__name__)

TOPIC_THEME_CHANGED = "theme.changed"


# ----------------------------------------------------------------------
# Fallback theme (so imports never fail on a broken config)
# ----------------------------------------------------------------------

_FALLBACK_YAML = """
theme_id: dark
display_name: "Dark grid"
kind: dark
font_family: "-apple-system, 'SF Pro Text', 'Segoe UI', sans-serif"
monospace_family: "'SF Mono', 'Menlo', monospace"
base_font_size_pt: 12
surface: { base: '#0b0e13', panel: '#141821', panel_alt: '#1b212c', border: '#242b36' }
text: { primary: '#d6e0ea', muted: '#8a94a3', subtle: '#5d6673' }
accent: '#3bb4ff'
status: { ok: '#4caf50', warn: '#f5a623', active: '#3bb4ff', scene: '#e65050', muted: '#6d7584' }
priority: { p1: '#e65050', p2: '#f5a623', p3: '#e5c82c', p4: '#6c88b4', p5: '#5d6673' }
service: { police: '#2c6ef2', fire_rescue: '#d9534f', ambulance: '#4EA12F' }
"""


def _load_fallback() -> Theme:
    import yaml

    return Theme.model_validate(yaml.safe_load(_FALLBACK_YAML))


# ----------------------------------------------------------------------
# Catalogue loader
# ----------------------------------------------------------------------


def load_theme(theme_id: str, *, config: ConfigManager | None = None) -> Theme:
    """Load a theme by id. Falls back to the baked-in dark theme on error."""
    config = config or ConfigManager()
    for base in config.roots:
        path = base / "config" / "themes" / f"{theme_id}.yaml"
        if path.exists():
            return config.load(
                Path("config") / "themes" / f"{theme_id}.yaml", Theme
            )
    _log.warning("theme_not_found", theme_id=theme_id, used="fallback")
    return _load_fallback()


def available_themes(config: ConfigManager | None = None) -> list[Theme]:
    config = config or ConfigManager()
    return config.load_all("config/themes", Theme)


# ----------------------------------------------------------------------
# Manager
# ----------------------------------------------------------------------


@dataclass
class ThemeManager:
    """Owns the active theme and rebuilds the global stylesheet."""

    event_bus: EventBus | None = None
    config: ConfigManager = field(default_factory=ConfigManager)
    zoom: float = 1.0
    active: Theme = field(default_factory=_load_fallback)

    def set_theme(self, theme_id: str) -> None:
        self.active = load_theme(theme_id, config=self.config)
        self._refresh_constants()
        self._apply()
        if self.event_bus is not None:
            self.event_bus.publish(TOPIC_THEME_CHANGED, self.active)
        _log.info("theme_applied", theme_id=theme_id)

    def set_zoom(self, factor: float) -> None:
        self.zoom = max(0.6, min(2.0, float(factor)))
        self._apply()

    def apply(self) -> None:
        """Paint the active theme onto the running QApplication."""
        self._refresh_constants()
        self._apply()

    # ------------------------------------------------------------------

    def _refresh_constants(self) -> None:
        t = self.active
        global BG_BASE, BG_PANEL, BG_PANEL_ALT, BORDER
        global TEXT_PRIMARY, TEXT_MUTED, TEXT_SUBTLE, ACCENT
        global STATUS_OK, STATUS_WARN, STATUS_ACTIVE, STATUS_SCENE, STATUS_MUTED
        global PRIORITY_P1, PRIORITY_P2, PRIORITY_P3, PRIORITY_P4, PRIORITY_P5
        BG_BASE = t.surface.base
        BG_PANEL = t.surface.panel
        BG_PANEL_ALT = t.surface.panel_alt
        BORDER = t.surface.border
        TEXT_PRIMARY = t.text.primary
        TEXT_MUTED = t.text.muted
        TEXT_SUBTLE = t.text.subtle
        ACCENT = t.accent
        STATUS_OK = t.status.ok
        STATUS_WARN = t.status.warn
        STATUS_ACTIVE = t.status.active
        STATUS_SCENE = t.status.scene
        STATUS_MUTED = t.status.muted
        PRIORITY_P1 = t.priority.p1
        PRIORITY_P2 = t.priority.p2
        PRIORITY_P3 = t.priority.p3
        PRIORITY_P4 = t.priority.p4
        PRIORITY_P5 = t.priority.p5
        SERVICE_COLOURS.update(
            {
                Service.POLICE: t.service.police,
                Service.FIRE_RESCUE: t.service.fire_rescue,
                Service.AMBULANCE: t.service.ambulance,
            }
        )
        STATUS_COLOURS.update(
            {
                UnitStatus.AVAILABLE: t.status.ok,
                UnitStatus.ASSIGNED: t.status.warn,
                UnitStatus.MOBILISING: t.status.warn,
                UnitStatus.EN_ROUTE: t.status.active,
                UnitStatus.ON_SCENE: t.status.scene,
                UnitStatus.AT_HOSPITAL: t.status.active,
                UnitStatus.RETURNING: t.status.muted,
                UnitStatus.REFUELLING: t.status.muted,
                UnitStatus.UNAVAILABLE: t.status.muted,
                UnitStatus.OUT_OF_SERVICE: t.status.muted,
            }
        )

    def _apply(self) -> None:
        app: Any = QApplication.instance()
        if app is None:
            return
        app.setStyleSheet(build_stylesheet(self.active, zoom=self.zoom))


# ----------------------------------------------------------------------
# Stylesheet builder
# ----------------------------------------------------------------------


def build_stylesheet(theme: Theme, *, zoom: float = 1.0) -> str:
    """Compose the Qt stylesheet from a theme."""
    font_pt = round(theme.base_font_size_pt * zoom, 2)
    label_pt = round(theme.base_font_size_pt * zoom * 0.84, 2)
    kpi_pt = round(theme.base_font_size_pt * zoom * 2.4, 2)
    clock_pt = round(theme.base_font_size_pt * zoom * 1.66, 2)
    panel_contrast_text = "#000000" if _is_light(theme.accent) else "#ffffff"
    return f"""
QMainWindow, QDialog, QWidget {{
    background-color: {theme.surface.base};
    color: {theme.text.primary};
    font-family: {theme.font_family};
    font-size: {font_pt}pt;
}}

QToolBar {{
    background-color: {theme.surface.panel};
    border: none;
    padding: 4px 6px;
    spacing: 8px;
}}

QToolBar QToolButton {{
    color: {theme.text.primary};
    background-color: transparent;
    border: 1px solid {theme.surface.border};
    padding: 5px 12px;
    border-radius: 3px;
    font-weight: 600;
}}
QToolBar QToolButton:hover {{ background-color: {theme.surface.panel_alt}; }}
QToolBar QToolButton:pressed {{ background-color: {theme.accent}; color: {panel_contrast_text}; }}
QToolBar QToolButton:disabled {{ color: {theme.text.subtle}; border-color: transparent; }}

QMenuBar {{
    background-color: {theme.surface.panel};
    color: {theme.text.primary};
    border-bottom: 1px solid {theme.surface.border};
}}
QMenuBar::item:selected {{ background-color: {theme.surface.panel_alt}; }}
QMenu {{ background-color: {theme.surface.panel}; color: {theme.text.primary}; border: 1px solid {theme.surface.border}; }}
QMenu::item:selected {{ background-color: {theme.accent}; color: {panel_contrast_text}; }}

QStatusBar {{
    background-color: {theme.surface.panel};
    color: {theme.text.muted};
    border-top: 1px solid {theme.surface.border};
}}

QDockWidget {{ titlebar-close-icon: none; color: {theme.text.primary}; }}
QDockWidget::title {{
    background-color: {theme.surface.panel};
    padding: 4px 8px;
    border-bottom: 1px solid {theme.surface.border};
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    font-size: {label_pt}pt;
    color: {theme.text.muted};
}}

QTreeWidget, QTableWidget, QListWidget, QPlainTextEdit, QTextEdit {{
    background-color: {theme.surface.base};
    alternate-background-color: {theme.surface.panel};
    color: {theme.text.primary};
    border: 1px solid {theme.surface.border};
    gridline-color: {theme.surface.border};
    selection-background-color: {theme.accent};
    selection-color: {panel_contrast_text};
}}
QHeaderView::section {{
    background-color: {theme.surface.panel};
    color: {theme.text.muted};
    padding: 6px 8px;
    border: none;
    border-right: 1px solid {theme.surface.border};
    border-bottom: 1px solid {theme.surface.border};
    text-transform: uppercase;
    font-size: {label_pt}pt;
    letter-spacing: 0.06em;
    font-weight: 600;
}}

QPushButton {{
    background-color: {theme.surface.panel};
    color: {theme.text.primary};
    border: 1px solid {theme.surface.border};
    padding: 5px 12px;
    border-radius: 3px;
}}
QPushButton:hover {{ background-color: {theme.surface.panel_alt}; }}
QPushButton:pressed {{ background-color: {theme.accent}; color: {panel_contrast_text}; }}
QPushButton:focus {{ border: 2px solid {theme.accent}; }}

QLabel[role="kpi-label"] {{
    color: {theme.text.muted};
    text-transform: uppercase;
    font-size: {label_pt}pt;
    letter-spacing: 0.08em;
}}
QLabel[role="kpi-value"] {{
    color: {theme.text.primary};
    font-size: {kpi_pt}pt;
    font-weight: 700;
    font-family: {theme.monospace_family};
}}
QLabel[role="clock"] {{
    color: {theme.text.primary};
    font-family: {theme.monospace_family};
    font-size: {clock_pt}pt;
    font-weight: 600;
    padding: 0 12px;
}}
QLabel[role="section-header"] {{
    color: {theme.text.muted};
    text-transform: uppercase;
    font-size: {label_pt}pt;
    letter-spacing: 0.08em;
    padding: 2px 8px;
}}

QScrollBar:vertical, QScrollBar:horizontal {{
    background-color: {theme.surface.base};
    border: none;
    width: 10px;
    height: 10px;
}}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background-color: {theme.surface.border};
    border-radius: 3px;
    min-height: 24px;
    min-width: 24px;
}}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{
    background-color: {theme.text.subtle};
}}
QScrollBar::add-line, QScrollBar::sub-line {{ background: none; border: none; }}
"""


def _is_light(hex_s: str) -> bool:
    try:
        r = int(hex_s[1:3], 16)
        g = int(hex_s[3:5], 16)
        b = int(hex_s[5:7], 16)
    except (ValueError, IndexError):
        return False
    return (0.299 * r + 0.587 * g + 0.114 * b) > 160


# ----------------------------------------------------------------------
# Module-level globals (populated when a ThemeManager is applied)
# ----------------------------------------------------------------------


_bootstrap = _load_fallback()
BG_BASE = _bootstrap.surface.base
BG_PANEL = _bootstrap.surface.panel
BG_PANEL_ALT = _bootstrap.surface.panel_alt
BORDER = _bootstrap.surface.border
TEXT_PRIMARY = _bootstrap.text.primary
TEXT_MUTED = _bootstrap.text.muted
TEXT_SUBTLE = _bootstrap.text.subtle
ACCENT = _bootstrap.accent
STATUS_OK = _bootstrap.status.ok
STATUS_WARN = _bootstrap.status.warn
STATUS_ACTIVE = _bootstrap.status.active
STATUS_SCENE = _bootstrap.status.scene
STATUS_MUTED = _bootstrap.status.muted
PRIORITY_P1 = _bootstrap.priority.p1
PRIORITY_P2 = _bootstrap.priority.p2
PRIORITY_P3 = _bootstrap.priority.p3
PRIORITY_P4 = _bootstrap.priority.p4
PRIORITY_P5 = _bootstrap.priority.p5


SERVICE_COLOURS: dict[Service, str] = {
    Service.POLICE: _bootstrap.service.police,
    Service.FIRE_RESCUE: _bootstrap.service.fire_rescue,
    Service.AMBULANCE: _bootstrap.service.ambulance,
}


STATUS_COLOURS: dict[UnitStatus, str] = {
    UnitStatus.AVAILABLE: _bootstrap.status.ok,
    UnitStatus.ASSIGNED: _bootstrap.status.warn,
    UnitStatus.MOBILISING: _bootstrap.status.warn,
    UnitStatus.EN_ROUTE: _bootstrap.status.active,
    UnitStatus.ON_SCENE: _bootstrap.status.scene,
    UnitStatus.AT_HOSPITAL: _bootstrap.status.active,
    UnitStatus.RETURNING: _bootstrap.status.muted,
    UnitStatus.REFUELLING: _bootstrap.status.muted,
    UnitStatus.UNAVAILABLE: _bootstrap.status.muted,
    UnitStatus.OUT_OF_SERVICE: _bootstrap.status.muted,
}


def service_colour(service: Service) -> str:
    return SERVICE_COLOURS.get(service, ACCENT)


def status_colour(status: UnitStatus) -> str:
    return STATUS_COLOURS.get(status, TEXT_MUTED)


def priority_colour(priority: str) -> str:
    return {
        "P1": PRIORITY_P1,
        "P2": PRIORITY_P2,
        "P3": PRIORITY_P3,
        "P4": PRIORITY_P4,
        "P5": PRIORITY_P5,
    }.get(priority, TEXT_MUTED)


def qcolor(hex_s: str) -> QColor:
    return QColor(hex_s)


def apply_theme(app: QApplication, *, theme_id: str = "dark") -> ThemeManager:
    """Legacy entry point — build a manager, apply it, return it."""
    manager = ThemeManager()
    manager.set_theme(theme_id)
    app.setStyleSheet(build_stylesheet(manager.active, zoom=manager.zoom))
    return manager


# Silence type-only import.
_ = Any
