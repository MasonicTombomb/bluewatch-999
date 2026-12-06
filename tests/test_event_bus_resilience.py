"""EventBus + SimulationClock resilience tests.

Guard against the "silently stops firing" bug class:

- A raising subscriber on one topic must not block the others.
- A raising direct tick handler must not block the `simulation.tick`
  publish nor other tick handlers.
- A raising tick handler must not kill the sim worker thread.
"""

from __future__ import annotations

import time

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.modules.simulation.clock import (
    TOPIC_SIMULATION_TICK,
    SimulationClock,
)


def test_raising_subscriber_does_not_block_others() -> None:
    bus = EventBus()
    seen: list[str] = []

    def raiser(_payload: object) -> None:
        raise RuntimeError("boom")

    bus.subscribe("topic", raiser)
    bus.subscribe("topic", lambda p: seen.append(p))
    bus.publish("topic", "ok")
    assert seen == ["ok"]


def test_raising_tick_handler_does_not_block_later_handlers() -> None:
    bus = EventBus()
    clock = SimulationClock(event_bus=bus)
    seen: list[float] = []
    tick_seen: list[float] = []

    def raiser(_dt: float) -> None:
        raise RuntimeError("boom")

    clock.on_tick(raiser)
    clock.on_tick(seen.append)
    bus.subscribe(TOPIC_SIMULATION_TICK, tick_seen.append)
    clock.tick_once(0.1)

    assert seen == [0.1]
    assert tick_seen == [0.1]


def test_sim_thread_survives_raising_handler() -> None:
    bus = EventBus()
    clock = SimulationClock(event_bus=bus, tick_interval_ms=10)
    good_calls: list[float] = []

    def raiser(_dt: float) -> None:
        raise RuntimeError("boom")

    clock.on_tick(raiser)
    clock.on_tick(good_calls.append)
    clock.set_speed("4x")
    clock.start()
    try:
        deadline = time.monotonic() + 1.0
        while not good_calls and time.monotonic() < deadline:
            time.sleep(0.02)
    finally:
        clock.stop()
    assert good_calls, "sim thread should keep ticking after a bad handler"


def test_bus_logs_but_does_not_raise_on_failure() -> None:
    """Confirm publish returns normally even when a subscriber raises."""
    bus = EventBus()

    def raiser(_payload: object) -> None:
        raise ValueError("nope")

    bus.subscribe("t", raiser)
    # Should not raise.
    bus.publish("t", None)
