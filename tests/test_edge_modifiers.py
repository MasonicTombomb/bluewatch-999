"""Phase 11 edge-modifier service tests."""

from __future__ import annotations

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.models import EdgeModifier
from bluewtach_999.modules.gis.edge_modifiers import (
    TOPIC_ROAD_CLOSED,
    TOPIC_ROAD_MODIFIER_EXPIRED,
    TOPIC_ROAD_OPENED,
    EdgeModifierService,
)


def test_add_and_lookup_modifier() -> None:
    bus = EventBus()
    svc = EdgeModifierService(event_bus=bus)
    svc.add(EdgeModifier(modifier_id="", edge_key=(1, 2, 0), speed_multiplier=0.5))
    assert svc.effective_speed_multiplier((1, 2, 0)) == 0.5
    assert svc.effective_speed_multiplier((9, 9, 9)) == 1.0


def test_composition_multiplies() -> None:
    bus = EventBus()
    svc = EdgeModifierService(event_bus=bus)
    svc.add(EdgeModifier(modifier_id="", edge_key=(1, 2, 0), speed_multiplier=0.5))
    svc.add(EdgeModifier(modifier_id="", edge_key=(1, 2, 0), speed_multiplier=0.8))
    assert svc.effective_speed_multiplier((1, 2, 0)) == 0.4


def test_blocked_or_wins() -> None:
    bus = EventBus()
    svc = EdgeModifierService(event_bus=bus)
    closed: list[EdgeModifier] = []
    bus.subscribe(TOPIC_ROAD_CLOSED, closed.append)
    svc.add(EdgeModifier(modifier_id="", edge_key=(3, 4, 0), blocked=True))
    svc.add(EdgeModifier(modifier_id="", edge_key=(3, 4, 0), speed_multiplier=0.5))
    assert svc.is_blocked((3, 4, 0)) is True
    assert closed, "road.closed must fire when a blocking modifier lands"


def test_expiry_at_tick() -> None:
    bus = EventBus()
    svc = EdgeModifierService(event_bus=bus)
    expired: list[EdgeModifier] = []
    bus.subscribe(TOPIC_ROAD_MODIFIER_EXPIRED, expired.append)
    svc.add(
        EdgeModifier(
            modifier_id="",
            edge_key=(1, 2, 0),
            speed_multiplier=0.5,
            expires_at_sim_s=30.0,
        )
    )
    svc.on_tick(20.0)  # 20s elapsed — still live
    assert svc.effective_speed_multiplier((1, 2, 0)) == 0.5
    svc.on_tick(15.0)  # 35s elapsed — expired
    assert svc.effective_speed_multiplier((1, 2, 0)) == 1.0
    assert expired


def test_remove_fires_road_opened_for_blocking() -> None:
    bus = EventBus()
    svc = EdgeModifierService(event_bus=bus)
    opened: list[EdgeModifier] = []
    bus.subscribe(TOPIC_ROAD_OPENED, opened.append)
    m = svc.add(EdgeModifier(modifier_id="", edge_key=(5, 6, 0), blocked=True))
    assert svc.remove(m.modifier_id)
    assert svc.is_blocked((5, 6, 0)) is False
    assert opened
