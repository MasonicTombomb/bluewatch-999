"""Operational log in its own window."""

from __future__ import annotations

from PyQt6.QtWidgets import QMainWindow

from ..app.application import Application
from .operational_log import OperationalLog


class LogWindow(QMainWindow):
    def __init__(self, app: Application) -> None:
        super().__init__()
        self.setWindowTitle("Bluewatch: 999 — Operational Log")
        self.resize(720, 420)
        self.log = OperationalLog(app)
        self.setCentralWidget(self.log)
