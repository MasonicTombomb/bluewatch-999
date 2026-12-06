"""Diagnostics dialog — live simulation-clock metrics (Phase 9).

Opens with Ctrl+Shift+D from the Dispatch Console. Refreshes 10×/s
from the clock's :class:`TickMetrics` snapshot.
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QDialog,
    QFormLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from ..app.application import Application
from . import theme


class DiagnosticsDialog(QDialog):
    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self.setWindowTitle("Simulation diagnostics")
        self.resize(360, 320)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(8)

        title = QLabel("SIMULATION CLOCK")
        title.setProperty("role", "section-header")
        lay.addWidget(title)

        form_box = QVBoxLayout()
        form = QFormLayout()
        form.setHorizontalSpacing(24)
        self._tick_count = QLabel()
        self._elapsed = QLabel()
        self._sim_dt = QLabel()
        self._wall_ms = QLabel()
        self._ratio = QLabel()
        self._handlers = QLabel()
        self._mean_wall = QLabel()
        self._mean_sim = QLabel()
        self._speed = QLabel()
        self._scheduler = QLabel()
        self._rng = QLabel()
        for label, w in [
            ("Tick #", self._tick_count),
            ("Elapsed sim", self._elapsed),
            ("Last sim-dt", self._sim_dt),
            ("Last wall-ms", self._wall_ms),
            ("Wall/sim ratio", self._ratio),
            ("Handlers run (Σ)", self._handlers),
            ("Mean wall-ms (100)", self._mean_wall),
            ("Mean sim-dt (100)", self._mean_sim),
            ("Speed", self._speed),
            ("Scheduler pending", self._scheduler),
            ("RNG calls", self._rng),
        ]:
            hdr = QLabel(label)
            hdr.setProperty("role", "section-header")
            form.addRow(hdr, w)
        form_box.addLayout(form)
        lay.addLayout(form_box)

        mono = QFont("SF Mono")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        for w in (
            self._tick_count,
            self._elapsed,
            self._sim_dt,
            self._wall_ms,
            self._ratio,
            self._handlers,
            self._mean_wall,
            self._mean_sim,
            self._speed,
            self._scheduler,
            self._rng,
        ):
            w.setFont(mono)
            w.setStyleSheet(f"color: {theme.TEXT_PRIMARY}")

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        lay.addWidget(close_btn)

        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self._refresh()

    # ------------------------------------------------------------------

    def _refresh(self) -> None:
        clock = self.app.simulation
        if clock is None:
            return
        m: Any = clock.metrics
        self._tick_count.setText(f"{m.tick_count}")
        self._elapsed.setText(f"{m.elapsed_sim_s:9.3f} s")
        self._sim_dt.setText(f"{m.last_tick_sim_dt*1000:6.2f} ms")
        self._wall_ms.setText(f"{m.last_tick_wall_ms:6.2f} ms")
        self._ratio.setText(f"{m.wall_sim_ratio:7.4f}")
        self._handlers.setText(f"{m.handlers_run_total}")
        self._mean_wall.setText(f"{m.recent_mean_wall_ms:6.2f} ms")
        self._mean_sim.setText(f"{m.recent_mean_sim_dt*1000:6.2f} ms")
        self._speed.setText(clock.speed)
        pending = (
            len(self.app.scheduler.pending())
            if self.app.scheduler is not None
            else 0
        )
        self._scheduler.setText(f"{pending}")
        rng_calls = getattr(self.app.rng, "call_count", 0) if self.app.rng else 0
        self._rng.setText(f"{rng_calls}")
