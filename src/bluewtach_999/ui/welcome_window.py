"""Welcome dashboard — the first window a dispatcher sees.

Shows an at-a-glance operational snapshot (open incidents by priority,
per-service availability, sim speed) plus the keyboard shortcuts that
matter so new operators do not have to learn the menu first.

The window is non-modal; the Dispatch Console stays live behind it,
so the operator can dismiss or leave it floating.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application
from ..core.enums import IncidentStatus, Service, UnitStatus
from . import theme


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


_SHORTCUTS = (
    ("Ctrl+N", "Take next call"),
    ("Ctrl+1", "Map"),
    ("Ctrl+2", "Resources"),
    ("Ctrl+3", "Operational log"),
    ("Ctrl+4", "Call handling"),
    ("Ctrl+5", "Suggested dispatch"),
    ("Ctrl+M", "Mission queue"),
    ("Ctrl+P", "Vehicle pool"),
    ("Space", "Pause / resume sim"),
    ("1–5", "Sim speed: pause / 1× / 2× / 4× / 8×"),
)


class _StatTile(QFrame):
    def __init__(self, label: str) -> None:
        super().__init__()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet(
            f"background-color: {theme.BG_PANEL}; border-radius: 6px;"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(2)
        self._label = QLabel(label.upper())
        self._label.setStyleSheet(
            f"color: {theme.TEXT_SUBTLE};"
            " font-size: 10px; letter-spacing: 1px;"
        )
        lay.addWidget(self._label)
        self._value = QLabel("—")
        vf = QFont()
        vf.setPointSize(22)
        vf.setWeight(QFont.Weight.Bold)
        self._value.setFont(vf)
        self._value.setStyleSheet(f"color: {theme.TEXT_PRIMARY};")
        lay.addWidget(self._value)
        self._detail = QLabel("")
        self._detail.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 11px;")
        lay.addWidget(self._detail)

    def set_value(self, value: Any, detail: str = "") -> None:
        self._value.setText(str(value))
        self._detail.setText(detail)


class WelcomeWindow(QMainWindow):
    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self.setWindowTitle("Bluewatch: 999 — Welcome")
        self.resize(640, 520)

        root = QWidget()
        root_lay = QVBoxLayout(root)
        root_lay.setContentsMargins(20, 18, 20, 18)
        root_lay.setSpacing(14)

        title = QLabel("Bluewatch: 999")
        tf = QFont()
        tf.setPointSize(20)
        tf.setWeight(QFont.Weight.Bold)
        title.setFont(tf)
        root_lay.addWidget(title)

        subtitle = QLabel(
            "UK multi-service dispatch simulator — York. Gameplay data only."
        )
        subtitle.setStyleSheet(f"color: {theme.TEXT_SUBTLE};")
        root_lay.addWidget(subtitle)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        self._tile_open = _StatTile("Open incidents")
        self._tile_p1 = _StatTile("P1 live")
        self._tile_scene = _StatTile("Units on scene")
        self._tile_police = _StatTile("Police available")
        self._tile_fire = _StatTile("Fire available")
        self._tile_amb = _StatTile("Ambulance available")
        for row, col, tile in [
            (0, 0, self._tile_open),
            (0, 1, self._tile_p1),
            (0, 2, self._tile_scene),
            (1, 0, self._tile_police),
            (1, 1, self._tile_fire),
            (1, 2, self._tile_amb),
        ]:
            grid.addWidget(tile, row, col)
        root_lay.addLayout(grid)

        shortcuts_hdr = QLabel("KEY COMMANDS")
        shortcuts_hdr.setProperty("role", "section-header")
        root_lay.addWidget(shortcuts_hdr)
        shortcuts_grid = QGridLayout()
        shortcuts_grid.setHorizontalSpacing(16)
        shortcuts_grid.setVerticalSpacing(4)
        for i, (keys, desc) in enumerate(_SHORTCUTS):
            kbd = QLabel(keys)
            kbd.setStyleSheet(
                f"background-color: {theme.BG_PANEL};"
                f" color: {theme.TEXT_PRIMARY};"
                " padding: 2px 8px; border-radius: 3px;"
                " font-family: SF Mono, Menlo, monospace;"
            )
            desc_lbl = QLabel(desc)
            desc_lbl.setStyleSheet(f"color: {theme.TEXT_MUTED};")
            r, c = divmod(i, 2)
            cell = QHBoxLayout()
            cell.setSpacing(6)
            cell.addWidget(kbd)
            cell.addWidget(desc_lbl, 1)
            wrap = QWidget()
            wrap.setLayout(cell)
            shortcuts_grid.addWidget(wrap, r, c)
        root_lay.addLayout(shortcuts_grid)

        root_lay.addStretch(1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Get started")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.close)
        btn_row.addWidget(close_btn)
        root_lay.addLayout(btn_row)

        self.setCentralWidget(root)

        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self._refresh()

    # ------------------------------------------------------------------

    def _refresh(self) -> None:
        incidents = self.app.incidents.all() if self.app.incidents else []
        units = self.app.units.all() if self.app.units else []

        open_states = {
            IncidentStatus.OPEN,
            IncidentStatus.RESOURCED,
            IncidentStatus.ON_SCENE,
        }
        open_inc = [i for i in incidents if i.status in open_states]
        p1_inc = [i for i in open_inc if str(i.priority) == "P1"]
        scene = [u for u in units if u.status == UnitStatus.ON_SCENE]

        self._tile_open.set_value(
            len(open_inc), detail=f"{len(incidents) - len(open_inc)} closed"
        )
        self._tile_p1.set_value(
            len(p1_inc),
            detail=(
                f"{p1_inc[0].title}" if p1_inc else "—"
            ),
        )
        self._tile_scene.set_value(len(scene))

        for svc, tile in (
            (Service.POLICE, self._tile_police),
            (Service.FIRE_RESCUE, self._tile_fire),
            (Service.AMBULANCE, self._tile_amb),
        ):
            total = sum(1 for u in units if u.service == svc)
            avail = sum(
                1
                for u in units
                if u.service == svc and u.status == UnitStatus.AVAILABLE
            )
            tile.set_value(avail, detail=f"of {total} on duty")

    def keyPressEvent(self, event: Any) -> None:
        if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return):
            self.close()
            return
        super().keyPressEvent(event)
