"""Dispatch suggestion panel — top-N recommendations for a selected incident.

Docked on the right of the Dispatch Console. For the currently selected
incident, it asks ``DispatchService.recommend`` for its top five
suggestions, and renders each as a one-click Assign button. Updates live
on incident / unit status changes, call completions, and dispatch
events.

Shows a disclaimer line at the top of the panel: Bluewatch service
codes are gameplay labels, not real UK dispatch codes.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application
from ..app.logging_manager import get_logger
from ..core.enums import UnitStatus
from ..core.events import (
    TOPIC_CALL_ANSWERED,
    TOPIC_CALL_COMPLETED,
    TOPIC_DISPATCH_ASSIGNED,
    TOPIC_INCIDENT_CREATED,
    TOPIC_INCIDENT_UPDATED,
    TOPIC_UNIT_STATUS_CHANGED,
)
from . import theme
from .code_badge import make_code_badge

_log = get_logger(__name__)


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


class SuggestionPanel(QWidget):
    """Compact vertical list of dispatch recommendations.

    Emits :pyattr:`incidentChanged` only as a hook for future features;
    the panel drives its own refresh from ``set_incident``.
    """

    incidentChanged = pyqtSignal(str)

    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self._incident_id: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        header = QLabel("SUGGESTED DISPATCH")
        header.setProperty("role", "section-header")
        root.addWidget(header)

        self._subtitle = QLabel("Select an incident to see recommendations.")
        self._subtitle.setWordWrap(True)
        self._subtitle.setStyleSheet(f"color: {theme.TEXT_MUTED};")
        root.addWidget(self._subtitle)

        self._code_row = QHBoxLayout()
        self._code_row.setSpacing(6)
        self._code_container = QWidget()
        self._code_container.setLayout(self._code_row)
        root.addWidget(self._code_container)

        self._disclaimer = QLabel(
            "Bluewatch classifications are gameplay labels — not real UK dispatch codes."
        )
        self._disclaimer.setWordWrap(True)
        self._disclaimer.setStyleSheet(
            f"color: {theme.TEXT_SUBTLE}; font-style: italic; font-size: 10px;"
        )
        root.addWidget(self._disclaimer)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._list_host = QWidget()
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(6)
        self._list_layout.addStretch(1)
        self._scroll.setWidget(self._list_host)
        root.addWidget(self._scroll, 1)

        self._empty_label = QLabel("No units match this incident right now.")
        self._empty_label.setStyleSheet(f"color: {theme.TEXT_MUTED};")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.hide()
        root.addWidget(self._empty_label)

        bus = app.event_bus
        bus.subscribe(TOPIC_INCIDENT_CREATED, self._on_change, deliver=_qt_deliver)
        bus.subscribe(TOPIC_INCIDENT_UPDATED, self._on_change, deliver=_qt_deliver)
        bus.subscribe(TOPIC_UNIT_STATUS_CHANGED, self._on_change, deliver=_qt_deliver)
        bus.subscribe(TOPIC_DISPATCH_ASSIGNED, self._on_change, deliver=_qt_deliver)
        bus.subscribe(TOPIC_CALL_COMPLETED, self._on_change, deliver=_qt_deliver)
        bus.subscribe(TOPIC_CALL_ANSWERED, self._on_change, deliver=_qt_deliver)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_incident(self, incident_id: str | None) -> None:
        self._incident_id = incident_id
        if incident_id is not None:
            self.incidentChanged.emit(incident_id)
        self._refresh()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _on_change(self, _payload: Any) -> None:
        self._refresh()

    def _refresh(self) -> None:
        self._clear_list()
        self._clear_codes()
        if self._incident_id is None or self.app.incidents is None or self.app.dispatch is None:
            self._subtitle.setText("Select an incident to see recommendations.")
            self._empty_label.hide()
            return

        try:
            incident = self.app.incidents.get(self._incident_id)
        except Exception:
            self._subtitle.setText("Incident not found.")
            return

        subtitle = (
            f"{incident.incident_id} · {incident.service.value.upper().replace('_', '/')}"
            f" · {incident.priority} · {incident.status.value}"
        )
        self._subtitle.setText(subtitle)

        code_obj = None
        if incident.code:
            code_obj = self.app.dispatch.get_code(incident.code)
        if code_obj is not None:
            badge = make_code_badge(code_obj)
            self._code_row.addWidget(badge)
            self._code_row.addStretch(1)

        recs = self.app.dispatch.recommend(self._incident_id, n=5)
        if not recs:
            self._empty_label.show()
            return
        self._empty_label.hide()
        for rec in recs:
            self._list_layout.insertWidget(
                self._list_layout.count() - 1,
                self._build_row(rec),
            )

    def _build_row(self, rec: Any) -> QWidget:
        row = QWidget()
        row.setAutoFillBackground(True)
        pal = row.palette()
        pal.setColor(row.backgroundRole(), QColor(theme.BG_PANEL))
        row.setPalette(pal)

        lay = QHBoxLayout(row)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(8)

        info = QVBoxLayout()
        info.setSpacing(1)
        unit = rec.unit
        title = QLabel(
            f"{unit.unit_id}  "
            f"<span style='color:{theme.TEXT_MUTED};'>· {unit.vehicle_profile.category.replace('_', ' ')}</span>"
        )
        title.setTextFormat(Qt.TextFormat.RichText)
        info.addWidget(title)

        eta_s = int(rec.estimated_eta.total_seconds())
        minutes, seconds = divmod(eta_s, 60)
        sub = QLabel(
            f"<span style='color:{theme.TEXT_SUBTLE};'>"
            f"ETA ~{minutes}:{seconds:02d} · match {rec.match_quality:.2f}"
            f"</span>"
        )
        sub.setTextFormat(Qt.TextFormat.RichText)
        info.addWidget(sub)

        lay.addLayout(info, 1)

        assign = QPushButton("Assign")
        assign.setFixedWidth(84)
        assign.setEnabled(unit.status == UnitStatus.AVAILABLE)
        assign.clicked.connect(lambda _c, u=unit.unit_id: self._assign(u))
        lay.addWidget(assign)
        return row

    def _assign(self, unit_id: str) -> None:
        if self._incident_id is None or self.app.dispatch is None:
            return
        try:
            self.app.dispatch.assign_unit(self._incident_id, unit_id)
        except Exception as err:
            _log.warning(
                "suggestion_assign_failed",
                incident_id=self._incident_id,
                unit_id=unit_id,
                error=str(err),
            )

    def _clear_list(self) -> None:
        while self._list_layout.count() > 1:
            item = self._list_layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.deleteLater()

    def _clear_codes(self) -> None:
        while self._code_row.count():
            item = self._code_row.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.deleteLater()
