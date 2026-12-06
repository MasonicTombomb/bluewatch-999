"""Regression test for cross-thread UI delivery.

Reproduces the stuck-at-mobilising bug:

- Without ``qt_bus.install``, worker-thread callables delivered via
  ``qt_deliver`` fall back to a direct call (headless mode). Behaviour
  stays deterministic.
- With ``qt_bus.install`` + a running Qt event loop, emitting from a
  non-Qt worker thread must marshal onto the GUI thread.
"""

from __future__ import annotations

import threading
import time

import pytest

try:
    from PyQt6.QtWidgets import QApplication
except ModuleNotFoundError:  # pragma: no cover - PyQt6 is required
    pytest.skip("PyQt6 unavailable", allow_module_level=True)

from bluewtach_999.ui import qt_bus


@pytest.fixture
def qt_app() -> QApplication:
    instance = QApplication.instance() or QApplication([])
    yield instance
    # QApplication leaked between tests is fine; do not quit it.


def test_qt_deliver_falls_back_without_install() -> None:
    qt_bus._deliverer = None  # type: ignore[attr-defined]
    seen: list[int] = []
    qt_bus.qt_deliver(lambda: seen.append(1))
    assert seen == [1]


def test_qt_deliver_from_worker_thread_runs_on_main(qt_app: QApplication) -> None:
    qt_bus.install()
    main_thread = threading.current_thread()
    captured: list[threading.Thread] = []

    def record() -> None:
        captured.append(threading.current_thread())

    done = threading.Event()

    def worker() -> None:
        qt_bus.qt_deliver(record)
        done.set()

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    done.wait(timeout=1.0)
    deadline = time.monotonic() + 1.0
    while not captured and time.monotonic() < deadline:
        qt_app.processEvents()
        time.sleep(0.01)

    assert captured, "qt_deliver callable never arrived on the main thread"
    assert captured[0] is main_thread, (
        f"Expected delivery on main thread, got {captured[0]!r}"
    )
