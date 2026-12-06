"""Replay viewer (Phase 9).

Opens a JSONL replay, lets the operator step one event at a time,
seek to an absolute sim-time, or play straight through at a chosen
pace. The viewer is read-only — events are published on the
player's own bus, not the live simulation's.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..modules.simulation.replay import ReplayPlayer
from . import theme


class ReplayViewer(QMainWindow):
    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = path
        self.player = ReplayPlayer(path=path)
        self.player.load()

        self.setWindowTitle(f"Replay — {path.name}")
        self.resize(720, 560)

        root = QWidget(self)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        self._subtitle = QLabel()
        self._subtitle.setProperty("role", "section-header")
        lay.addWidget(self._subtitle)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        mono = QFont("SF Mono")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self._log.setFont(mono)
        self._log.setStyleSheet(
            "QPlainTextEdit {"
            f"  background: {theme.BG_PANEL}; color: {theme.TEXT_PRIMARY};"
            "  padding: 6px; font-size: 11px;"
            "}"
        )
        self._log.setMaximumBlockCount(5000)
        lay.addWidget(self._log, 1)

        controls = QHBoxLayout()
        controls.setSpacing(6)
        self._step_btn = QPushButton("Step 1")
        self._step_btn.clicked.connect(self._step)
        controls.addWidget(self._step_btn)

        controls.addWidget(QLabel("Seek to t ="))
        self._seek_input = QDoubleSpinBox()
        self._seek_input.setRange(0.0, 86400.0)
        self._seek_input.setDecimals(3)
        self._seek_input.setSingleStep(1.0)
        controls.addWidget(self._seek_input)
        self._seek_btn = QPushButton("Seek")
        self._seek_btn.clicked.connect(self._seek)
        controls.addWidget(self._seek_btn)

        self._play_btn = QPushButton("Play ▶")
        self._play_btn.setCheckable(True)
        self._play_btn.toggled.connect(self._toggle_play)
        controls.addWidget(self._play_btn)

        self._reset_btn = QPushButton("Rewind")
        self._reset_btn.clicked.connect(self._reset)
        controls.addWidget(self._reset_btn)

        controls.addStretch(1)
        lay.addLayout(controls)

        self.setCentralWidget(root)

        self._play_timer = QTimer(self)
        self._play_timer.setInterval(50)
        self._play_timer.timeout.connect(self._play_step)

        self._refresh_subtitle()

    # ------------------------------------------------------------------

    def _refresh_subtitle(self) -> None:
        total = self.player.total
        at = self.player.cursor
        self._subtitle.setText(f"{self.path.name} — event {at}/{total}")

    def _append(self, entry: object) -> None:
        if entry is None:
            return
        line = (
            f"[{getattr(entry, 't', 0.0):9.3f}] "
            f"#{getattr(entry, 'seq', 0):>5} "
            f"{getattr(entry, 'topic', '?'):<32} "
            f"{getattr(entry, 'payload', '')}"
        )
        self._log.appendPlainText(line)

    def _step(self) -> None:
        entry = self.player.step_once()
        self._append(entry)
        self._refresh_subtitle()

    def _seek(self) -> None:
        target = float(self._seek_input.value())
        fired = self.player.step_to(target)
        self._log.appendPlainText(f"--- seek → {target:.3f}s ({fired} events) ---")
        self._refresh_subtitle()

    def _toggle_play(self, checked: bool) -> None:
        if checked:
            self._play_btn.setText("Pause ❚❚")
            self._play_timer.start()
        else:
            self._play_btn.setText("Play ▶")
            self._play_timer.stop()

    def _play_step(self) -> None:
        for _ in range(10):  # 10 events per 50 ms = ~200/s
            entry = self.player.step_once()
            if entry is None:
                self._play_btn.setChecked(False)
                return
            self._append(entry)
        self._refresh_subtitle()

    def _reset(self) -> None:
        self.player.reset()
        self._log.clear()
        self._refresh_subtitle()
