"""Phase 18 — MissionQueueWindow smoke test."""

from __future__ import annotations

import pytest

try:
    from PyQt6.QtWidgets import QApplication
except ModuleNotFoundError:  # pragma: no cover
    pytest.skip("PyQt6 unavailable", allow_module_level=True)

from bluewtach_999.app.application import Application
from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import Priority, Service
from bluewtach_999.core.models import LatLon
from bluewtach_999.modules.incidents.service import IncidentService


@pytest.fixture
def qt_app() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_mission_queue_counter_tracks_incidents(qt_app: QApplication) -> None:
    from bluewtach_999.ui.mission_queue import MissionQueueWindow

    bus = EventBus()
    config = ConfigManager()
    incidents = IncidentService(event_bus=bus)
    app = Application(event_bus=bus, config=config)
    app.incidents = incidents

    win = MissionQueueWindow(app=app)
    qt_app.processEvents()
    assert win._counter.text() == "0 open"

    incidents.create(
        Service.POLICE,
        LatLon(lat=53.96, lon=-1.08),
        "chase test",
        priority=Priority.P2,
    )
    qt_app.processEvents()
    assert "1 open" in win._counter.text()
