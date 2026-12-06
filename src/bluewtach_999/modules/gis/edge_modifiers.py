"""EdgeModifierService — live road-network effects store (Phase 11).

Keeps every active :class:`EdgeModifier` indexed by edge key. The
routing engine consults ``effective_speed_multiplier`` and
``is_blocked`` per edge while computing a path, and
``active_for(edge_key)`` is used by the UI for tooltips and the
closure overlay.

The service is driven by the shared sim clock: each tick's
``on_tick`` call advances the internal elapsed counter and expires any
modifier whose ``expires_at_sim_s`` has passed. Expiry publishes
``road.modifier_expired`` on the bus so the map overlay can refresh.
"""

from __future__ import annotations

import contextlib
import itertools
import threading
from collections import defaultdict
from dataclasses import dataclass, field

from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.models import EdgeKey, EdgeModifier

_log = get_logger(__name__)

TOPIC_ROAD_MODIFIER_ADDED = "road.modifier_added"
TOPIC_ROAD_MODIFIER_REMOVED = "road.modifier_removed"
TOPIC_ROAD_MODIFIER_EXPIRED = "road.modifier_expired"
TOPIC_ROAD_CLOSED = "road.closed"
TOPIC_ROAD_OPENED = "road.opened"


@dataclass
class EdgeModifierService:
    event_bus: EventBus
    _by_edge: defaultdict[EdgeKey, list[EdgeModifier]] = field(
        default_factory=lambda: defaultdict(list), init=False
    )
    _by_id: dict[str, EdgeModifier] = field(default_factory=dict, init=False)
    _counter: itertools.count[int] = field(
        default_factory=lambda: itertools.count(1), init=False
    )
    _elapsed_sim_s: float = field(default=0.0, init=False)
    _lock: threading.RLock = field(default_factory=threading.RLock, init=False)

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------

    def add(self, modifier: EdgeModifier) -> EdgeModifier:
        with self._lock:
            if not modifier.modifier_id:
                modifier = EdgeModifier(
                    modifier_id=f"MOD-{next(self._counter):06d}",
                    edge_key=modifier.edge_key,
                    speed_multiplier=modifier.speed_multiplier,
                    blocked=modifier.blocked,
                    expires_at_sim_s=modifier.expires_at_sim_s,
                    reason=modifier.reason,
                    source=modifier.source,
                    applied_at_sim_s=self._elapsed_sim_s,
                    payload=dict(modifier.payload),
                )
            else:
                modifier.applied_at_sim_s = self._elapsed_sim_s
            self._by_edge[modifier.edge_key].append(modifier)
            self._by_id[modifier.modifier_id] = modifier
        self.event_bus.publish(TOPIC_ROAD_MODIFIER_ADDED, modifier)
        if modifier.blocked:
            self.event_bus.publish(TOPIC_ROAD_CLOSED, modifier)
        _log.info(
            "edge_modifier_added",
            modifier_id=modifier.modifier_id,
            edge=modifier.edge_key,
            multiplier=modifier.speed_multiplier,
            blocked=modifier.blocked,
            source=modifier.source,
        )
        return modifier

    def remove(self, modifier_id: str) -> bool:
        with self._lock:
            modifier = self._by_id.pop(modifier_id, None)
            if modifier is None:
                return False
            with contextlib.suppress(ValueError):
                self._by_edge[modifier.edge_key].remove(modifier)
            if not self._by_edge[modifier.edge_key]:
                del self._by_edge[modifier.edge_key]
        self.event_bus.publish(TOPIC_ROAD_MODIFIER_REMOVED, modifier)
        if modifier.blocked:
            self.event_bus.publish(TOPIC_ROAD_OPENED, modifier)
        return True

    def clear(self) -> None:
        with self._lock:
            self._by_edge.clear()
            self._by_id.clear()

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------

    def active_for(self, edge_key: EdgeKey) -> list[EdgeModifier]:
        with self._lock:
            return list(self._by_edge.get(edge_key, ()))

    def effective_speed_multiplier(self, edge_key: EdgeKey) -> float:
        mult = 1.0
        for m in self.active_for(edge_key):
            if m.blocked:
                continue
            mult *= m.speed_multiplier
        return max(0.01, mult)

    def is_blocked(self, edge_key: EdgeKey) -> bool:
        return any(m.blocked for m in self.active_for(edge_key))

    def all(self) -> list[EdgeModifier]:
        with self._lock:
            return list(self._by_id.values())

    def blocked_edges(self) -> list[EdgeKey]:
        with self._lock:
            return [k for k, mods in self._by_edge.items() if any(m.blocked for m in mods)]

    # ------------------------------------------------------------------
    # Tick
    # ------------------------------------------------------------------

    def on_tick(self, dt_s: float) -> None:
        with self._lock:
            self._elapsed_sim_s += dt_s
            now = self._elapsed_sim_s
            expired = [m for m in self._by_id.values() if m.is_expired_at(now)]
        for m in expired:
            self.remove(m.modifier_id)
            self.event_bus.publish(TOPIC_ROAD_MODIFIER_EXPIRED, m)

    @property
    def elapsed_sim_s(self) -> float:
        return self._elapsed_sim_s
