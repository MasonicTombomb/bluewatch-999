"""Phase 17 polish — CallWindow pending-call banner + auto-adopt.

Covers:

- generator-spawned calls (TOPIC_CALL_STARTED fired with no active)
  are adopted into the CallWindow's active seat automatically;
- further calls while busy are queued and surfaced on the Accept
  banner;
- the "Take next call" footer button no longer crashes when idle —
  previously it called start_call_at() with a missing argument.
"""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    from PyQt6.QtWidgets import QApplication
except ModuleNotFoundError:  # pragma: no cover
    pytest.skip("PyQt6 unavailable", allow_module_level=True)

from bluewtach_999.app.application import Application
from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.models import LatLon
from bluewtach_999.modules.calls.service import CallService
from bluewtach_999.modules.incidents.service import IncidentService


@pytest.fixture
def qt_app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _stack() -> Application:
    bus = EventBus()
    config = ConfigManager(
        roots=[Path(__file__).resolve().parents[1] / "data"]
    )
    app = Application(event_bus=bus, config=config)
    app.incidents = IncidentService(event_bus=bus)
    app.calls = CallService(
        event_bus=bus,
        config=config,
        incidents=app.incidents,
    )
    app.calls.load_catalogue()
    return app


def test_generator_call_auto_adopts_when_idle(qt_app: QApplication) -> None:
    from bluewtach_999.ui.call_window import CallWindow

    app = _stack()
    win = CallWindow(app=app)
    qt_app.processEvents()
    assert win._active_incident is None

    # Fire a call the way the mission generator does — straight through
    # CallService.start_call — and let Qt deliver the subscriber.
    incident = app.calls.start_call(
        "amb_chest_pain", LatLon(lat=53.96, lon=-1.08)
    )
    qt_app.processEvents()
    assert win._active_incident == incident.incident_id
    assert win._banner.isVisible() is False


def test_second_call_queues_onto_banner(qt_app: QApplication) -> None:
    from bluewtach_999.ui.call_window import CallWindow

    app = _stack()
    win = CallWindow(app=app)
    first = app.calls.start_call(
        "amb_chest_pain", LatLon(lat=53.96, lon=-1.08)
    )
    qt_app.processEvents()
    assert win._active_incident == first.incident_id

    second = app.calls.start_call(
        "pol_pub_fight", LatLon(lat=53.96, lon=-1.08)
    )
    qt_app.processEvents()
    # Still on the first call; the second is queued.
    assert win._active_incident == first.incident_id
    assert win._pending == [second.incident_id]
    assert win._banner.isVisible() is True


def test_take_next_call_when_pending_adopts_without_crash(
    qt_app: QApplication,
) -> None:
    from bluewtach_999.ui.call_window import CallWindow

    app = _stack()
    win = CallWindow(app=app)
    inc = app.calls.start_call(
        "amb_chest_pain", LatLon(lat=53.96, lon=-1.08)
    )
    qt_app.processEvents()
    assert win._active_incident == inc.incident_id

    # Manually clear so the pending path is exercised when the operator
    # clicks "Accept call" on the banner with a queued generator call
    # waiting.
    win._active_incident = None
    win._pending.append(inc.incident_id)
    win._accept_pending()
    qt_app.processEvents()
    assert win._active_incident == inc.incident_id


def test_active_call_renders_header_chips_and_progress(
    qt_app: QApplication,
) -> None:
    """Phase 17 polish — chips, progress bar, info table populate
    when a call is active."""
    from bluewtach_999.ui.call_window import CallWindow

    app = _stack()
    win = CallWindow(app=app)
    inc = app.calls.start_call(
        "amb_chest_pain", LatLon(lat=53.96, lon=-1.08)
    )
    qt_app.processEvents()
    assert win._active_incident == inc.incident_id

    assert win._priority_chip.isVisible() is True
    assert win._service_chip.isVisible() is True
    assert win._behaviour_chip.isVisible() is True
    assert win._opening_line.isVisible() is True
    assert win._progress.maximum() >= 1
    # Table starts empty until first answer; the empty hint shows.
    assert win._info_table.rowCount() == 0
    assert win._info_empty.isVisible() is True

    # Answer one question and verify the gathered-info table grows
    # and the progress bar advances.
    questions = app.calls.available_questions(inc.incident_id)
    assert questions
    app.calls.submit_answer(inc.incident_id, questions[0].question_id, 0)
    qt_app.processEvents()
    assert win._info_table.rowCount() >= 1
    assert win._info_empty.isVisible() is False
    assert win._progress.value() >= 1


def test_capture_row_flow_commits_typed_value(
    qt_app: QApplication,
) -> None:
    """With auto-fill OFF, the operator types the value into the
    capture row and hits Record. The runner commits the typed
    string, not the scenario's resolved value."""
    from bluewtach_999.ui.call_window import CallWindow

    app = _stack()
    # Need the ui_settings + call_scripts to make this path exercise.
    from bluewtach_999.app.ui_settings import UiSettings
    from bluewtach_999.modules.calls.script_runner import CallScriptRunner

    app.ui_settings = UiSettings(namespace="pytest-capture-flow")
    app.ui_settings.clear()
    app.ui_settings.set_call_autofill(False)
    app.call_scripts = CallScriptRunner(
        config=app.config,
        event_bus=app.event_bus,
        incidents=app.incidents,
    )
    app.call_scripts.load_catalogue()

    win = CallWindow(app=app)
    inc = app.calls.start_call(
        "amb_chest_pain", LatLon(lat=53.96, lon=-1.08)
    )
    qt_app.processEvents()
    assert win._active_incident == inc.incident_id

    # Fake the "reply landed" step without the Qt timer — call the
    # window's manual-mode landing path directly.
    call = app.calls.get_call(inc.call_id or "")
    step = app.call_scripts.next_step(inc.incident_id, call)
    assert step is not None
    reply, value = app.call_scripts.prepare(inc.incident_id, call, step)
    win._pending_capture = (step, reply, value)
    win._capture_row.setVisible(True)
    win._capture_edit.setText("ambulance please")
    win._on_capture_record()
    qt_app.processEvents()

    refreshed = app.incidents.get(inc.incident_id)
    # Operator-typed value lands, not the autofill one.
    assert refreshed.gathered_info[step.info_key] == "ambulance please"
    # Row hides after commit.
    assert win._capture_row.isVisible() is False
    app.ui_settings.clear()


def test_capture_row_autofill_button_uses_scenario_value(
    qt_app: QApplication,
) -> None:
    """The Autofill button inside the capture row commits with the
    scenario's resolved value, giving the operator a quick-accept
    even with auto-fill disabled globally."""
    from bluewtach_999.ui.call_window import CallWindow

    app = _stack()
    from bluewtach_999.app.ui_settings import UiSettings
    from bluewtach_999.modules.calls.script_runner import CallScriptRunner

    app.ui_settings = UiSettings(namespace="pytest-capture-autofill")
    app.ui_settings.clear()
    app.ui_settings.set_call_autofill(False)
    app.call_scripts = CallScriptRunner(
        config=app.config,
        event_bus=app.event_bus,
        incidents=app.incidents,
    )
    app.call_scripts.load_catalogue()

    win = CallWindow(app=app)
    inc = app.calls.start_call(
        "amb_chest_pain", LatLon(lat=53.96, lon=-1.08)
    )
    qt_app.processEvents()
    # Jump straight to the address step (second) by asking the first.
    call = app.calls.get_call(inc.call_id or "")
    steps = (app.call_scripts.script_for(call.service) or None)
    assert steps is not None
    address_step = next(s for s in steps.steps if s.resolver == "address")
    reply, value = app.call_scripts.prepare(
        inc.incident_id, call, address_step
    )
    win._pending_capture = (address_step, reply, value)
    win._capture_row.setVisible(True)
    win._on_capture_autofill()
    qt_app.processEvents()

    refreshed = app.incidents.get(inc.incident_id)
    assert refreshed.gathered_info[address_step.info_key] == value
    assert "Bootham" in str(refreshed.gathered_info[address_step.info_key])
    app.ui_settings.clear()


def test_take_next_call_button_does_not_crash_when_idle(
    qt_app: QApplication,
) -> None:
    """Regression: `_on_new_call_from_menu` used to call
    `start_call_at(location)` with a missing positional, crashing the
    window as soon as the operator clicked the button on an empty
    seat. The handler now routes through the picker.
    """
    from bluewtach_999.ui.call_window import CallWindow

    app = _stack()
    win = CallWindow(app=app)
    # Idle, no pending, no gis → the method should short-circuit
    # (not raise).
    win._active_incident = None
    win._pending.clear()
    win._on_new_call_from_menu()
