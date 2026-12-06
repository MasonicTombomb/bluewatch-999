"""Phase 9 scheduler tests."""

from __future__ import annotations

from typing import Any

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.modules.simulation.scheduler import Scheduler, SchedulerError


def _bus_capture(bus: EventBus, topic: str) -> list[Any]:
    out: list[Any] = []
    bus.subscribe(topic, lambda p: out.append(p))
    return out


def test_scheduled_event_fires_on_the_right_tick() -> None:
    """At a 100 ms tick, an event set +60s away must fire on tick 601
    (i.e. after cumulative dt reaches 60s), never before."""
    bus = EventBus()
    sched = Scheduler(event_bus=bus)
    sched.schedule("scenario.ping", payload="hello", in_s=60.0)
    seen = _bus_capture(bus, "scenario.ping")

    # 600 ticks of 100 ms = 60.0 s — scheduler uses 1e-9 slack so the
    # event fires on this tick.
    for _ in range(600):
        sched.on_tick(0.1)
    assert len(seen) == 1
    assert seen[0] == "hello"

    # Another tick should not fire again.
    sched.on_tick(0.1)
    assert len(seen) == 1


def test_repeating_event_fires_on_cadence() -> None:
    bus = EventBus()
    sched = Scheduler(event_bus=bus)
    sched.schedule("tick_every_s", in_s=1.0, repeat_every_s=1.0)
    seen = _bus_capture(bus, "tick_every_s")

    for _ in range(100):  # 10s at 100ms
        sched.on_tick(0.1)
    assert len(seen) == 10


def test_cancel_prevents_firing() -> None:
    bus = EventBus()
    sched = Scheduler(event_bus=bus)
    evt = sched.schedule("oneshot", in_s=1.0)
    seen = _bus_capture(bus, "oneshot")
    assert sched.cancel(evt.event_id) is True

    for _ in range(50):
        sched.on_tick(0.1)
    assert seen == []


def test_scheduling_in_the_past_is_rejected() -> None:
    bus = EventBus()
    sched = Scheduler(event_bus=bus)
    sched.on_tick(10.0)
    try:
        sched.schedule("x", at_sim_s=5.0)
    except SchedulerError:
        return
    raise AssertionError("expected SchedulerError")


def test_schedule_requires_either_at_or_in() -> None:
    bus = EventBus()
    sched = Scheduler(event_bus=bus)
    for kwargs in [{}, {"at_sim_s": 1.0, "in_s": 1.0}]:
        try:
            sched.schedule("x", **kwargs)
        except SchedulerError:
            continue
        raise AssertionError("expected SchedulerError")


def test_two_events_at_same_time_fire_in_insertion_order() -> None:
    bus = EventBus()
    sched = Scheduler(event_bus=bus)
    seen: list[str] = []
    bus.subscribe("same_t", lambda p: seen.append(p))
    sched.schedule("same_t", payload="first", in_s=1.0)
    sched.schedule("same_t", payload="second", in_s=1.0)
    sched.schedule("same_t", payload="third", in_s=1.0)

    for _ in range(10):
        sched.on_tick(0.1)
    assert seen == ["first", "second", "third"]
