"""Cross-thread delivery helper for Qt subscribers.

``QTimer.singleShot(0, fn)`` is not reliable when called from a worker
thread — ``QTimer`` runs on the thread that created it, so a timer
spawned on a non-Qt thread never fires. Our simulation clock runs on
``threading.Thread`` (not ``QThread``), so any ``unit.status_changed``
published from that thread is silently dropped by widgets that
subscribe with ``deliver=QTimer.singleShot(0, ...)``.

:class:`_MainThreadDeliverer` is a ``QObject`` constructed on the GUI
thread that forwards an arbitrary callable to the Qt event loop via
its own signal. Qt's auto-queued connection semantics handle the
cross-thread hop. The module-level :func:`qt_deliver` helper keeps the
pattern a drop-in replacement for the old thunk.
"""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QObject, pyqtSignal


class _MainThreadDeliverer(QObject):
    arrived = pyqtSignal(object)

    def __init__(self) -> None:
        super().__init__()
        self.arrived.connect(self._dispatch)

    @staticmethod
    def _dispatch(fn: Callable[[], None]) -> None:
        fn()


_deliverer: _MainThreadDeliverer | None = None


def install() -> _MainThreadDeliverer:
    """Install the main-thread deliverer. Must be called from the GUI thread."""
    global _deliverer
    if _deliverer is None:
        _deliverer = _MainThreadDeliverer()
    return _deliverer


def qt_deliver(fn: Callable[[], None]) -> None:
    """Deliver ``fn`` on the GUI thread.

    Safe to call from any thread. Falls back to a direct call when
    :func:`install` has not been invoked (typical in headless tests).
    """
    if _deliverer is None:
        fn()
        return
    _deliverer.arrived.emit(fn)
