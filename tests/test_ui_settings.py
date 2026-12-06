"""Phase 10 UiSettings tests.

Exercise the QSettings wrapper on an in-memory namespace so real user
state never touches these runs.
"""

from __future__ import annotations

import pytest

from bluewtach_999.app.ui_settings import UiSettings


@pytest.fixture
def settings() -> UiSettings:
    s = UiSettings(namespace="pytest")
    s.clear()
    yield s
    s.clear()


def test_layout_round_trip(settings: UiSettings) -> None:
    payload = b"\x00\x01PYQT6_LAYOUT\x7f"
    settings.save_layout("MainWindow", payload)
    assert settings.load_layout("MainWindow") == payload
    assert settings.load_layout("other") is None


def test_call_autofill_round_trip(settings: UiSettings) -> None:
    # Default is on.
    assert settings.call_autofill() is True
    settings.set_call_autofill(False)
    assert settings.call_autofill() is False
    settings.set_call_autofill(True)
    assert settings.call_autofill() is True


def test_geometry_round_trip(settings: UiSettings) -> None:
    payload = b"geometry-bytes"
    settings.save_geometry("MainWindow", payload)
    assert settings.load_geometry("MainWindow") == payload


def test_theme_and_zoom_round_trip(settings: UiSettings) -> None:
    assert settings.theme() == "dark"
    settings.set_theme("high_contrast")
    assert settings.theme() == "high_contrast"
    assert settings.zoom() == 1.0
    settings.set_zoom(1.25)
    assert settings.zoom() == pytest.approx(1.25)


def test_open_windows_round_trip(settings: UiSettings) -> None:
    settings.save_open_windows(["map", "resources", "call"])
    assert settings.open_windows() == ["map", "resources", "call"]


def test_workspace_round_trip(settings: UiSettings) -> None:
    payload = {
        "theme": "light",
        "zoom": 1.1,
        "layout_b64": "AAA=",
    }
    settings.save_workspace("default", payload)
    assert settings.load_workspace("default") == payload
    names = settings.list_workspaces()
    assert "default" in names
    assert settings.delete_workspace("default") is True
    assert settings.load_workspace("default") is None


def test_corrupt_values_degrade_gracefully(settings: UiSettings) -> None:
    # Layout must come back None if the stored value isn't valid base64.
    settings._settings.setValue("layout/foo", "not-base64-!!")  # type: ignore[attr-defined]
    assert settings.load_layout("foo") is None
    # Zoom falls back to the default on a non-float value.
    settings._settings.setValue("view/zoom", "not-a-number")  # type: ignore[attr-defined]
    assert settings.zoom(default=1.5) == 1.5
