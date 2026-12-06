"""Shared per-window toolbar (Phase 10).

Every sibling window hangs a ``WindowToolbar`` across the top with
the actions common to all of them — pin-to-top, close, focus — plus
any window-specific actions the caller supplies.

The toolbar uses :mod:`ui.icons` so icons retint on theme change.
"""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QMainWindow, QToolBar

from . import icons, theme


class WindowToolbar(QToolBar):
    def __init__(self, parent: QMainWindow, *, window_id: str) -> None:
        super().__init__(parent)
        self._parent = parent
        self._window_id = window_id
        self.setObjectName(f"toolbar-{window_id}")
        self.setMovable(False)
        self.setIconSize(parent.iconSize())
        parent.addToolBar(Qt.ToolBarArea.TopToolBarArea, self)

        self._pin_action = QAction(
            icons.icon("pin", theme.TEXT_MUTED), "Pin on top", parent
        )
        self._pin_action.setCheckable(True)
        self._pin_action.toggled.connect(self._toggle_pin)
        self._pin_action.setToolTip("Keep this window above the others.")
        self._pin_action.setObjectName(f"{window_id}.pin")
        self.addAction(self._pin_action)

        focus_action = QAction(
            icons.icon("focus", theme.TEXT_MUTED), "Bring to front", parent
        )
        focus_action.setObjectName(f"{window_id}.focus")
        focus_action.triggered.connect(self._focus)
        self.addAction(focus_action)

        self.addSeparator()

    # ------------------------------------------------------------------

    def add_action(
        self, label: str, callback: Callable[[], None], *, icon_name: str | None = None
    ) -> QAction:
        icon = icons.icon(icon_name, theme.TEXT_MUTED) if icon_name else None
        action = QAction(icon, label, self._parent) if icon else QAction(label, self._parent)
        action.setObjectName(f"{self._window_id}.{label}")
        action.triggered.connect(lambda _c=False: callback())
        self.addAction(action)
        return action

    # ------------------------------------------------------------------

    def _toggle_pin(self, pinned: bool) -> None:
        self._parent.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, pinned)
        # Changing the flag closes and reshows the window on Qt.
        self._parent.show()

    def _focus(self) -> None:
        self._parent.show()
        self._parent.raise_()
        self._parent.activateWindow()
