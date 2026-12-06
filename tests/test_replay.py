"""Phase 9 replay-recorder / player round-trip tests."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.core.enums import Service, UnitStatus
from bluewtach_999.core.events import (
    TOPIC_DISPATCH_ASSIGNED,
    TOPIC_INCIDENT_CREATED,
    TOPIC_UNIT_STATUS_CHANGED,
    DispatchAssigned,
    IncidentCreated,
    UnitStatusChanged,
)
from bluewtach_999.core.models import LatLon
from bluewtach_999.modules.simulation.replay import (
    DEFAULT_TOPICS,
    ReplayPlayer,
    ReplayRecorder,
    canonical_payload,
)


@dataclass
class _FakeClock:
    elapsed_sim_s: float = 0.0


def test_canonical_payload_handles_dataclass_and_enum() -> None:
    payload = IncidentCreated(
        incident_id="INC-0001",
        service=Service.POLICE,
        location=LatLon(lat=53.959, lon=-1.08),
        title="Test",
        priority="P1",
    )
    serialised = canonical_payload(payload)
    assert serialised["incident_id"] == "INC-0001"
    assert serialised["service"] == "police"
    assert serialised["location"]["lat"] == 53.959
    assert serialised["priority"] == "P1"


def test_recorder_writes_jsonl_and_player_round_trips(tmp_path: Path) -> None:
    bus = EventBus()
    clock = _FakeClock()
    path = tmp_path / "session.jsonl"

    with ReplayRecorder(event_bus=bus, path=path, clock=clock) as recorder:
        bus.publish(
            TOPIC_INCIDENT_CREATED,
            IncidentCreated(
                incident_id="INC-0001",
                service=Service.POLICE,
                location=LatLon(lat=53.959, lon=-1.08),
                title="Test",
                priority="P1",
            ),
        )
        clock.elapsed_sim_s = 0.5
        bus.publish(
            TOPIC_DISPATCH_ASSIGNED,
            DispatchAssigned(unit_id="POL-01", incident_id="INC-0001"),
        )
        clock.elapsed_sim_s = 1.2
        bus.publish(
            TOPIC_UNIT_STATUS_CHANGED,
            UnitStatusChanged(
                unit_id="POL-01",
                previous=UnitStatus.AVAILABLE,
                current=UnitStatus.ASSIGNED,
            ),
        )
        assert recorder.event_count == 3

    # Replay — collect on the player's own bus.
    player = ReplayPlayer(path=path)
    seen: list[Any] = []
    for topic in DEFAULT_TOPICS:
        player.event_bus.subscribe(
            topic, lambda payload, t=topic: seen.append((t, payload))
        )
    player.step_all()

    topics = [t for t, _ in seen]
    assert topics == [
        TOPIC_INCIDENT_CREATED,
        TOPIC_DISPATCH_ASSIGNED,
        TOPIC_UNIT_STATUS_CHANGED,
    ]
    first_payload = seen[0][1]
    assert first_payload["incident_id"] == "INC-0001"
    assert first_payload["service"] == "police"


def test_player_step_to_respects_time_cutoff(tmp_path: Path) -> None:
    bus = EventBus()
    clock = _FakeClock()
    path = tmp_path / "session.jsonl"

    with ReplayRecorder(event_bus=bus, path=path, clock=clock) as _r:
        for i in range(5):
            clock.elapsed_sim_s = float(i)
            bus.publish(TOPIC_INCIDENT_CREATED, {"idx": i})

    player = ReplayPlayer(path=path)
    seen: list[Any] = []
    player.event_bus.subscribe(TOPIC_INCIDENT_CREATED, seen.append)

    fired = player.step_to(2.0)
    assert fired == 3  # events at t=0,1,2
    assert player.cursor == 3
    assert [p["idx"] for p in seen] == [0, 1, 2]

    fired = player.step_to(5.0)
    assert fired == 2
    assert [p["idx"] for p in seen] == [0, 1, 2, 3, 4]


def test_recorder_only_records_configured_topics(tmp_path: Path) -> None:
    bus = EventBus()
    clock = _FakeClock()
    path = tmp_path / "selective.jsonl"
    topics = ("alpha",)
    with ReplayRecorder(event_bus=bus, path=path, topics=topics, clock=clock) as _r:
        bus.publish("alpha", {"x": 1})
        bus.publish("beta", {"x": 2})
        bus.publish("alpha", {"x": 3})
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
