"""Synchronous, thread-safe publish/subscribe event bus.

The event bus is the single cross-module communication channel. Services publish
named events (``vehicle.position``, ``incident.created``, ``unit.status_changed``…)
and any component can subscribe without coupling to the publisher.

Delivery is synchronous when the publisher runs on the subscriber's thread. For
cross-thread delivery (the simulation clock lives on a worker thread, the UI on
the Qt main thread), subscribers can supply a ``deliver`` callable that marshals
onto the right thread. The bus itself only guarantees that the subscriber list
is safe to mutate concurrently with ``publish``.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .logging_manager import get_logger

Handler = Callable[[Any], None]

_log = get_logger(__name__)


@dataclass(slots=True)
class _Subscription:
    handler: Handler
    deliver: Callable[[Callable[[], None]], None] | None = None


@dataclass
class EventBus:
    """Simple topic-based pub/sub.

    Topics are plain strings. Payloads are opaque: typed event dataclasses live
    in :mod:`bluewtach_999.core.events` and are passed through unchanged.
    """

    _subs: dict[str, list[_Subscription]] = field(default_factory=dict)
    _lock: threading.RLock = field(default_factory=threading.RLock)

    def subscribe(
        self,
        topic: str,
        handler: Handler,
        *,
        deliver: Callable[[Callable[[], None]], None] | None = None,
    ) -> Callable[[], None]:
        """Register ``handler`` for ``topic``. Returns an unsubscribe callable.

        ``deliver`` is an optional thunk runner used for cross-thread dispatch;
        for Qt widgets it is typically ``QMetaObject.invokeMethod`` wrapped in
        a closure, or ``QTimer.singleShot(0, ...)``.
        """
        sub = _Subscription(handler=handler, deliver=deliver)
        with self._lock:
            self._subs.setdefault(topic, []).append(sub)

        def _unsub() -> None:
            with self._lock:
                subs = self._subs.get(topic, [])
                if sub in subs:
                    subs.remove(sub)

        return _unsub

    def publish(self, topic: str, payload: Any = None) -> None:
        with self._lock:
            subs = list(self._subs.get(topic, ()))
        for sub in subs:
            try:
                if sub.deliver is None:
                    sub.handler(payload)
                else:
                    sub.deliver(_bind(sub.handler, payload))
            except Exception as err:
                # Never let one subscriber take out the fanout. Log and
                # keep delivering to the rest.
                _log.warning(
                    "event_bus_subscriber_raised",
                    topic=topic,
                    error=str(err),
                    handler=getattr(sub.handler, "__qualname__", repr(sub.handler)),
                )

    def clear(self) -> None:
        with self._lock:
            self._subs.clear()


def _bind(handler: Handler, payload: Any) -> Callable[[], None]:
    def _call() -> None:
        handler(payload)

    return _call
