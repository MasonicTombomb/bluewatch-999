"""UI state persistence (Phase 10, roadmap §13).

Wraps the parts of Qt's :class:`QSettings` the UI actually needs:
window layout state, theme choice, zoom factor, the open-window list
and saved workspaces. Kept Qt-free in the import path so the module
can be unit-tested without a Qt event loop; the Qt type is loaded
lazily on first use.

Settings live in the standard OS location Qt chose for the
application (plist on macOS, registry on Windows, ``~/.config`` on
Linux), keyed by ``Bluewatch`` / ``Bluewatch 999``. A
:class:`UiSettings` with ``namespace="test"`` writes to its own
namespace so tests never collide with real state.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

DEFAULT_ZOOM = 1.0
_ORG = "Bluewatch"
_APP = "Bluewatch 999"


def _get_qsettings(namespace: str) -> Any:
    from PyQt6.QtCore import QSettings

    return QSettings(_ORG, f"{_APP}::{namespace}") if namespace else QSettings(_ORG, _APP)


class UiSettings:
    """Typed wrapper around a namespaced :class:`QSettings` handle."""

    def __init__(self, namespace: str = "") -> None:
        self._namespace = namespace
        self._settings = _get_qsettings(namespace)

    # ------------------------------------------------------------------
    # Layout state (bytes)
    # ------------------------------------------------------------------

    def save_layout(self, window_id: str, state_bytes: bytes) -> None:
        if not state_bytes:
            return
        self._settings.setValue(
            f"layout/{window_id}",
            base64.b64encode(state_bytes).decode("ascii"),
        )
        self._settings.sync()

    def load_layout(self, window_id: str) -> bytes | None:
        value = self._settings.value(f"layout/{window_id}")
        if not value:
            return None
        try:
            return base64.b64decode(str(value))
        except (ValueError, TypeError):
            return None

    def save_geometry(self, window_id: str, state_bytes: bytes) -> None:
        if not state_bytes:
            return
        self._settings.setValue(
            f"geometry/{window_id}",
            base64.b64encode(state_bytes).decode("ascii"),
        )
        self._settings.sync()

    def load_geometry(self, window_id: str) -> bytes | None:
        value = self._settings.value(f"geometry/{window_id}")
        if not value:
            return None
        try:
            return base64.b64decode(str(value))
        except (ValueError, TypeError):
            return None

    # ------------------------------------------------------------------
    # Theme + zoom
    # ------------------------------------------------------------------

    def set_theme(self, theme_id: str) -> None:
        self._settings.setValue("theme/id", theme_id)
        self._settings.sync()

    def theme(self, default: str = "dark") -> str:
        value = self._settings.value("theme/id")
        return str(value) if value else default

    def set_zoom(self, factor: float) -> None:
        self._settings.setValue("view/zoom", float(factor))
        self._settings.sync()

    def zoom(self, default: float = DEFAULT_ZOOM) -> float:
        value = self._settings.value("view/zoom")
        try:
            return float(value) if value is not None else default
        except (TypeError, ValueError):
            return default

    # ------------------------------------------------------------------
    # Call-handling preferences
    # ------------------------------------------------------------------

    def set_call_autofill(self, enabled: bool) -> None:
        self._settings.setValue("call/autofill", bool(enabled))
        self._settings.sync()

    def call_autofill(self, default: bool = True) -> bool:
        value = self._settings.value("call/autofill")
        if value is None:
            return default
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in {"true", "1", "yes"}:
            return True
        if text in {"false", "0", "no"}:
            return False
        return default

    # ------------------------------------------------------------------
    # Open-window list
    # ------------------------------------------------------------------

    def save_open_windows(self, ids: list[str]) -> None:
        self._settings.setValue("windows/open", json.dumps(ids))
        self._settings.sync()

    def open_windows(self) -> list[str]:
        value = self._settings.value("windows/open")
        if not value:
            return []
        try:
            data = json.loads(str(value))
        except json.JSONDecodeError:
            return []
        return [str(x) for x in data] if isinstance(data, list) else []

    # ------------------------------------------------------------------
    # Workspace presets (JSON under user_config_dir)
    # ------------------------------------------------------------------

    def workspace_dir(self) -> Path:
        from platformdirs import user_config_dir

        path = Path(user_config_dir("bluewatch-999")) / "workspaces"
        if self._namespace:
            path = path / self._namespace
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save_workspace(self, name: str, payload: dict[str, Any]) -> Path:
        path = self.workspace_dir() / f"{name}.json"
        path.write_text(json.dumps(payload, indent=2, sort_keys=True))
        return path

    def load_workspace(self, name: str) -> dict[str, Any] | None:
        path = self.workspace_dir() / f"{name}.json"
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text())
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None

    def list_workspaces(self) -> list[str]:
        return sorted(p.stem for p in self.workspace_dir().glob("*.json"))

    def delete_workspace(self, name: str) -> bool:
        path = self.workspace_dir() / f"{name}.json"
        if path.exists():
            path.unlink()
            return True
        return False

    # ------------------------------------------------------------------
    # Test helpers
    # ------------------------------------------------------------------

    def clear(self) -> None:
        self._settings.clear()
        self._settings.sync()
