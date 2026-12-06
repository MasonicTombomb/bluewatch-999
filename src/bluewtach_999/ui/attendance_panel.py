"""Attendance (predetermined attendance / PDA) panel — Phase 17 UI.

Docked on the Dispatch Console alongside ``SuggestionPanel``. For the
currently selected incident, it shows:

- the attached attendance card (or a one-click "Apply PDA" button when
  no card is attached but the incident carries a service code),
- per-slot progress (assigned / on-scene vs required), and
- any required equipment that isn't yet on scene (red flag).

Updates live on incident, unit-status and dispatch events.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application
from ..app.logging_manager import get_logger
from ..core.events import (
    TOPIC_DISPATCH_ASSIGNED,
    TOPIC_INCIDENT_CREATED,
    TOPIC_INCIDENT_UPDATED,
    TOPIC_UNIT_STATUS_CHANGED,
)
from . import theme

_log = get_logger(__name__)


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


class AttendancePanel(QWidget):
    """Live predetermined-attendance progress for the selected incident."""

    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self._incident_id: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        header = QLabel("ATTENDANCE / PDA")
        header.setProperty("role", "section-header")
        root.addWidget(header)

        self._subtitle = QLabel("Select an incident to see its attendance card.")
        self._subtitle.setWordWrap(True)
        self._subtitle.setStyleSheet(f"color: {theme.TEXT_MUTED};")
        root.addWidget(self._subtitle)

        self._apply_btn = QPushButton("Apply PDA")
        self._apply_btn.setToolTip(
            "Dispatch every slot in the predetermined attendance plan "
            "for this incident's service code."
        )
        self._apply_btn.clicked.connect(self._apply)
        self._apply_btn.setEnabled(False)
        root.addWidget(self._apply_btn)

        self._card_label = QLabel()
        self._card_label.setWordWrap(True)
        self._card_label.setStyleSheet(f"color: {theme.TEXT_SUBTLE};")
        root.addWidget(self._card_label)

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

        self._missing_label = QLabel()
        self._missing_label.setWordWrap(True)
        self._missing_label.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(self._missing_label)

        bus = app.event_bus
        bus.subscribe(TOPIC_INCIDENT_CREATED, self._on_change, deliver=_qt_deliver)
        bus.subscribe(TOPIC_INCIDENT_UPDATED, self._on_change, deliver=_qt_deliver)
        bus.subscribe(TOPIC_UNIT_STATUS_CHANGED, self._on_change, deliver=_qt_deliver)
        bus.subscribe(TOPIC_DISPATCH_ASSIGNED, self._on_change, deliver=_qt_deliver)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_incident(self, incident_id: str | None) -> None:
        self._incident_id = incident_id
        self._refresh()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _on_change(self, _payload: Any) -> None:
        self._refresh()

    def _refresh(self) -> None:
        self._clear_slots()
        self._missing_label.setText("")
        if (
            self._incident_id is None
            or self.app.incidents is None
            or self.app.dispatch is None
            or self.app.attendance is None
        ):
            self._subtitle.setText(
                "Select an incident to see its attendance card."
            )
            self._card_label.setText("")
            self._apply_btn.setEnabled(False)
            return

        try:
            incident = self.app.incidents.get(self._incident_id)
        except Exception:
            self._subtitle.setText("Incident not found.")
            self._apply_btn.setEnabled(False)
            return

        self._subtitle.setText(
            f"{incident.incident_id} · {incident.service.value.upper()} · "
            f"{incident.priority} · {incident.status.value}"
        )

        card = None
        if incident.attendance_card_id:
            card = self.app.attendance.get(incident.attendance_card_id)
        elif incident.code:
            card = self.app.attendance.for_code(
                incident.service, incident.code, incident.priority
            )

        if card is None:
            self._card_label.setText(
                f"<i>No PDA available for "
                f"{incident.service.value}/{incident.code or '—'}/"
                f"{incident.priority}.</i>"
            )
            self._card_label.setTextFormat(Qt.TextFormat.RichText)
            self._apply_btn.setEnabled(False)
            return

        self._card_label.setTextFormat(Qt.TextFormat.PlainText)
        self._card_label.setText(
            card.display_name or card.card_id
        )
        self._apply_btn.setEnabled(not incident.attendance_card_id)
        self._apply_btn.setText(
            "Apply PDA" if not incident.attendance_card_id else "PDA applied"
        )

        progress = self.app.dispatch.attendance_progress(incident.incident_id)
        if progress is None:
            # Not applied yet — preview card slots with zeroed progress.
            for slot in card.slots:
                self._list_layout.insertWidget(
                    self._list_layout.count() - 1,
                    self._build_preview_row(slot),
                )
            return

        for slot in progress.slots:
            self._list_layout.insertWidget(
                self._list_layout.count() - 1,
                self._build_progress_row(slot),
            )
        if progress.missing_equipment:
            items = ", ".join(progress.missing_equipment)
            self._missing_label.setText(
                f"<span style='color:{theme.STATUS_WARN};'>"
                f"Awaiting equipment: {items}</span>"
            )
        else:
            self._missing_label.setText(
                f"<span style='color:{theme.STATUS_OK};'>"
                "All required equipment on scene.</span>"
            )

    def _build_preview_row(self, slot: Any) -> QWidget:
        row = QWidget()
        row.setAutoFillBackground(True)
        pal = row.palette()
        pal.setColor(row.backgroundRole(), QColor(theme.BG_PANEL))
        row.setPalette(pal)
        lay = QHBoxLayout(row)
        lay.setContentsMargins(8, 6, 8, 6)
        label = QLabel(
            f"{slot.category.replace('_', ' ')} × {slot.count}"
            f"{'' if slot.mandatory else '  (optional)'}"
        )
        lay.addWidget(label, 1)
        pending = QLabel("pending")
        pending.setStyleSheet(f"color: {theme.TEXT_SUBTLE};")
        lay.addWidget(pending)
        return row

    def _build_progress_row(self, slot_progress: Any) -> QWidget:
        row = QWidget()
        row.setAutoFillBackground(True)
        pal = row.palette()
        pal.setColor(row.backgroundRole(), QColor(theme.BG_PANEL))
        row.setPalette(pal)
        lay = QVBoxLayout(row)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(2)

        hdr = QLabel(
            f"{slot_progress.category.replace('_', ' ')} × {slot_progress.required}"
            f"{'' if slot_progress.mandatory else '  (optional)'}"
        )
        lay.addWidget(hdr)

        bar = QProgressBar()
        bar.setMinimum(0)
        bar.setMaximum(max(slot_progress.required, 1))
        bar.setValue(slot_progress.on_scene)
        bar.setFormat(
            f"on scene {slot_progress.on_scene}/{slot_progress.required} · "
            f"assigned {slot_progress.assigned}"
        )
        bar.setTextVisible(True)
        lay.addWidget(bar)
        return row

    def _apply(self) -> None:
        if (
            self._incident_id is None
            or self.app.dispatch is None
            or self.app.incidents is None
            or self.app.attendance is None
        ):
            return
        try:
            incident = self.app.incidents.get(self._incident_id)
        except Exception:
            return
        card = None
        if incident.attendance_card_id:
            card = self.app.attendance.get(incident.attendance_card_id)
        elif incident.code:
            card = self.app.attendance.for_code(
                incident.service, incident.code, incident.priority
            )
        if card is None:
            # No matching card — nothing to review. Keep the legacy
            # fast-path so Apply PDA still does something.
            try:
                self.app.dispatch.apply_attendance_card(self._incident_id)
            except Exception as err:
                _log.warning(
                    "attendance_apply_failed",
                    incident_id=self._incident_id,
                    error=str(err),
                )
            self._refresh()
            return
        from .attendance_dispatch_dialog import AttendanceDispatchDialog

        dialog = AttendanceDispatchDialog(
            self.app,
            incident_id=self._incident_id,
            card=card,
            parent=self,
        )
        dialog.finished.connect(lambda _: self._refresh())
        dialog.show()

    def _clear_slots(self) -> None:
        while self._list_layout.count() > 1:
            item = self._list_layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.deleteLater()
