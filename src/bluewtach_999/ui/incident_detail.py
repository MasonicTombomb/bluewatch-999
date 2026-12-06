"""Incident detail window — opens when a row in the queue is activated."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application
from ..core.events import (
    TOPIC_CALL_ANSWERED,
    TOPIC_INCIDENT_UPDATED,
    TOPIC_UNIT_STATUS_CHANGED,
)
from . import theme
from .code_badge import make_code_badge


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


class IncidentDetailWindow(QMainWindow):
    def __init__(self, app: Application, incident_id: str) -> None:
        super().__init__()
        self.app = app
        self.incident_id = incident_id
        self.setWindowTitle(f"Incident {incident_id}")
        self.resize(480, 520)

        root = QWidget(self)
        root_lay = QVBoxLayout(root)
        root_lay.setContentsMargins(16, 12, 16, 12)
        root_lay.setSpacing(12)

        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        self._title_label = QLabel()
        title_font = QFont()
        title_font.setPointSize(16)
        title_font.setWeight(QFont.Weight.Bold)
        self._title_label.setFont(title_font)
        title_row.addWidget(self._title_label, 1)
        self._badge_slot = QHBoxLayout()
        self._badge_slot.setSpacing(4)
        title_row.addLayout(self._badge_slot)
        root_lay.addLayout(title_row)

        self._subtitle_label = QLabel()
        self._subtitle_label.setProperty("role", "section-header")
        root_lay.addWidget(self._subtitle_label)

        form_container = QWidget()
        form = QFormLayout(form_container)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setHorizontalSpacing(24)
        self._service_val = QLabel()
        self._priority_val = QLabel()
        self._status_val = QLabel()
        self._location_val = QLabel()
        for label, value in [
            ("Service", self._service_val),
            ("Priority", self._priority_val),
            ("Status", self._status_val),
            ("Location", self._location_val),
        ]:
            hdr = QLabel(label)
            hdr.setProperty("role", "section-header")
            form.addRow(hdr, value)
        root_lay.addWidget(form_container)

        units_hdr = QLabel("ASSIGNED UNITS")
        units_hdr.setProperty("role", "section-header")
        root_lay.addWidget(units_hdr)
        self._units_label = QLabel()
        self._units_label.setWordWrap(True)
        root_lay.addWidget(self._units_label)

        command_row = QHBoxLayout()
        command_row.setSpacing(8)
        self._command_btn = QPushButton("Command")
        self._command_btn.setToolTip("Open the incident-command window.")
        self._command_btn.clicked.connect(self._open_command)
        self._declare_btn = QPushButton("Declare Major Incident")
        self._declare_btn.clicked.connect(self._declare_major)
        self._radio_btn = QPushButton("Radio")
        self._radio_btn.setToolTip(
            "Open the radio window filtered to this incident's traffic."
        )
        self._radio_btn.clicked.connect(self._open_radio)
        self._pre_alert_btn = QPushButton("Pre-alert")
        self._pre_alert_btn.setToolTip(
            "Draft and send an ATMIST pre-alert to the destination hospital."
        )
        self._pre_alert_btn.clicked.connect(self._open_pre_alert)
        self._pda_btn = QPushButton("Apply PDA")
        self._pda_btn.setToolTip(
            "Dispatch every slot in the predetermined attendance plan "
            "for this incident."
        )
        self._pda_btn.clicked.connect(self._apply_pda)
        self._assess_btn = QPushButton("Assess")
        self._assess_btn.setToolTip(
            "Record an on-scene clinical assessment for this incident."
        )
        self._assess_btn.clicked.connect(self._open_assessment)
        self._centre_btn = QPushButton("Centre map")
        self._centre_btn.setToolTip(
            "Pan the GIS map to this incident's location."
        )
        self._centre_btn.clicked.connect(self._centre_map)
        command_row.addWidget(self._command_btn)
        command_row.addWidget(self._declare_btn)
        command_row.addWidget(self._radio_btn)
        command_row.addWidget(self._pre_alert_btn)
        command_row.addWidget(self._pda_btn)
        command_row.addWidget(self._assess_btn)
        command_row.addWidget(self._centre_btn)
        command_row.addStretch(1)
        root_lay.addLayout(command_row)

        target_hdr = QLabel("RESPONSE TARGET")
        target_hdr.setProperty("role", "section-header")
        root_lay.addWidget(target_hdr)
        self._target_bar = QProgressBar()
        self._target_bar.setTextVisible(True)
        self._target_bar.setFormat("—")
        self._target_bar.setMinimum(0)
        self._target_bar.setMaximum(100)
        root_lay.addWidget(self._target_bar)

        briefing_hdr = QLabel("BRIEFING")
        briefing_hdr.setProperty("role", "section-header")
        root_lay.addWidget(briefing_hdr)
        self._briefing_label = QLabel("—")
        self._briefing_label.setWordWrap(True)
        self._briefing_label.setTextFormat(Qt.TextFormat.RichText)
        self._briefing_label.setStyleSheet(
            f"background-color: {theme.BG_PANEL};"
            f" color: {theme.TEXT_PRIMARY};"
            " padding: 8px; border-radius: 4px;"
        )
        root_lay.addWidget(self._briefing_label)

        missing_hdr = QLabel("MISSING EQUIPMENT")
        missing_hdr.setProperty("role", "section-header")
        root_lay.addWidget(missing_hdr)
        self._missing_label = QLabel("—")
        self._missing_label.setWordWrap(True)
        self._missing_label.setTextFormat(Qt.TextFormat.RichText)
        root_lay.addWidget(self._missing_label)

        transcript_hdr = QLabel("CALL TRANSCRIPT")
        transcript_hdr.setProperty("role", "section-header")
        root_lay.addWidget(transcript_hdr)
        self._transcript = QPlainTextEdit()
        self._transcript.setReadOnly(True)
        self._transcript.setPlaceholderText("No call transcript.")
        self._transcript.setMaximumHeight(140)
        root_lay.addWidget(self._transcript)

        timeline_hdr = QLabel("TIMELINE")
        timeline_hdr.setProperty("role", "section-header")
        root_lay.addWidget(timeline_hdr)
        self._timeline = QPlainTextEdit()
        self._timeline.setReadOnly(True)
        self._timeline.setPlaceholderText("No events yet.")
        root_lay.addWidget(self._timeline, 1)

        self.setCentralWidget(root)

        app.event_bus.subscribe(
            TOPIC_INCIDENT_UPDATED, self._on_incident_update, deliver=_qt_deliver
        )
        app.event_bus.subscribe(
            TOPIC_UNIT_STATUS_CHANGED, self._on_unit_status, deliver=_qt_deliver
        )
        app.event_bus.subscribe(
            TOPIC_CALL_ANSWERED, self._on_call_answered, deliver=_qt_deliver
        )

        self._refresh()

        # Tick the response-target bar every second — stops ticking
        # when the window is hidden.
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._tick_target)
        self._tick.start()

    def _tick_target(self) -> None:
        if self.app.incidents is None:
            return
        try:
            incident = self.app.incidents.get(self.incident_id)
        except Exception:
            return
        self._refresh_target(incident)

    def _refresh(self) -> None:
        if self.app.incidents is None:
            return
        try:
            incident = self.app.incidents.get(self.incident_id)
        except Exception:
            return
        self._title_label.setText(incident.title)
        self._subtitle_label.setText(
            f"{incident.incident_id} · opened {incident.created_at:%H:%M:%S}"
        )
        self._service_val.setText(incident.service.value.replace("_", "/"))
        self._service_val.setStyleSheet(f"color: {theme.service_colour(incident.service)}")
        self._priority_val.setText(str(incident.priority))
        self._priority_val.setStyleSheet(
            f"color: {theme.priority_colour(str(incident.priority))}"
        )
        self._refresh_badge(incident.code)
        self._status_val.setText(incident.status.value)
        self._location_val.setText(
            f"{incident.location.lat:.5f}, {incident.location.lon:.5f}"
        )
        self._units_label.setText(
            ", ".join(incident.assigned_units) if incident.assigned_units else "— none —"
        )
        self._refresh_pda(incident)
        self._refresh_briefing(incident)
        self._refresh_target(incident)

        # Call transcript.
        self._transcript.clear()
        for entry in incident.transcript:
            tag = {"call_taker": "You", "caller": "Caller", "system": "System"}.get(
                entry.speaker, entry.speaker
            )
            self._transcript.appendPlainText(f"[{tag}] {entry.text}")

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _on_incident_update(self, payload: Any) -> None:
        if getattr(payload, "incident_id", None) != self.incident_id:
            return
        self._append_timeline(f"Incident → {payload.status.value}")
        self._refresh()

    def _on_unit_status(self, payload: Any) -> None:
        if self.app.incidents is None:
            return
        try:
            incident = self.app.incidents.get(self.incident_id)
        except Exception:
            return
        if payload.unit_id not in incident.assigned_units:
            return
        self._append_timeline(
            f"{payload.unit_id}: {payload.previous.value} → {payload.current.value}"
        )
        self._refresh()

    def _on_call_answered(self, payload: Any) -> None:
        if getattr(payload, "incident_id", None) != self.incident_id:
            return
        self._refresh()

    def _refresh_badge(self, code: str | None) -> None:
        while self._badge_slot.count():
            item = self._badge_slot.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.deleteLater()
        if not code or self.app.dispatch is None:
            return
        code_obj = self.app.dispatch.get_code(code)
        if code_obj is None:
            return
        self._badge_slot.addWidget(make_code_badge(code_obj))

    def _append_timeline(self, text: str) -> None:
        from datetime import datetime

        self._timeline.appendPlainText(f"[{datetime.now():%H:%M:%S}] {text}")

    def _open_command(self) -> None:
        from .incident_command_window import IncidentCommandWindow

        self._command_window = IncidentCommandWindow(self.app, self.incident_id)
        self._command_window.show()

    def _declare_major(self) -> None:
        if self.app.dispatch is None:
            return
        try:
            self.app.dispatch.declare_major_incident(
                self.incident_id, reason="declared_from_incident_detail"
            )
        except Exception:
            # Command service may not be wired in headless tests.
            return
        self._open_command()

    def _open_radio(self) -> None:
        from .radio_window import RadioWindow

        self._radio_window = RadioWindow(self.app, incident_id=self.incident_id)
        self._radio_window.show()

    def _open_pre_alert(self) -> None:
        if self.app.pre_alert is None:
            return
        try:
            draft = self.app.pre_alert.draft_for_incident(self.incident_id)
        except Exception:
            return
        from .pre_alert_dialog import PreAlertDialog

        self._pre_alert_dialog = PreAlertDialog(self.app, draft, parent=self)
        self._pre_alert_dialog.show()

    def _refresh_target(self, incident: Any) -> None:
        """Draw the response-target bar for the incident.

        Green inside target, orange at ≥80%, red over. Freezes once a
        unit arrives on scene (the clock stops; label flips to the
        actual response time).
        """
        from datetime import UTC, datetime

        target_s = 0
        if self.app.dispatch is not None:
            try:
                cat = self.app.dispatch.priorities()
                if cat is not None:
                    target_s = int(cat.band(incident.priority).target_response_seconds)
            except Exception:
                target_s = 0
        if target_s <= 0:
            self._target_bar.setFormat("no target set")
            self._target_bar.setValue(0)
            return
        elapsed = int(
            (datetime.now(UTC) - incident.created_at).total_seconds()
        )
        # Freeze once anything is on scene.
        first_arrival = getattr(incident, "first_on_scene_at", None)
        if first_arrival is not None:
            elapsed = int((first_arrival - incident.created_at).total_seconds())
        pct = max(0, min(100, int(100 * elapsed / target_s)))
        self._target_bar.setValue(pct)
        label = f"{elapsed // 60}:{elapsed % 60:02d} / {target_s // 60}:00"
        if first_arrival is not None:
            label = f"first on scene in {label}"
        self._target_bar.setFormat(label)
        if elapsed >= target_s:
            colour = theme.STATUS_WARN
        elif elapsed >= target_s * 0.8:
            colour = theme.STATUS_ACTIVE
        else:
            colour = theme.STATUS_OK
        self._target_bar.setStyleSheet(
            "QProgressBar { border: 1px solid "
            f"{theme.BG_PANEL}; border-radius: 3px;"
            f" background-color: {theme.BG_PANEL}; color: {theme.TEXT_PRIMARY};"
            " text-align: center; }"
            "QProgressBar::chunk { background-color: " + colour + "; }"
        )

    def _refresh_briefing(self, incident: Any) -> None:
        """Render a sim-dispatch-style mission briefing from call data.

        Pulls the original call's summary and opening line, then the
        gathered-info key/values the call-taker captured, so the
        dispatcher sees a single scannable block without hunting
        through the transcript.
        """
        bits: list[str] = []
        if self.app.calls is not None and incident.call_id:
            try:
                call = self.app.calls.get_call(incident.call_id)
            except Exception:
                call = None
            if call is not None and call.summary:
                bits.append(f"<b>Summary.</b> {call.summary.strip()}")
            if call is not None and call.opening_line:
                bits.append(
                    f"<b>Caller.</b> &ldquo;{call.opening_line.strip()}&rdquo;"
                )
        gathered = getattr(incident, "gathered_info", None) or {}
        if gathered:
            pairs = ", ".join(
                f"{k.replace('_', ' ')}: {v}" for k, v in gathered.items()
            )
            bits.append(f"<b>Confirmed.</b> {pairs}")
        if incident.patient is not None:
            p = incident.patient
            pat = []
            if p.age is not None:
                pat.append(f"{p.age} y/o")
            if p.sex is not None:
                pat.append(p.sex.value)
            if p.presenting_condition:
                pat.append(p.presenting_condition)
            if pat:
                bits.append(f"<b>Patient.</b> {' · '.join(pat)}")
        if not bits:
            self._briefing_label.setText(
                "<i>Awaiting call-taker handover.</i>"
            )
            return
        self._briefing_label.setText("<br>".join(bits))

    def _refresh_pda(self, incident: Any) -> None:
        """Keep the Apply-PDA button and missing-equipment line in sync."""
        has_card = bool(incident.attendance_card_id)
        can_apply = (
            self.app.dispatch is not None
            and self.app.attendance is not None
            and not has_card
            and incident.code is not None
            and self.app.attendance.for_code(
                incident.service, incident.code, incident.priority
            )
            is not None
        )
        self._pda_btn.setEnabled(can_apply)
        self._pda_btn.setText("PDA applied" if has_card else "Apply PDA")

        if not has_card or self.app.dispatch is None:
            if incident.required_equipment:
                self._missing_label.setText(
                    ", ".join(incident.required_equipment)
                )
            else:
                self._missing_label.setText("—")
            return

        try:
            progress = self.app.dispatch.attendance_progress(self.incident_id)
        except Exception:
            self._missing_label.setText("—")
            return
        if progress is None:
            self._missing_label.setText("—")
            return
        if progress.missing_equipment:
            items = ", ".join(progress.missing_equipment)
            self._missing_label.setText(
                f"<span style='color:{theme.STATUS_WARN};'>"
                f"Awaiting: {items}</span>"
            )
        else:
            self._missing_label.setText(
                f"<span style='color:{theme.STATUS_OK};'>"
                "All required equipment on scene.</span>"
            )

    def _centre_map(self) -> None:
        """Pan the GIS map to the incident's location.

        Uses whichever MapWindow is registered on the shared
        WindowManager so the pan works whether the window is docked,
        floating or hidden.
        """
        if self.app.incidents is None:
            return
        try:
            incident = self.app.incidents.get(self.incident_id)
        except Exception:
            return
        map_win = getattr(self.app, "map_window", None) or self._find_map_window()
        if map_win is None:
            return
        import json

        try:
            map_win.bridge.viewRequested.emit(
                json.dumps(
                    {
                        "latitude": incident.location.lat,
                        "longitude": incident.location.lon,
                        "zoom": 16,
                    }
                )
            )
        except Exception:
            return
        try:
            map_win.show()
            map_win.raise_()
        except Exception:
            pass

    def _find_map_window(self) -> Any:
        node: Any = self.parent()
        while node is not None:
            windows = getattr(node, "windows", None)
            if windows is not None and getattr(windows, "map", None) is not None:
                return windows.map
            node = node.parent() if hasattr(node, "parent") else None
        return None

    def _open_assessment(self) -> None:
        from .clinical_assessment_window import ClinicalAssessmentWindow

        self._assessment_window = ClinicalAssessmentWindow(self.app, self.incident_id)
        self._assessment_window.show()

    def _apply_pda(self) -> None:
        if (
            self.app.dispatch is None
            or self.app.attendance is None
            or self.app.incidents is None
        ):
            return
        try:
            incident = self.app.incidents.get(self.incident_id)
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
            try:
                self.app.dispatch.apply_attendance_card(self.incident_id)
            except Exception:
                return
            self._refresh()
            return
        from .attendance_dispatch_dialog import AttendanceDispatchDialog

        self._pda_dialog = AttendanceDispatchDialog(
            self.app, incident_id=self.incident_id, card=card, parent=self
        )
        self._pda_dialog.finished.connect(lambda _: self._refresh())
        self._pda_dialog.show()
