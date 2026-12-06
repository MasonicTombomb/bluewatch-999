"""Primary control-room window: Dispatch Console.

Layout:

    ┌──────────────────────────────────────────────┐
    │   Bluewatch: 999 — Dispatch Console          │
    ├──────────────────────────────────────────────┤
    │  [ CLOCK ]  Open 3   Available 14  Mobile 2  │
    ├──────────────────────────────────────────────┤
    │  [  Dispatch nearest police / fire / amb  ]  │
    ├──────────────────────────────────────────────┤
    │                                              │
    │          Incident queue (live table)         │
    │                                              │
    └──────────────────────────────────────────────┘

Menu "Windows" raises/hides the sibling top-level windows (GIS map,
Resources, Operational log).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QColor, QPalette
from PyQt6.QtWidgets import (
    QDockWidget,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QStatusBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application
from ..app.controller import Controller
from ..app.logging_manager import get_logger
from ..core.enums import Service, UnitStatus
from ..core.events import (
    TOPIC_CALL_COMPLETED,
    TOPIC_CALL_STARTED,
    TOPIC_INCIDENT_CREATED,
    TOPIC_INCIDENT_UPDATED,
    TOPIC_UNIT_STATUS_CHANGED,
)
from ..core.models import LatLon
from . import theme
from .attendance_panel import AttendancePanel
from .incident_queue import IncidentQueue
from .suggestion_panel import SuggestionPanel
from .window_manager import WindowManager

_log = get_logger(__name__)


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


def _b64(data: bytes) -> str:
    import base64

    return base64.b64encode(data).decode("ascii")


def _from_b64(s: str) -> bytes:
    import base64

    return base64.b64decode(s.encode("ascii"))


class DispatchConsole(QMainWindow):
    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self.controller = Controller(app=app)
        self.windows = WindowManager(app=app)
        self._staged_click: LatLon | None = None

        self.setWindowTitle("Bluewatch: 999 — Dispatch Console")
        self.resize(1080, 760)

        # Build sibling windows up-front so they can subscribe to the event
        # bus before any dispatch or call fires.
        map_win = self.windows.ensure_map()
        map_win.bridge.featureClicked.connect(self._on_map_click)
        self.windows.ensure_resources()
        self.windows.ensure_log()
        self.windows.ensure_call()

        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._build_header(root)
        self._build_toolbar(root)
        self.queue = IncidentQueue(app=app)
        self.queue.incidentActivated.connect(self._on_incident_activated)
        self.queue.itemSelectionChanged.connect(self._on_queue_selection)
        root.addWidget(self.queue, 1)

        self.setCentralWidget(central)

        self.suggestions = SuggestionPanel(app=app)
        dock = QDockWidget("Suggested dispatch", self)
        dock.setObjectName("SuggestedDispatchDock")
        dock.setWidget(self.suggestions)
        dock.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea
            | Qt.DockWidgetArea.RightDockWidgetArea
        )
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self._suggestion_dock = dock

        self.attendance = AttendancePanel(app=app)
        att_dock = QDockWidget("Attendance / PDA", self)
        att_dock.setObjectName("AttendancePDADock")
        att_dock.setWidget(self.attendance)
        att_dock.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea
            | Qt.DockWidgetArea.RightDockWidgetArea
        )
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, att_dock)
        self._attendance_dock = att_dock

        self._build_menu()

        status = QStatusBar()
        status.showMessage(
            "Click the GIS map to stage a location, then press Dispatch. "
            "Toggle any window from the Windows menu."
        )
        self._status_services = QLabel("")
        self._status_services.setStyleSheet(
            f"color: {theme.TEXT_SUBTLE}; padding-right: 10px;"
        )
        status.addPermanentWidget(self._status_services)
        self.setStatusBar(status)

        # Clock.
        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._refresh_clock)
        self._clock_timer.start(1000)
        self._refresh_clock()

        # KPI event subscriptions (delivered on the Qt thread).
        bus = app.event_bus
        bus.subscribe(TOPIC_UNIT_STATUS_CHANGED, self._refresh_kpis_evt, deliver=_qt_deliver)
        bus.subscribe(TOPIC_INCIDENT_CREATED, self._refresh_kpis_evt, deliver=_qt_deliver)
        bus.subscribe(TOPIC_INCIDENT_UPDATED, self._refresh_kpis_evt, deliver=_qt_deliver)
        bus.subscribe(TOPIC_CALL_STARTED, self._refresh_kpis_evt, deliver=_qt_deliver)
        bus.subscribe(TOPIC_CALL_COMPLETED, self._refresh_kpis_evt, deliver=_qt_deliver)
        self._refresh_kpis()

        # Open the full control room up-front.
        self.windows.show_all()

        # Phase 10: restore persisted layout + theme hooks.
        self.setObjectName("DispatchConsole")
        self.setAccessibleName("Bluewatch Dispatch Console")
        self._restore_layout()
        if app.theme_manager is not None:
            app.theme_manager.apply()

        # Phase 12 UI pass: auto-open pre-alert dialogs as drafts land.
        from .pre_alert_dialog import PreAlertAutoOpener

        self._pre_alert_opener = PreAlertAutoOpener(app, parent=self)

        # Phase 17 polish: non-blocking toast overlay for P1 incidents
        # and major-incident escalations.
        from .toast_overlay import ToastOverlay

        self._toasts = ToastOverlay(self, app)

        # Auto-start the sim at 4× so dispatch feedback is visible.
        if app.simulation is not None:
            app.simulation.set_speed("4x")
            app.simulation.start()

        # Phase 17 polish: pop the welcome dashboard once at startup.
        # Dispatchers can dismiss with Esc / Enter, or reopen it from
        # the Windows menu.
        welcome = self.windows.ensure_welcome()
        welcome.show()
        welcome.raise_()

        _log.info("dispatch_console_ready")

    # ------------------------------------------------------------------
    # Header: clock + KPIs
    # ------------------------------------------------------------------

    def _build_header(self, root: QVBoxLayout) -> None:
        bar = QFrame()
        bar.setAutoFillBackground(True)
        pal = bar.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(theme.BG_PANEL))
        bar.setPalette(pal)

        lay = QHBoxLayout(bar)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(28)

        self._clock = QLabel()
        self._clock.setProperty("role", "clock")
        lay.addWidget(self._clock)

        self._kpi_calls = _Kpi("Active calls")
        self._kpi_open = _Kpi("Open incidents")
        self._kpi_available = _Kpi("Available")
        self._kpi_mobile = _Kpi("Mobile")
        self._kpi_scene = _Kpi("On scene")
        for k in (
            self._kpi_calls,
            self._kpi_open,
            self._kpi_available,
            self._kpi_mobile,
            self._kpi_scene,
        ):
            lay.addWidget(k)
        lay.addStretch(1)

        self._shift = QLabel()
        self._shift.setProperty("role", "section-header")
        lay.addWidget(self._shift, 0, Qt.AlignmentFlag.AlignRight)

        root.addWidget(bar)

    def _refresh_clock(self) -> None:
        now = datetime.now()
        self._clock.setText(now.strftime("%H:%M:%S"))
        self._shift.setText(now.strftime("%a %d %b %Y · DAY SHIFT"))

    def _refresh_kpis_evt(self, _payload: Any) -> None:
        self._refresh_kpis()

    def _refresh_kpis(self) -> None:
        units = self.app.units.all() if self.app.units else []
        incidents = self.app.incidents.all() if self.app.incidents else []
        open_count = sum(
            1 for i in incidents if i.status.value not in {"closed", "stand_down"}
        )
        # Active call = an open incident still tied to a call_id and not yet
        # resourced on scene.
        active_calls = sum(
            1 for i in incidents if i.call_id and i.status.value == "open"
        )
        available = sum(1 for u in units if u.status == UnitStatus.AVAILABLE)
        mobile = sum(1 for u in units if u.status in {UnitStatus.MOBILISING, UnitStatus.EN_ROUTE})
        scene = sum(1 for u in units if u.status == UnitStatus.ON_SCENE)
        self._kpi_calls.set_value(active_calls)
        self._kpi_open.set_value(open_count)
        self._kpi_available.set_value(available)
        self._kpi_mobile.set_value(mobile)
        self._kpi_scene.set_value(scene)
        self._refresh_service_bar(units)

    def _refresh_service_bar(self, units: list[Any]) -> None:
        if not hasattr(self, "_status_services"):
            return
        by_svc: dict[Any, tuple[int, int]] = {}
        for u in units:
            avail, total = by_svc.get(u.service, (0, 0))
            if u.status == UnitStatus.AVAILABLE:
                avail += 1
            total += 1
            by_svc[u.service] = (avail, total)
        parts: list[str] = []
        for svc in (Service.POLICE, Service.FIRE_RESCUE, Service.AMBULANCE):
            avail, total = by_svc.get(svc, (0, 0))
            if total == 0:
                continue
            label = svc.value.upper().replace("_", "/")
            colour = theme.service_colour(svc)
            tag = (
                "WARN"
                if total and avail == 0
                else ("LOW" if avail / max(total, 1) < 0.25 else "")
            )
            tag_html = (
                f" <span style='color:{theme.STATUS_WARN};'>·{tag}</span>"
                if tag
                else ""
            )
            parts.append(
                f"<span style='color:{colour};'>{label}</span> "
                f"<span style='color:{theme.TEXT_PRIMARY};'>"
                f"{avail}/{total}</span>{tag_html}"
            )
        self._status_services.setText("  ·  ".join(parts))
        self._status_services.setTextFormat(Qt.TextFormat.RichText)

    # ------------------------------------------------------------------
    # Toolbar
    # ------------------------------------------------------------------

    def _build_toolbar(self, root: QVBoxLayout) -> None:
        tb = QToolBar("Dispatch", self)
        tb.setMovable(False)

        call_action = QAction("Take next call", self)
        call_action.setShortcut("Ctrl+N")
        call_action.triggered.connect(self._take_next_call)
        tb.addAction(call_action)
        tb.addSeparator()

        for service, label in (
            (Service.POLICE, "Dispatch nearest POLICE"),
            (Service.FIRE_RESCUE, "Dispatch nearest FIRE/RESCUE"),
            (Service.AMBULANCE, "Dispatch nearest AMBULANCE"),
        ):
            action = QAction(label, self)
            action.triggered.connect(lambda _checked, s=service: self._dispatch(s))
            tb.addAction(action)
            btn = tb.widgetForAction(action)
            if btn is not None:
                btn.setStyleSheet(
                    f"QToolButton {{ color: {theme.service_colour(service)}; }}"
                )
        tb.addSeparator()
        self._staging_label = QAction(
            "Click the GIS map to stage an incident location.", self
        )
        self._staging_label.setDisabled(True)
        tb.addAction(self._staging_label)
        self.addToolBar(tb)
        _ = root  # layout owns the toolbar via addToolBar

    # ------------------------------------------------------------------
    # Menu
    # ------------------------------------------------------------------

    def _build_menu(self) -> None:
        bar = self.menuBar()

        file_menu = bar.addMenu("&File")

        record_action = QAction("Start replay &recording…", self)
        record_action.triggered.connect(self._start_recording)
        file_menu.addAction(record_action)
        stop_record_action = QAction("Stop replay recording", self)
        stop_record_action.triggered.connect(self._stop_recording)
        file_menu.addAction(stop_record_action)
        open_replay_action = QAction("&Open replay…", self)
        open_replay_action.triggered.connect(self._open_replay)
        file_menu.addAction(open_replay_action)
        file_menu.addSeparator()

        quit_action = QAction("&Quit", self)
        quit_action.setShortcut("Ctrl+Q")
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        win_menu = bar.addMenu("&Windows")

        map_action = QAction("&GIS Map", self)
        map_action.setShortcut("Ctrl+1")
        map_action.triggered.connect(lambda: self.windows.toggle(self.windows.ensure_map()))
        win_menu.addAction(map_action)

        res_action = QAction("&Resources", self)
        res_action.setShortcut("Ctrl+2")
        res_action.triggered.connect(lambda: self.windows.toggle(self.windows.ensure_resources()))
        win_menu.addAction(res_action)

        log_action = QAction("Operational &Log", self)
        log_action.setShortcut("Ctrl+3")
        log_action.triggered.connect(lambda: self.windows.toggle(self.windows.ensure_log()))
        win_menu.addAction(log_action)

        call_window_action = QAction("&Call handling", self)
        call_window_action.setShortcut("Ctrl+4")
        call_window_action.triggered.connect(
            lambda: self.windows.toggle(self.windows.ensure_call())
        )
        win_menu.addAction(call_window_action)

        sugg_action = QAction("&Suggested dispatch", self)
        sugg_action.setShortcut("Ctrl+5")
        sugg_action.triggered.connect(self._toggle_suggestions)
        win_menu.addAction(sugg_action)

        pers_action = QAction("&Personnel roster", self)
        pers_action.setShortcut("Ctrl+6")
        pers_action.triggered.connect(self._toggle_personnel)
        win_menu.addAction(pers_action)

        radio_action = QAction("Rad&io", self)
        radio_action.setShortcut("Ctrl+7")
        radio_action.triggered.connect(self._toggle_radio)
        win_menu.addAction(radio_action)

        hospitals_action = QAction("&Hospitals", self)
        hospitals_action.setShortcut("Ctrl+8")
        hospitals_action.triggered.connect(
            lambda: self.windows.toggle(self.windows.ensure_hospitals())
        )
        win_menu.addAction(hospitals_action)

        custody_action = QAction("&Custody", self)
        custody_action.setShortcut("Ctrl+9")
        custody_action.triggered.connect(
            lambda: self.windows.toggle(self.windows.ensure_custody())
        )
        win_menu.addAction(custody_action)

        queue_action = QAction("&Mission queue", self)
        queue_action.setShortcut("Ctrl+M")
        queue_action.triggered.connect(
            lambda: self.windows.toggle(self.windows.ensure_mission_queue())
        )
        win_menu.addAction(queue_action)

        pool_action = QAction("&Vehicle pool", self)
        pool_action.setShortcut("Ctrl+P")
        pool_action.triggered.connect(
            lambda: self.windows.toggle(self.windows.ensure_vehicle_pool())
        )
        win_menu.addAction(pool_action)

        win_menu.addSeparator()
        welcome_action = QAction("&Welcome dashboard", self)
        welcome_action.triggered.connect(
            lambda: self.windows.toggle(self.windows.ensure_welcome())
        )
        win_menu.addAction(welcome_action)

        sim_menu = bar.addMenu("&Simulation")
        pause_action = QAction("&Pause / Resume", self)
        pause_action.setShortcut("Space")
        pause_action.triggered.connect(self._toggle_pause)
        sim_menu.addAction(pause_action)
        for label, speed, shortcut in [
            ("Pause", "paused", "1"),
            ("1×", "1x", "2"),
            ("2×", "2x", "3"),
            ("4×", "4x", "4"),
            ("8×", "8x", "5"),
        ]:
            a = QAction(label, self)
            a.setShortcut(shortcut)
            a.triggered.connect(lambda _checked, s=speed: self._set_sim_speed(s))
            sim_menu.addAction(a)
        sim_menu.addSeparator()
        step_action = QAction("Step one tick", self)
        step_action.setShortcut(".")
        step_action.triggered.connect(self._step_once)
        sim_menu.addAction(step_action)
        diag_action = QAction("&Diagnostics…", self)
        diag_action.setShortcut("Ctrl+Shift+D")
        diag_action.triggered.connect(self._open_diagnostics)
        sim_menu.addAction(diag_action)

        sim_menu.addSeparator()
        self._mission_gen_action = QAction("Mission &generator", self)
        self._mission_gen_action.setCheckable(True)
        if self.app.mission_generator is not None:
            self._mission_gen_action.setChecked(self.app.mission_generator.enabled)
        self._mission_gen_action.toggled.connect(self._toggle_mission_generator)
        sim_menu.addAction(self._mission_gen_action)

        # View menu — Phase 10 polish.
        view_menu = bar.addMenu("&View")

        theme_menu = view_menu.addMenu("&Theme")
        if self.app.theme_manager is not None:
            from .theme import available_themes

            for t in available_themes(self.app.config):
                action = QAction(t.display_name, self)
                action.triggered.connect(
                    lambda _c, tid=t.theme_id: self._apply_theme(tid)
                )
                theme_menu.addAction(action)

        zoom_in = QAction("Zoom &In", self)
        zoom_in.setShortcut("Ctrl+=")
        zoom_in.triggered.connect(lambda: self._adjust_zoom(0.1))
        view_menu.addAction(zoom_in)
        zoom_out = QAction("Zoom &Out", self)
        zoom_out.setShortcut("Ctrl+-")
        zoom_out.triggered.connect(lambda: self._adjust_zoom(-0.1))
        view_menu.addAction(zoom_out)
        zoom_reset = QAction("&Reset Zoom", self)
        zoom_reset.setShortcut("Ctrl+0")
        zoom_reset.triggered.connect(lambda: self._set_zoom(1.0))
        view_menu.addAction(zoom_reset)

        view_menu.addSeparator()
        self._autofill_action = QAction("Auto-fill &call answers", self)
        self._autofill_action.setCheckable(True)
        if self.app.ui_settings is not None:
            self._autofill_action.setChecked(
                self.app.ui_settings.call_autofill(default=True)
            )
        else:
            self._autofill_action.setChecked(True)
        self._autofill_action.toggled.connect(self._set_call_autofill)
        self._autofill_action.setToolTip(
            "When ON, scripted questions auto-record the caller's "
            "answer from the scenario. When OFF, the operator types "
            "the value themselves (with an Autofill button available "
            "if they want it per-question)."
        )
        view_menu.addAction(self._autofill_action)

        # Workspace menu — save / restore named layouts.
        ws_menu = bar.addMenu("&Workspace")
        save_ws = QAction("&Save As…", self)
        save_ws.triggered.connect(self._save_workspace)
        ws_menu.addAction(save_ws)
        reset_ws = QAction("&Reset layout", self)
        reset_ws.triggered.connect(self._reset_layout)
        ws_menu.addAction(reset_ws)
        if self.app.ui_settings is not None:
            for name in self.app.ui_settings.list_workspaces():
                a = QAction(f"Apply: {name}", self)
                a.triggered.connect(
                    lambda _c, n=name: self._apply_workspace(n)
                )
                ws_menu.addAction(a)

    def _toggle_suggestions(self) -> None:
        self._suggestion_dock.setVisible(not self._suggestion_dock.isVisible())

    # ------------------------------------------------------------------
    # Phase 10: theme, zoom, layout persistence.
    # ------------------------------------------------------------------

    def _apply_theme(self, theme_id: str) -> None:
        if self.app.theme_manager is None:
            return
        self.app.theme_manager.set_theme(theme_id)
        if self.app.ui_settings is not None:
            self.app.ui_settings.set_theme(theme_id)

    def _adjust_zoom(self, delta: float) -> None:
        current = (
            self.app.theme_manager.zoom if self.app.theme_manager else 1.0
        )
        self._set_zoom(current + delta)

    def _set_zoom(self, factor: float) -> None:
        if self.app.theme_manager is None:
            return
        self.app.theme_manager.set_zoom(factor)
        if self.app.ui_settings is not None:
            self.app.ui_settings.set_zoom(self.app.theme_manager.zoom)

    def _set_call_autofill(self, enabled: bool) -> None:
        if self.app.ui_settings is None:
            return
        self.app.ui_settings.set_call_autofill(enabled)

    def _restore_layout(self) -> None:
        if self.app.ui_settings is None:
            return
        geom = self.app.ui_settings.load_geometry(self.objectName())
        if geom:
            self.restoreGeometry(geom)
        state = self.app.ui_settings.load_layout(self.objectName())
        if state:
            self.restoreState(state)

    def _persist_layout(self) -> None:
        if self.app.ui_settings is None:
            return
        self.app.ui_settings.save_geometry(
            self.objectName(), bytes(self.saveGeometry())
        )
        self.app.ui_settings.save_layout(
            self.objectName(), bytes(self.saveState())
        )

    def closeEvent(self, event: Any) -> None:
        self._persist_layout()
        if self.app.replay_recorder is not None:
            self.app.replay_recorder.stop()
        super().closeEvent(event)

    def _save_workspace(self) -> None:
        if self.app.ui_settings is None:
            return
        from PyQt6.QtWidgets import QInputDialog

        name, ok = QInputDialog.getText(self, "Save workspace", "Name:")
        if not ok or not name.strip():
            return
        payload = {
            "theme": self.app.theme_manager.active.theme_id
            if self.app.theme_manager
            else "dark",
            "zoom": self.app.theme_manager.zoom
            if self.app.theme_manager
            else 1.0,
            "geometry_b64": _b64(bytes(self.saveGeometry())),
            "layout_b64": _b64(bytes(self.saveState())),
        }
        self.app.ui_settings.save_workspace(name.strip(), payload)

    def _apply_workspace(self, name: str) -> None:
        if self.app.ui_settings is None:
            return
        payload = self.app.ui_settings.load_workspace(name)
        if payload is None:
            return
        if "theme" in payload:
            self._apply_theme(str(payload["theme"]))
        if "zoom" in payload:
            self._set_zoom(float(payload["zoom"]))
        if "geometry_b64" in payload:
            self.restoreGeometry(_from_b64(str(payload["geometry_b64"])))
        if "layout_b64" in payload:
            self.restoreState(_from_b64(str(payload["layout_b64"])))

    def _reset_layout(self) -> None:
        if self.app.ui_settings is not None:
            self.app.ui_settings.save_layout(self.objectName(), b"")
            self.app.ui_settings.save_geometry(self.objectName(), b"")
        self.resize(1080, 760)

    def _toggle_personnel(self) -> None:
        from .personnel_window import PersonnelWindow

        if getattr(self, "_personnel_window", None) is None:
            self._personnel_window = PersonnelWindow(self.app)
        if self._personnel_window.isVisible():
            self._personnel_window.hide()
        else:
            self._personnel_window.show()
            self._personnel_window.raise_()

    def _toggle_pause(self) -> None:
        if self.app.simulation is None:
            return
        self._prev_speed = getattr(self, "_prev_speed", "1x")
        if self.app.simulation.speed == "paused":
            self.app.simulation.set_speed(self._prev_speed)
        else:
            self._prev_speed = self.app.simulation.speed
            self.app.simulation.set_speed("paused")

    def _step_once(self) -> None:
        if self.app.simulation is None:
            return
        self.app.simulation.step_once()

    def _open_diagnostics(self) -> None:
        from .diagnostics_dialog import DiagnosticsDialog

        if getattr(self, "_diag_dialog", None) is None:
            self._diag_dialog = DiagnosticsDialog(self.app)
        self._diag_dialog.show()
        self._diag_dialog.raise_()

    def _toggle_mission_generator(self, checked: bool) -> None:
        if self.app.mission_generator is None:
            return
        self.app.mission_generator.set_enabled(checked)

    def _start_recording(self) -> None:
        from datetime import datetime
        from pathlib import Path

        from PyQt6.QtWidgets import QFileDialog, QMessageBox

        from ..modules.simulation.replay import ReplayRecorder

        default_dir = Path.home() / "bluewatch-replays"
        default_dir.mkdir(parents=True, exist_ok=True)
        default = default_dir / f"session-{datetime.now():%Y%m%d-%H%M%S}.jsonl"
        path, _ = QFileDialog.getSaveFileName(
            self, "Start replay recording", str(default), "Replay (*.jsonl)"
        )
        if not path:
            return
        if self.app.replay_recorder is not None:
            self.app.replay_recorder.stop()
        recorder = ReplayRecorder(
            event_bus=self.app.event_bus,
            path=Path(path),
            clock=self.app.simulation,
        )
        recorder.start()
        self.app.replay_recorder = recorder
        QMessageBox.information(self, "Recording", f"Recording to {path}")

    def _stop_recording(self) -> None:
        if self.app.replay_recorder is None:
            return
        self.app.replay_recorder.stop()
        self.app.replay_recorder = None

    def _open_replay(self) -> None:
        from pathlib import Path

        from PyQt6.QtWidgets import QFileDialog

        from .replay_viewer import ReplayViewer

        path, _ = QFileDialog.getOpenFileName(
            self, "Open replay", "", "Replay (*.jsonl)"
        )
        if not path:
            return
        self._replay_viewer = ReplayViewer(Path(path))
        self._replay_viewer.show()

    def _toggle_radio(self) -> None:
        from .radio_window import RadioWindow

        if getattr(self, "_radio_window", None) is None:
            self._radio_window = RadioWindow(self.app)
        if self._radio_window.isVisible():
            self._radio_window.hide()
        else:
            self._radio_window.show()
            self._radio_window.raise_()

    def _set_sim_speed(self, speed: str) -> None:
        if self.app.simulation is not None:
            self.app.simulation.set_speed(speed)

    # ------------------------------------------------------------------
    # Dispatch wiring
    # ------------------------------------------------------------------

    def _on_map_click(self, payload: str) -> None:
        point = self.controller.parse_map_click(payload)
        if point is None:
            return
        self._staged_click = point
        self._staging_label.setText(
            f"Staged: {point.lat:.5f}, {point.lon:.5f}  —  choose a service."
        )
        if self.windows.map is not None:
            self.windows.map.show_staged_pin(point.lat, point.lon)

    def _dispatch(self, service: Service) -> None:
        if self._staged_click is None:
            QMessageBox.information(
                self,
                "No location",
                "Click somewhere on the GIS map first to pick an incident location.",
            )
            return
        incident = self.controller.create_test_incident(self._staged_click, service)
        unit = self.controller.dispatch_nearest(incident, service=service)
        if unit is None:
            QMessageBox.warning(
                self,
                "No unit available",
                f"No {service.value} unit is currently free to respond.",
            )
            return
        self._staged_click = None
        if self.windows.map is not None:
            self.windows.map.clear_staged_pin()
        self._staging_label.setText(
            f"Dispatched {unit.unit_id} → {incident.incident_id}. "
            "Click the map to stage another."
        )

    def _on_incident_activated(self, incident_id: str) -> None:
        self.windows.open_incident_detail(incident_id)

    def _on_queue_selection(self) -> None:
        rows = self.queue.selectionModel().selectedRows()
        if not rows:
            self.suggestions.set_incident(None)
            self.attendance.set_incident(None)
            return
        id_item = self.queue.item(rows[0].row(), 0)
        if id_item is not None:
            self.suggestions.set_incident(id_item.text())
            self.attendance.set_incident(id_item.text())

    def _take_next_call(self) -> None:
        location = self.controller.random_incident_location()
        if location is None:
            QMessageBox.warning(
                self,
                "No region loaded",
                "The GIS region needs to be loaded before a call can be taken.",
            )
            return
        call_win = self.windows.ensure_call()
        call_win.show()
        call_win.raise_()
        call_win.activateWindow()
        started = call_win.pick_and_start_call_at(location)
        if started:
            # Pan the map to the generated location so the dispatcher can
            # see where the call lives before resourcing.
            if self.windows.map is not None:
                import json

                self.windows.map.bridge.viewRequested.emit(
                    json.dumps(
                        {
                            "latitude": location.lat,
                            "longitude": location.lon,
                            "zoom": 15,
                        }
                    )
                )
            self._staging_label.setText(
                f"Call opened at {location.lat:.5f}, {location.lon:.5f}. "
                "Answer questions, then Classify to release to dispatch."
            )


class _Kpi(QWidget):
    """Compact label + big-number stat tile for the header bar."""

    def __init__(self, label: str) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lab = QLabel(label.upper())
        lab.setProperty("role", "kpi-label")
        self._value = QLabel("0")
        self._value.setProperty("role", "kpi-value")
        lay.addWidget(lab)
        lay.addWidget(self._value)

    def set_value(self, value: int) -> None:
        self._value.setText(str(value))
