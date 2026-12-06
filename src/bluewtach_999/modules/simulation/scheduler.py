"""Scheduler — fire bus events at scheduled sim-times (roadmap §12.3).

Phase 9 ships the minimum useful shape:

- :class:`ScheduledEvent` is a simple record of ``(trigger_at_sim_s,
  topic, payload, repeat_every_s, tag)`` with a stable ``event_id``.
- :class:`Scheduler` keeps a time-ordered priority queue, fires every
  event whose trigger has passed on each ``on_tick`` call, and
  re-queues repeating events with a bumped ``trigger_at_sim_s``.
- Time is driven by elapsed sim-seconds that the caller feeds in; the
  scheduler never looks at the wall clock. This keeps it compatible
  with replay (where time jumps around) and with headless tests.

The scheduler is strictly ordered: two events with the same trigger
time fire in insertion order so deterministic runs remain
deterministic.
"""

from __future__ import annotations

import heapq
import itertools
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger

_log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ScheduledEvent:
    event_id: str
    trigger_at_sim_s: float
    topic: str
    payload: Any = None
    repeat_every_s: float | None = None
    tag: str = ""


class SchedulerError(Exception):
    pass


@dataclass
class Scheduler:
    """Fires events at scheduled sim times onto the event bus."""

    event_bus: EventBus
    _elapsed_sim_s: float = 0.0
    _heap: list[tuple[float, int, ScheduledEvent]] = field(default_factory=list)
    _cancelled: set[str] = field(default_factory=set)
    _counter: itertools.count[int] = field(
        default_factory=lambda: itertools.count(1), init=False
    )
    _seq: itertools.count[int] = field(
        default_factory=lambda: itertools.count(1), init=False
    )
    _lock: threading.RLock = field(default_factory=threading.RLock, init=False)
    _handlers_run: int = 0
    _events_fired: int = 0

    # ------------------------------------------------------------------
    # Scheduling
    # ------------------------------------------------------------------

    def schedule(
        self,
        topic: str,
        payload: Any = None,
        *,
        at_sim_s: float | None = None,
        in_s: float | None = None,
        repeat_every_s: float | None = None,
        tag: str = "",
    ) -> ScheduledEvent:
        """Schedule a bus event to fire in the future.

        Exactly one of ``at_sim_s`` or ``in_s`` must be supplied.
        """
        if (at_sim_s is None) == (in_s is None):
            raise SchedulerError("Pass exactly one of at_sim_s or in_s")
        with self._lock:
            trigger = (
                float(at_sim_s)
                if at_sim_s is not None
                else self._elapsed_sim_s + float(in_s or 0.0)
            )
            if trigger < self._elapsed_sim_s:
                raise SchedulerError(
                    f"Cannot schedule {topic!r} in the past "
                    f"({trigger:.3f} < {self._elapsed_sim_s:.3f})"
                )
            event = ScheduledEvent(
                event_id=f"SCH-{next(self._counter):06d}",
                trigger_at_sim_s=trigger,
                topic=topic,
                payload=payload,
                repeat_every_s=repeat_every_s,
                tag=tag,
            )
            heapq.heappush(
                self._heap, (event.trigger_at_sim_s, next(self._seq), event)
            )
        _log.debug(
            "scheduler_scheduled",
            event_id=event.event_id,
            topic=topic,
            trigger=event.trigger_at_sim_s,
        )
        return event

    def cancel(self, event_id: str) -> bool:
        with self._lock:
            if any(event.event_id == event_id for _, _, event in self._heap):
                self._cancelled.add(event_id)
                return True
        return False

    def pending(self) -> list[ScheduledEvent]:
        with self._lock:
            return [
                event
                for _, _, event in sorted(self._heap)
                if event.event_id not in self._cancelled
            ]

    # ------------------------------------------------------------------
    # Tick
    # ------------------------------------------------------------------

    def on_tick(self, dt_s: float) -> None:
        with self._lock:
            self._elapsed_sim_s += dt_s
            fireable: list[ScheduledEvent] = []
            while self._heap and self._heap[0][0] <= self._elapsed_sim_s + 1e-9:
                _, _, event = heapq.heappop(self._heap)
                if event.event_id in self._cancelled:
                    self._cancelled.discard(event.event_id)
                    continue
                fireable.append(event)
                if event.repeat_every_s and event.repeat_every_s > 0:
                    next_event = ScheduledEvent(
                        event_id=event.event_id,
                        trigger_at_sim_s=event.trigger_at_sim_s
                        + event.repeat_every_s,
                        topic=event.topic,
                        payload=event.payload,
                        repeat_every_s=event.repeat_every_s,
                        tag=event.tag,
                    )
                    heapq.heappush(
                        self._heap,
                        (next_event.trigger_at_sim_s, next(self._seq), next_event),
                    )

        for event in fireable:
            self.event_bus.publish(event.topic, event.payload)
            self._events_fired += 1

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    @property
    def elapsed_sim_s(self) -> float:
        with self._lock:
            return self._elapsed_sim_s

    @property
    def events_fired(self) -> int:
        return self._events_fired

    def reset(self, *, elapsed_sim_s: float = 0.0) -> None:
        with self._lock:
            self._elapsed_sim_s = elapsed_sim_s
            self._heap.clear()
            self._cancelled.clear()
            self._events_fired = 0

    def bind_to_clock(
        self, register: Callable[[Callable[[float], None]], Any]
    ) -> None:
        """Register ``on_tick`` as a direct handler on a clock-like object."""
        register(self.on_tick)
