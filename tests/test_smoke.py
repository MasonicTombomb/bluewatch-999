"""Phase 0 smoke tests: the package imports and core primitives work."""

from __future__ import annotations

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import ResponseLevel, Service, UnitStatus


def test_package_importable() -> None:
    import bluewtach_999

    assert callable(bluewtach_999.main)


def test_enums_present() -> None:
    assert UnitStatus.AVAILABLE.value == "available"
    assert Service.POLICE.value == "police"
    assert ResponseLevel.EMERGENCY.value == "emergency"


def test_event_bus_delivers() -> None:
    bus = EventBus()
    received: list[int] = []
    unsub = bus.subscribe("x", received.append)
    bus.publish("x", 1)
    bus.publish("x", 2)
    unsub()
    bus.publish("x", 3)
    assert received == [1, 2]
