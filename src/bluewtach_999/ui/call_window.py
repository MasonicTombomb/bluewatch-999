"""Call-handling window — the player takes the call.

Layout:

    ┌──────────────────────────────────────────────────┐
    │  <caller behaviour tag>      <call id · priority> │
    ├────────────────────┬─────────────────────────────┤
    │                    │  Gathered info              │
    │  Transcript        │  ----------------           │
    │  (scrolling)       │  vehicle_count: 2           │
    │                    │  persons_trapped: true      │
    │                    │                             │
    ├────────────────────┤  Caller tags                │
    │  Available         │  - panicked                 │
    │  questions         │                             │
    │  (buttons)         │                             │
    └────────────────────┴─────────────────────────────┘
    [  Classify & dispatch   |   Abandon call  ]

The player picks questions in any order; each click fires
``CallService.submit_answer``. Available-question list refreshes from the
service after every answer. Classify & dispatch closes the call and the
Dispatch Console takes over resourcing.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont
from PyQt6.QtWidgets import (
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application
from ..app.logging_manager import get_logger
from ..core.enums import CallerBehaviour
from ..core.events import (
    TOPIC_CALL_ANSWERED,
    TOPIC_CALL_STARTED,
    TOPIC_INCIDENT_ESCALATED,
)
from ..core.models import LatLon, TranscriptEntry
from . import theme

_log = get_logger(__name__)


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


class CallWindow(QMainWindow):
    callCompleted = pyqtSignal(str)  # incident_id

    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self.setWindowTitle("Bluewatch: 999 — Call Handling")
        self.resize(900, 620)

        self._active_incident: str | None = None
        # Generator / chain-driver calls arrive via TOPIC_CALL_STARTED
        # without the operator ever pressing "Take next call". Queue
        # them here so a single Accept banner handles them in order.
        self._pending: list[str] = []

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # --- pending-call banner (hidden when nothing is queued) ---
        self._banner = QWidget()
        banner_lay = QHBoxLayout(self._banner)
        banner_lay.setContentsMargins(10, 6, 10, 6)
        banner_lay.setSpacing(10)
        self._banner.setAutoFillBackground(True)
        self._banner.setStyleSheet(
            f"background-color: {theme.BG_PANEL};"
            f" border-left: 4px solid {theme.STATUS_WARN};"
            " border-radius: 4px;"
        )
        self._banner_label = QLabel("")
        bf = QFont()
        bf.setWeight(QFont.Weight.Bold)
        self._banner_label.setFont(bf)
        banner_lay.addWidget(self._banner_label, 1)
        self._accept_btn = QPushButton("Accept call")
        self._accept_btn.setDefault(True)
        self._accept_btn.clicked.connect(self._accept_pending)
        banner_lay.addWidget(self._accept_btn)
        self._banner.setVisible(False)
        root.addWidget(self._banner)

        # --- header: title + chips ---
        header = QHBoxLayout()
        header.setSpacing(10)
        self._header_left = QLabel("No active call")
        f = QFont()
        f.setPointSize(14)
        f.setWeight(QFont.Weight.Bold)
        self._header_left.setFont(f)
        header.addWidget(self._header_left, 1)
        self._priority_chip = _Chip("")
        self._service_chip = _Chip("")
        self._behaviour_chip = _Chip("")
        for chip in (
            self._priority_chip,
            self._service_chip,
            self._behaviour_chip,
        ):
            chip.hide()
            header.addWidget(chip)
        self._header_right = QLabel("")
        self._header_right.setProperty("role", "section-header")
        header.addWidget(self._header_right)
        root.addLayout(header)

        # Opening-line callout — the caller's first spoken line, kept
        # visible even when the transcript scrolls away.
        self._opening_line = QLabel("")
        self._opening_line.setWordWrap(True)
        self._opening_line.setTextFormat(Qt.TextFormat.RichText)
        self._opening_line.setStyleSheet(
            f"background-color: {theme.BG_PANEL};"
            f" color: {theme.TEXT_PRIMARY};"
            f" border-left: 3px solid {theme.STATUS_ACTIVE};"
            " padding: 8px 10px; border-radius: 3px;"
        )
        self._opening_line.setVisible(False)
        root.addWidget(self._opening_line)

        # Progress strip: answered / total questions.
        self._progress = QProgressBar()
        self._progress.setFormat("—")
        self._progress.setMinimum(0)
        self._progress.setMaximum(1)
        self._progress.setValue(0)
        self._progress.setTextVisible(True)
        root.addWidget(self._progress)

        # --- splitter: transcript+questions / info panel ---
        split = QSplitter(Qt.Orientation.Horizontal)

        left = QWidget()
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.setSpacing(6)

        transcript_header = QLabel("TRANSCRIPT")
        transcript_header.setProperty("role", "section-header")
        left_lay.addWidget(transcript_header)
        self._transcript = QPlainTextEdit()
        self._transcript.setReadOnly(True)
        self._transcript.setPlaceholderText("Call opening will appear here.")
        left_lay.addWidget(self._transcript, 1)

        script_header = QLabel("SCRIPT — NEXT QUESTION")
        script_header.setProperty("role", "section-header")
        left_lay.addWidget(script_header)
        self._script_card = QFrame()
        self._script_card.setStyleSheet(
            f"background-color: {theme.BG_PANEL}; border-radius: 4px;"
        )
        sc_lay = QVBoxLayout(self._script_card)
        sc_lay.setContentsMargins(10, 8, 10, 8)
        sc_lay.setSpacing(6)
        self._script_prompt = QLabel("—")
        self._script_prompt.setWordWrap(True)
        pf = QFont()
        pf.setPointSize(11)
        pf.setWeight(QFont.Weight.Bold)
        self._script_prompt.setFont(pf)
        sc_lay.addWidget(self._script_prompt)
        # Caller-typing indicator — cycles dots while the delayed
        # reply is in flight so the operator can see the caller "is
        # responding" rather than stare at a dead card.
        self._typing_label = QLabel("")
        self._typing_label.setStyleSheet(f"color: {theme.TEXT_MUTED};")
        self._typing_label.setVisible(False)
        sc_lay.addWidget(self._typing_label)

        script_btn_row = QHBoxLayout()
        self._script_ask_btn = QPushButton("Ask (Return)")
        self._script_ask_btn.setShortcut(Qt.Key.Key_Return)
        self._script_ask_btn.clicked.connect(self._on_ask_script)
        self._script_skip_btn = QPushButton("Skip (optional)")
        self._script_skip_btn.setToolTip(
            "Mark this step as unknown and move on without asking."
        )
        self._script_skip_btn.clicked.connect(self._on_skip_script)
        self._script_replay_btn = QPushButton("Rewind last")
        self._script_replay_btn.setToolTip(
            "Re-ask the last step — caller's reply gets re-rolled."
        )
        self._script_replay_btn.clicked.connect(self._on_rewind_script)
        script_btn_row.addWidget(self._script_ask_btn)
        script_btn_row.addWidget(self._script_skip_btn)
        script_btn_row.addWidget(self._script_replay_btn)
        script_btn_row.addStretch(1)
        sc_lay.addLayout(script_btn_row)

        self._typing_timer = QTimer(self)
        self._typing_timer.setInterval(400)
        self._typing_timer.timeout.connect(self._tick_typing)
        self._typing_dots = 0

        # Manual-mode capture row — only shown when the operator has
        # disabled auto-fill in preferences. Lets the operator type
        # the value they heard (or hit "Autofill from caller" to pull
        # the scenario's resolved value in).
        self._capture_row = QFrame()
        self._capture_row.setStyleSheet(
            f"background-color: {theme.BG_PANEL};"
            f" border-left: 3px solid {theme.STATUS_OK};"
            " border-radius: 3px;"
        )
        cap_lay = QHBoxLayout(self._capture_row)
        cap_lay.setContentsMargins(8, 6, 8, 6)
        cap_lay.setSpacing(6)
        cap_lay.addWidget(QLabel("Record:"))
        self._capture_edit = QLineEdit()
        self._capture_edit.setPlaceholderText(
            "Type what you heard, or Autofill"
        )
        self._capture_edit.returnPressed.connect(self._on_capture_record)
        cap_lay.addWidget(self._capture_edit, 1)
        self._capture_record_btn = QPushButton("Record")
        self._capture_record_btn.clicked.connect(self._on_capture_record)
        cap_lay.addWidget(self._capture_record_btn)
        self._capture_autofill_btn = QPushButton("Autofill")
        self._capture_autofill_btn.setToolTip(
            "Pull in the caller's answer from the scripted scenario."
        )
        self._capture_autofill_btn.clicked.connect(self._on_capture_autofill)
        cap_lay.addWidget(self._capture_autofill_btn)
        self._capture_row.setVisible(False)
        # Pending step waiting on manual capture: (step, reply, autofill_value).
        self._pending_capture: Any = None
        sc_lay.addWidget(self._capture_row)

        left_lay.addWidget(self._script_card)

        q_header = QLabel("EXTRA QUESTIONS")
        q_header.setProperty("role", "section-header")
        left_lay.addWidget(q_header)
        self._question_area = QScrollArea()
        self._question_area.setWidgetResizable(True)
        self._question_host = QWidget()
        self._question_lay = QVBoxLayout(self._question_host)
        self._question_lay.setContentsMargins(0, 0, 0, 0)
        self._question_lay.setSpacing(4)
        self._question_lay.addStretch(1)
        self._question_area.setWidget(self._question_host)
        left_lay.addWidget(self._question_area, 1)

        split.addWidget(left)

        # --- right pane: info + caller ---
        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(6)

        info_group = QGroupBox("GATHERED INFO")
        info_lay = QVBoxLayout(info_group)
        self._info_table = QTableWidget(0, 2)
        self._info_table.setHorizontalHeaderLabels(["Field", "Value"])
        self._info_table.verticalHeader().setVisible(False)
        self._info_table.setShowGrid(False)
        self._info_table.setAlternatingRowColors(True)
        self._info_table.setEditTriggers(
            self._info_table.EditTrigger.NoEditTriggers
        )
        hh = self._info_table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hh.setStretchLastSection(True)
        info_lay.addWidget(self._info_table)
        self._info_empty = QLabel("No information yet — ask a question.")
        self._info_empty.setStyleSheet(f"color: {theme.TEXT_MUTED};")
        info_lay.addWidget(self._info_empty)
        right_lay.addWidget(info_group, 2)

        caller_group = QGroupBox("CALLER")
        caller_lay = QVBoxLayout(caller_group)
        self._caller_label = QLabel("—")
        self._caller_label.setWordWrap(True)
        self._caller_label.setTextFormat(Qt.TextFormat.RichText)
        caller_lay.addWidget(self._caller_label)
        right_lay.addWidget(caller_group, 1)

        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        root.addWidget(split, 1)

        # --- footer buttons ---
        footer = QHBoxLayout()
        self._classify_btn = QPushButton("Classify && release to dispatch")
        self._classify_btn.clicked.connect(self._on_classify)
        self._abandon_btn = QPushButton("Abandon call")
        self._abandon_btn.clicked.connect(self._on_abandon)
        self._new_call_btn = QPushButton("Take next call")
        self._new_call_btn.clicked.connect(self._on_new_call_from_menu)
        self._dispatch_now_btn = QPushButton("Dispatch now (PDA)")
        self._dispatch_now_btn.setToolTip(
            "Classify the call and immediately apply the predetermined "
            "attendance plan without opening the review dialog."
        )
        self._dispatch_now_btn.clicked.connect(self._on_dispatch_now)
        footer.addWidget(self._new_call_btn)
        footer.addStretch(1)
        footer.addWidget(self._abandon_btn)
        footer.addWidget(self._dispatch_now_btn)
        footer.addWidget(self._classify_btn)
        root.addLayout(footer)

        self.setCentralWidget(central)

        # Event subscriptions.
        bus = app.event_bus
        bus.subscribe(TOPIC_CALL_STARTED, self._on_call_started, deliver=_qt_deliver)
        bus.subscribe(TOPIC_CALL_ANSWERED, self._on_call_answered, deliver=_qt_deliver)
        bus.subscribe(TOPIC_INCIDENT_ESCALATED, self._on_escalated, deliver=_qt_deliver)

        self._refresh_buttons()

    # ------------------------------------------------------------------
    # Public entry points
    # ------------------------------------------------------------------

    def start_call_at(self, location: LatLon, call_id: str) -> None:
        """Start a specific call scenario at a known location."""
        if self.app.calls is None:
            QMessageBox.warning(self, "No calls", "Call catalogue is empty.")
            return
        incident = self.app.calls.start_call(call_id, location)
        self._active_incident = incident.incident_id
        self._refresh_from_incident()

    def pick_and_start_call_at(self, location: LatLon) -> bool:
        """Prompt for a call scenario, then start it at ``location``.

        Returns True if a call was actually started.
        """
        if self.app.calls is None:
            QMessageBox.warning(self, "No calls", "Call catalogue is empty.")
            return False
        catalogue = self.app.calls.all_calls()
        if not catalogue:
            QMessageBox.warning(self, "No calls", "Call catalogue is empty.")
            return False
        titles = [f"{c.call_id} — {c.title} [{c.service.value}]" for c in catalogue]
        picked, ok = QInputDialog.getItem(
            self,
            "Take next call",
            f"Call location: {location.lat:.5f}, {location.lon:.5f}\n\n"
            "Choose a call scenario:",
            titles,
            0,
            False,
        )
        if not ok:
            return False
        call_id = picked.split(" — ", 1)[0]
        self.start_call_at(location, call_id)
        return True

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _on_call_started(self, payload: Any) -> None:
        # Any CALL_STARTED event here is a call the operator has not
        # taken yet. If we're idle, adopt it straight away and raise
        # the window so it demands attention; otherwise queue it and
        # flash the banner.
        incident_id = payload.incident_id
        if incident_id == self._active_incident:
            self._refresh_from_incident()
            return
        if incident_id in self._pending:
            return
        self._pending.append(incident_id)
        if self._active_incident is None:
            self._accept_pending()
        else:
            self._refresh_banner()
        self.show()
        self.raise_()
        self.activateWindow()

    def _on_call_answered(self, payload: Any) -> None:
        if payload.incident_id != self._active_incident:
            return
        self._refresh_from_incident()

    def _on_escalated(self, payload: Any) -> None:
        if payload.incident_id != self._active_incident:
            return
        self._transcript.appendPlainText(
            f"[system] Incident escalated → {payload.stage_id}"
            + (f" — {payload.note}" if payload.note else "")
        )

    # ------------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------------

    def _on_new_call_from_menu(self) -> None:
        if self.app.gis is None:
            QMessageBox.warning(self, "No region", "GIS not loaded.")
            return
        # If a pending generator call is already waiting, accept it
        # instead of forcing the operator to pick one from a list.
        if self._pending and self._active_incident is None:
            self._accept_pending()
            return
        # Place the hand-rolled call at the region's default view
        # centre, then let the operator pick a scenario.
        v = self.app.gis.loaded_region.region.default_view
        self.pick_and_start_call_at(LatLon(lat=v.latitude, lon=v.longitude))

    def _on_classify(self) -> None:
        if self._active_incident is None or self.app.calls is None:
            return
        self.app.calls.complete_call(self._active_incident)
        self.callCompleted.emit(self._active_incident)
        completed_id = self._active_incident
        self._active_incident = None
        self._refresh_buttons()
        self._refresh_banner()
        if self._pending:
            # Drain the next queued generator call straight into the
            # same seat so a busy watch does not stall.
            self._accept_pending()
            return
        QMessageBox.information(
            self,
            "Call released",
            f"{completed_id} is now in the dispatch queue.",
        )

    def _on_abandon(self) -> None:
        if self._active_incident is None or self.app.calls is None:
            return
        self.app.calls.abandon_call(self._active_incident)
        self._active_incident = None
        self._refresh_from_incident()
        self._refresh_banner()

    def _on_dispatch_now(self) -> None:
        """Classify immediately and auto-fire the PDA on the incident.

        Shortcut for the common case where the operator has enough from
        the opening line + behaviour to roll resources straight away
        (P1 cardiac, confirmed fire, firearms in progress). The
        attendance-card fast-path is used — no review dialog.
        """
        if (
            self._active_incident is None
            or self.app.calls is None
            or self.app.dispatch is None
        ):
            return
        completed_id = self._active_incident
        try:
            self.app.calls.complete_call(completed_id)
        except Exception:
            _log.warning("dispatch_now_complete_failed", incident_id=completed_id)
            return
        self.callCompleted.emit(completed_id)
        try:
            self.app.dispatch.apply_attendance_card(completed_id)
        except Exception as err:
            _log.info(
                "dispatch_now_pda_skip",
                incident_id=completed_id,
                error=str(err),
            )
        self._active_incident = None
        self._refresh_buttons()
        self._refresh_banner()
        if self._pending:
            self._accept_pending()

    # ------------------------------------------------------------------
    # Pending queue
    # ------------------------------------------------------------------

    def _accept_pending(self) -> None:
        """Adopt the oldest queued generator call."""
        if not self._pending or self.app.incidents is None:
            self._refresh_banner()
            return
        incident_id = self._pending.pop(0)
        try:
            self.app.incidents.get(incident_id)
        except Exception:
            # Vanished before we could pick it up — try the next.
            self._accept_pending()
            return
        self._active_incident = incident_id
        self._refresh_from_incident()
        self._refresh_banner()
        self._pace_opening_line()

    def _pace_opening_line(self) -> None:
        """Lock the Ask button for a short beat so the opening line
        has room to land before the operator starts questioning."""
        self._script_ask_btn.setEnabled(False)
        self._script_skip_btn.setEnabled(False)
        self._typing_label.setVisible(True)
        self._typing_label.setText("Caller connecting…")
        self._typing_timer.stop()
        active = self._active_incident

        def _unlock() -> None:
            if self._active_incident != active:
                return
            self._typing_label.setVisible(False)
            self._refresh_from_incident()

        QTimer.singleShot(900, _unlock)

    def _refresh_banner(self) -> None:
        if not self._pending or self.app.incidents is None:
            self._banner.setVisible(False)
            return
        pending_id = self._pending[0]
        try:
            incident = self.app.incidents.get(pending_id)
        except Exception:
            self._pending.pop(0)
            self._refresh_banner()
            return
        extra = ""
        if len(self._pending) > 1:
            extra = f"  (+{len(self._pending) - 1} more waiting)"
        self._banner_label.setText(
            f"Incoming {incident.priority} "
            f"{incident.service.value.upper().replace('_', '/')} · "
            f"{incident.title}{extra}"
        )
        self._banner.setVisible(True)

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def _refresh_from_incident(self) -> None:
        self._clear_questions()
        if self._active_incident is None or self.app.incidents is None:
            self._header_left.setText("No active call")
            self._header_right.setText("")
            self._transcript.clear()
            self._info_table.setRowCount(0)
            self._info_empty.setVisible(True)
            self._info_empty.setText("No active call.")
            self._caller_label.setText("—")
            self._opening_line.setVisible(False)
            self._priority_chip.hide()
            self._service_chip.hide()
            self._behaviour_chip.hide()
            self._progress.setFormat("—")
            self._progress.setMaximum(1)
            self._progress.setValue(0)
            self._script_card.setVisible(False)
            self._script_ask_btn.setEnabled(False)
            self._script_skip_btn.setEnabled(False)
            self._script_replay_btn.setEnabled(False)
            self._typing_timer.stop()
            self._typing_label.setVisible(False)
            self._refresh_buttons()
            return
        incident = self.app.incidents.get(self._active_incident)
        call = (
            self.app.calls.get_call(incident.call_id or "")
            if self.app.calls
            else None
        )
        self._header_left.setText(incident.title)
        svc_colour = theme.service_colour(incident.service)
        self._header_right.setText(incident.incident_id)
        self._header_right.setStyleSheet(f"color: {theme.TEXT_SUBTLE}")

        # Chips.
        pri = str(incident.priority)
        self._priority_chip.set(
            pri, bg=theme.priority_colour(pri), fg="#111"
        )
        self._service_chip.set(
            incident.service.value.upper().replace("_", "/"),
            bg=svc_colour,
            fg="#111",
        )
        if call is not None:
            behaviour = call.caller.behaviour
            self._behaviour_chip.set(
                behaviour.value.replace("_", " "),
                bg=_behaviour_colour(behaviour),
                fg="#111",
            )
        else:
            self._behaviour_chip.hide()

        # Opening-line callout.
        if call is not None and call.opening_line:
            self._opening_line.setText(
                f"<i>&ldquo;{call.opening_line.strip()}&rdquo;</i>"
            )
            self._opening_line.setVisible(True)
        else:
            self._opening_line.setVisible(False)

        # Transcript.
        self._transcript.clear()
        for entry in incident.transcript:
            tag = {"call_taker": "You", "caller": "Caller", "system": "System"}.get(
                entry.speaker, entry.speaker
            )
            self._transcript.appendPlainText(f"[{tag}] {entry.text}")

        # Info table.
        self._refresh_info(incident.gathered_info)

        # Caller card.
        if call is not None:
            behaviour = call.caller.behaviour
            colour = _behaviour_colour(behaviour)
            lines = [
                f"<b>{call.caller.caller_type.replace('_', ' ').title()}</b>",
                f"Behaviour: <span style='color:{colour}'>{behaviour.value}</span>",
            ]
            if call.caller.info_error_rate:
                lines.append(
                    f"Error rate: {int(call.caller.info_error_rate * 100)}%"
                )
            if call.caller.answer_delay_multiplier not in (None, 1.0):
                lines.append(
                    f"Answer delay × {call.caller.answer_delay_multiplier:g}"
                )
            self._caller_label.setText("<br>".join(lines))

        # Scripted intake — drive the standard call-taker dialog.
        script_step = None
        script_total = 0
        script_asked = 0
        if self.app.call_scripts is not None and call is not None:
            script = self.app.call_scripts.script_for(call.service)
            if script is not None:
                script_total = len(script.steps)
                script_step = self.app.call_scripts.next_step(
                    self._active_incident, call
                )
                script_asked = script_total - len(
                    self.app.call_scripts.remaining(
                        self._active_incident, call
                    )
                )
        if script_step is not None:
            self._script_card.setVisible(True)
            self._script_prompt.setText(f"“{script_step.prompt}”")
            self._script_ask_btn.setEnabled(True)
            self._script_skip_btn.setEnabled(not script_step.required)
        else:
            self._script_card.setVisible(script_total > 0)
            self._script_prompt.setText(
                "Script complete — classify when ready."
            )
            self._script_ask_btn.setEnabled(False)
            self._script_skip_btn.setEnabled(False)
        # Rewind enabled whenever any step has been asked.
        has_history = False
        if self.app.call_scripts is not None and call is not None:
            has_history = bool(
                self.app.call_scripts._order.get(self._active_incident)
            )
        self._script_replay_btn.setEnabled(has_history)
        self._typing_label.setVisible(False)

        # Author-supplied branching questions still shown underneath.
        if self.app.calls is not None:
            for q in self.app.calls.available_questions(self._active_incident):
                self._add_question(q)

        total = script_total + len(call.questions if call else [])
        asked = script_asked + len(
            [
                qid
                for qid in (
                    self.app.calls._active[self._active_incident].asked_questions
                    if self.app.calls
                    and self._active_incident in self.app.calls._active
                    else set()
                )
            ]
        )
        self._progress.setMaximum(max(total, 1))
        self._progress.setValue(asked)
        if total == 0:
            self._progress.setFormat("no questions available")
        elif asked >= total:
            self._progress.setFormat(
                f"ready to classify — {asked}/{total} asked"
            )
        else:
            self._progress.setFormat(
                f"{asked}/{total} asked — {total - asked} remaining"
            )
        self._refresh_buttons()

    def _on_ask_script(self) -> None:
        """Fire the next scripted step for the active call.

        Two phases so the caller's reply lands after a behaviour-paced
        delay rather than instantly — makes the dialog feel real.
        """
        if (
            self._active_incident is None
            or self.app.call_scripts is None
            or self.app.calls is None
            or self.app.incidents is None
        ):
            return
        try:
            call = self.app.calls.get_call(
                self.app.incidents.get(self._active_incident).call_id or ""
            )
        except Exception:
            return
        step = self.app.call_scripts.next_step(self._active_incident, call)
        if step is None:
            return
        try:
            reply, value = self.app.call_scripts.prepare(
                self._active_incident, call, step
            )
        except Exception as err:
            _log.warning("call_script_prepare_failed", error=str(err))
            return

        # Operator line is already appended; render the "caller typing"
        # state until the delayed reply lands.
        self._script_ask_btn.setEnabled(False)
        self._script_skip_btn.setEnabled(False)
        self._script_replay_btn.setEnabled(False)
        self._script_prompt.setText("…")
        self._typing_dots = 0
        self._typing_label.setVisible(True)
        self._typing_label.setText("Caller responding.")
        self._typing_timer.start()
        self._refresh_from_incident_transcript_only()

        delay_ms = self.app.call_scripts.reply_delay_ms(call, step)
        incident_id = self._active_incident

        def _land() -> None:
            self._typing_timer.stop()
            self._typing_label.setVisible(False)
            # Window may have moved on (abandoned, released, etc.)
            # before the timer fired; bail out quietly if so.
            if self._active_incident != incident_id or self.app.call_scripts is None:
                return
            # Caller's reply always lands in the transcript so the
            # operator can hear it, regardless of autofill mode.
            incident = self.app.incidents.get(incident_id)
            incident.transcript.append(
                TranscriptEntry(speaker="caller", text=reply)
            )
            autofill_on = True
            if self.app.ui_settings is not None:
                autofill_on = self.app.ui_settings.call_autofill(default=True)
            if autofill_on:
                try:
                    # Caller line is already in the transcript so we
                    # commit via the no-transcript path to avoid a
                    # duplicate line.
                    self._commit_without_transcript_echo(
                        incident_id, call, step, reply, value
                    )
                except Exception as err:
                    _log.warning("call_script_commit_failed", error=str(err))
                self._refresh_from_incident()
                return
            # Manual mode: surface the capture row prefilled empty
            # (the operator must choose). "Autofill" copies in the
            # scenario's resolved value.
            self._pending_capture = (step, reply, value)
            self._capture_edit.clear()
            self._capture_edit.setFocus()
            self._capture_row.setVisible(True)
            # Script card stays pinned on the current step until the
            # operator records the answer.
            self._script_prompt.setText(
                f"“{step.prompt}”  — awaiting record"
            )
            self._refresh_from_incident_transcript_only()
            self._capture_record_btn.setEnabled(True)
            self._capture_autofill_btn.setEnabled(True)

        QTimer.singleShot(delay_ms, _land)

    def _commit_without_transcript_echo(
        self,
        incident_id: str,
        call: Any,
        step: Any,
        reply: str,
        value: Any,
    ) -> None:
        """Mark a step complete reusing the caller line already landed.

        The window owns the delayed caller-reply append so it can show
        the typing indicator; the runner's :meth:`commit` would add a
        second caller line. This helper writes gathered info, mirrors
        patient fields, and fires the event, without touching the
        transcript.
        """
        runner = self.app.call_scripts
        if runner is None:
            return
        asked = runner._asked.setdefault(incident_id, set())
        if step.step_id in asked:
            return
        asked.add(step.step_id)
        runner._order.setdefault(incident_id, []).append(step.step_id)
        incident = self.app.incidents.get(incident_id)
        incident.gathered_info[step.info_key] = (
            "unknown" if value is None else value
        )
        runner._mirror_patient(incident, step, value)
        from ..core.events import TOPIC_CALL_ANSWERED, CallAnswered

        self.app.event_bus.publish(
            TOPIC_CALL_ANSWERED,
            CallAnswered(
                incident_id=incident_id,
                question_id=step.step_id,
                answer_text=reply,
                info_added={step.info_key: incident.gathered_info[step.info_key]},
            ),
        )

    def _on_capture_record(self) -> None:
        if self._pending_capture is None or self._active_incident is None:
            return
        step, reply, _value = self._pending_capture
        text = self._capture_edit.text().strip()
        if not text:
            # Empty record means "unknown"; still commit so the script
            # progresses and the audit trail is honest.
            text = "unknown"
        self._finalise_capture(step, reply, text)

    def _on_capture_autofill(self) -> None:
        if self._pending_capture is None or self._active_incident is None:
            return
        step, reply, value = self._pending_capture
        self._finalise_capture(step, reply, value)

    def _finalise_capture(self, step: Any, reply: str, value: Any) -> None:
        if self._active_incident is None:
            return
        try:
            call = self.app.calls.get_call(
                self.app.incidents.get(self._active_incident).call_id or ""
            )
        except Exception:
            return
        try:
            self._commit_without_transcript_echo(
                self._active_incident, call, step, reply, value
            )
        except Exception as err:
            _log.warning("call_script_capture_commit_failed", error=str(err))
        self._pending_capture = None
        self._capture_edit.clear()
        self._capture_row.setVisible(False)
        self._refresh_from_incident()

    def _tick_typing(self) -> None:
        self._typing_dots = (self._typing_dots + 1) % 4
        self._typing_label.setText(
            "Caller responding" + ("." * (self._typing_dots + 1))
        )

    def _on_skip_script(self) -> None:
        if (
            self._active_incident is None
            or self.app.call_scripts is None
            or self.app.calls is None
            or self.app.incidents is None
        ):
            return
        try:
            call = self.app.calls.get_call(
                self.app.incidents.get(self._active_incident).call_id or ""
            )
        except Exception:
            return
        step = self.app.call_scripts.next_step(self._active_incident, call)
        if step is None or step.required:
            return
        try:
            self.app.call_scripts.skip(self._active_incident, call, step)
        except Exception as err:
            _log.warning("call_script_skip_failed", error=str(err))
            return
        self._refresh_from_incident()

    def _on_rewind_script(self) -> None:
        if (
            self._active_incident is None
            or self.app.call_scripts is None
            or self.app.calls is None
            or self.app.incidents is None
        ):
            return
        try:
            call = self.app.calls.get_call(
                self.app.incidents.get(self._active_incident).call_id or ""
            )
        except Exception:
            return
        try:
            self.app.call_scripts.rewind_last(self._active_incident, call)
        except Exception as err:
            _log.warning("call_script_rewind_failed", error=str(err))
            return
        self._refresh_from_incident()

    def _refresh_from_incident_transcript_only(self) -> None:
        """Repaint just the transcript + info so the delayed reply
        state (prompt landed, caller "responding") renders without
        advancing the script card or progress bar prematurely.
        """
        if self._active_incident is None or self.app.incidents is None:
            return
        try:
            incident = self.app.incidents.get(self._active_incident)
        except Exception:
            return
        self._transcript.clear()
        for entry in incident.transcript:
            tag = {
                "call_taker": "You",
                "caller": "Caller",
                "system": "System",
            }.get(entry.speaker, entry.speaker)
            self._transcript.appendPlainText(f"[{tag}] {entry.text}")
        self._refresh_info(incident.gathered_info)

    def _refresh_info(self, info: dict[str, Any] | None) -> None:
        self._info_table.setRowCount(0)
        if not info:
            self._info_empty.setVisible(True)
            self._info_empty.setText("No information yet — ask a question.")
            return
        self._info_empty.setVisible(False)
        for key, value in info.items():
            row = self._info_table.rowCount()
            self._info_table.insertRow(row)
            key_item = QTableWidgetItem(key.replace("_", " "))
            key_item.setForeground(QBrush(QColor(theme.TEXT_SUBTLE)))
            self._info_table.setItem(row, 0, key_item)
            val_text = str(value)
            val_item = QTableWidgetItem(val_text)
            lowered = val_text.lower()
            if lowered in {"true", "yes"}:
                val_item.setForeground(QBrush(QColor(theme.STATUS_WARN)))
            elif lowered in {"false", "no"}:
                val_item.setForeground(QBrush(QColor(theme.STATUS_OK)))
            else:
                val_item.setForeground(QBrush(QColor(theme.TEXT_PRIMARY)))
            self._info_table.setItem(row, 1, val_item)

    def _refresh_buttons(self) -> None:
        active = self._active_incident is not None
        self._classify_btn.setEnabled(active)
        self._abandon_btn.setEnabled(active)
        self._dispatch_now_btn.setEnabled(active)

    def _clear_questions(self) -> None:
        while self._question_lay.count() > 1:
            item = self._question_lay.takeAt(0)
            if item is None:
                continue
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _add_question(self, question: Any) -> None:
        group = QGroupBox(question.prompt)
        glay = QVBoxLayout(group)
        glay.setSpacing(3)
        for idx, answer in enumerate(question.answers):
            btn = QPushButton(answer.text)
            btn.clicked.connect(
                lambda _checked, qid=question.question_id, i=idx: self._submit(qid, i)
            )
            glay.addWidget(btn)
        self._question_lay.insertWidget(self._question_lay.count() - 1, group)

    def _submit(self, question_id: str, answer_index: int) -> None:
        if self._active_incident is None or self.app.calls is None:
            return
        self.app.calls.submit_answer(self._active_incident, question_id, answer_index)
        # _on_call_answered will refresh via the event bus.


def _behaviour_colour(behaviour: CallerBehaviour) -> str:
    return {
        CallerBehaviour.CALM: theme.STATUS_OK,
        CallerBehaviour.PANICKED: theme.STATUS_SCENE,
        CallerBehaviour.CONFUSED: theme.STATUS_WARN,
        CallerBehaviour.INTOXICATED: theme.STATUS_WARN,
        CallerBehaviour.AGGRESSIVE: theme.STATUS_SCENE,
        CallerBehaviour.NON_NATIVE_SPEAKER: theme.STATUS_MUTED,
    }.get(behaviour, theme.TEXT_PRIMARY)


def _mono() -> QFont:
    f = QFont("SF Mono")
    f.setStyleHint(QFont.StyleHint.Monospace)
    return f


class _Chip(QFrame):
    """Compact coloured pill — priority / service / behaviour marker."""

    def __init__(self, text: str) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 2, 8, 2)
        lay.setSpacing(0)
        self._label = QLabel(text)
        f = QFont()
        f.setPointSize(9)
        f.setWeight(QFont.Weight.Bold)
        self._label.setFont(f)
        lay.addWidget(self._label)
        self.setStyleSheet(
            f"background-color: {theme.BG_PANEL};"
            f" color: {theme.TEXT_PRIMARY}; border-radius: 9px;"
        )

    def set(self, text: str, *, bg: str, fg: str) -> None:
        self._label.setText(text.upper())
        self._label.setStyleSheet(f"color: {fg};")
        self.setStyleSheet(
            f"background-color: {bg}; border-radius: 9px;"
        )
        self.setVisible(bool(text))
