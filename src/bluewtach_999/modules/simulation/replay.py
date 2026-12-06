"""Replay recorder and player (roadmap §12.4, Phase 9).

- :class:`ReplayRecorder` subscribes to a configured set of topics on
  a live :class:`EventBus`, serialises every payload to a canonical
  JSON shape and appends one line per event to a JSONL file.
- :class:`ReplayPlayer` reads that JSONL back and republishes each
  event on a cloned bus with the same (topic, payload) in order.
  ``step_to(sim_s)`` advances up to a given sim-time; ``step_once``
  publishes the next recorded event.

The on-disk format is deliberately simple and machine-stable:

::

    {"seq": 1, "t": 0.100, "topic": "incident.created", "payload": {...}}

- ``seq`` is a monotonic 1-based counter.
- ``t`` is sim-elapsed seconds at the moment the recorder saw the
  event. Writes use fixed six-decimal precision so byte-identical
  determinism runs are possible.
- ``payload`` is the result of :func:`canonical_payload` which
  handles Pydantic BaseModels, dataclasses, enums, datetimes and a
  few primitives. Unserialisable fields drop to their ``repr``.

Files are flushed per line so a crashed session still yields a
readable transcript.
"""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger

_log = get_logger(__name__)


# Default topic allow-list. "Effects" we want to replay, not the raw
# tick stream (which replays would multiply by thousands).
DEFAULT_TOPICS: tuple[str, ...] = (
    "incident.created",
    "incident.updated",
    "incident.escalated",
    "incident.command_declared",
    "incident.commander_assigned",
    "dispatch.assigned",
    "dispatch.additional_requested",
    "route.assigned",
    "unit.status_changed",
    "station.registered",
    "call.started",
    "call.answered",
    "call.completed",
    "radio.message",
    "radio.emergency",
    "vehicle.position",
)


def canonical_payload(payload: Any) -> Any:
    """Serialise a bus payload into JSON-safe primitives.

    Kept standalone so tests can round-trip payloads without a bus.
    """
    if payload is None or isinstance(payload, bool | int | float | str):
        return payload
    if isinstance(payload, Enum):
        return payload.value
    if isinstance(payload, datetime):
        return payload.isoformat()
    if isinstance(payload, BaseModel):
        return canonical_payload(payload.model_dump(mode="json"))
    if is_dataclass(payload) and not isinstance(payload, type):
        return canonical_payload(asdict(payload))
    if isinstance(payload, dict):
        return {str(k): canonical_payload(v) for k, v in payload.items()}
    if isinstance(payload, list | tuple | set):
        return [canonical_payload(v) for v in payload]
    # Last resort — preserve the repr so a replay reader can see what
    # the live run saw.
    return repr(payload)


@dataclass
class _Entry:
    seq: int
    t: float
    topic: str
    payload: Any


@dataclass
class ReplayRecorder:
    """Subscribes to an event bus and writes a JSONL replay file."""

    event_bus: EventBus
    path: Path
    topics: tuple[str, ...] = DEFAULT_TOPICS
    clock: Any | None = None  # must expose ``elapsed_sim_s``
    _handle: io.TextIOBase | None = field(default=None, init=False)
    _seq: int = field(default=0, init=False)
    _unsubscribers: list[Callable[[], None]] = field(
        default_factory=list, init=False
    )

    # ------------------------------------------------------------------

    def start(self) -> None:
        if self._handle is not None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.path.open("w", encoding="utf-8")
        for topic in self.topics:
            def _handler(payload: Any, t: str = topic) -> None:
                self._record(t, payload)
            unsub = self.event_bus.subscribe(topic, _handler)
            self._unsubscribers.append(unsub)
        _log.info("replay_recorder_started", path=str(self.path))

    def stop(self) -> None:
        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()
        if self._handle is not None:
            self._handle.flush()
            self._handle.close()
            self._handle = None
        _log.info("replay_recorder_stopped", path=str(self.path), seq=self._seq)

    def __enter__(self) -> ReplayRecorder:
        self.start()
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.stop()

    @property
    def event_count(self) -> int:
        return self._seq

    # ------------------------------------------------------------------

    def _record(self, topic: str, payload: Any) -> None:
        if self._handle is None:
            return
        self._seq += 1
        t = float(getattr(self.clock, "elapsed_sim_s", 0.0) or 0.0)
        entry = {
            "seq": self._seq,
            "t": round(t, 6),
            "topic": topic,
            "payload": canonical_payload(payload),
        }
        self._handle.write(
            json.dumps(entry, sort_keys=True, separators=(",", ":"))
        )
        self._handle.write("\n")
        self._handle.flush()


# ----------------------------------------------------------------------
# Player
# ----------------------------------------------------------------------


@dataclass
class ReplayPlayer:
    """Reads a JSONL replay and republishes it on an event bus.

    Replays are read-only. The player keeps its own bus so the live
    simulation's subscribers aren't accidentally fed replay events; a
    UI in replay mode consumes :attr:`event_bus` directly.
    """

    path: Path
    event_bus: EventBus = field(default_factory=EventBus)
    _entries: list[_Entry] = field(default_factory=list, init=False)
    _cursor: int = field(default=0, init=False)
    _loaded: bool = field(default=False, init=False)

    def load(self) -> None:
        self._entries = list(self._iter_file())
        self._cursor = 0
        self._loaded = True
        _log.info("replay_player_loaded", path=str(self.path), count=len(self._entries))

    def _iter_file(self) -> Iterable[_Entry]:
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                yield _Entry(
                    seq=int(data["seq"]),
                    t=float(data["t"]),
                    topic=str(data["topic"]),
                    payload=data.get("payload"),
                )

    # ------------------------------------------------------------------

    def events(self) -> Iterator[_Entry]:
        if not self._loaded:
            self.load()
        return iter(self._entries)

    @property
    def total(self) -> int:
        if not self._loaded:
            self.load()
        return len(self._entries)

    @property
    def cursor(self) -> int:
        return self._cursor

    def reset(self) -> None:
        self._cursor = 0

    def step_once(self) -> _Entry | None:
        if not self._loaded:
            self.load()
        if self._cursor >= len(self._entries):
            return None
        entry = self._entries[self._cursor]
        self._cursor += 1
        self.event_bus.publish(entry.topic, entry.payload)
        return entry

    def step_to(self, sim_s: float) -> int:
        if not self._loaded:
            self.load()
        fired = 0
        while self._cursor < len(self._entries):
            entry = self._entries[self._cursor]
            if entry.t > sim_s + 1e-9:
                break
            self._cursor += 1
            self.event_bus.publish(entry.topic, entry.payload)
            fired += 1
        return fired

    def step_all(self) -> int:
        return self.step_to(float("inf"))
