"""EdgeModifier — dynamic road-network effects (Phase 11, roadmap §14).

An ``EdgeModifier`` stacks onto one routing edge for a bounded sim-time
window. The two levers are:

- ``speed_multiplier`` (0..1 slows, >1 speeds up — weather + traffic),
- ``blocked`` (True drops the edge out of the routable graph — closures).

Modifiers expire when the sim-clock passes ``expires_at_sim_s`` or on
explicit removal. Multiple modifiers compose: effective speed is the
product of every live modifier, blocked is the OR of every live
modifier.

``edge_key`` is the canonical ``(u, v, k)`` tuple the routing engine
uses. The store exposes a string form (``"u:v:k"``) as the primary
lookup to keep YAML authoring and event payloads JSON-friendly.
"""

from __future__ import annotations

from dataclasses import dataclass, field

EdgeKey = tuple[int, int, int]


def edge_key_str(key: EdgeKey) -> str:
    return f"{key[0]}:{key[1]}:{key[2]}"


def edge_key_from_str(key: str) -> EdgeKey:
    parts = key.split(":")
    if len(parts) != 3:
        raise ValueError(f"Invalid edge key {key!r}; expected 'u:v:k'")
    return int(parts[0]), int(parts[1]), int(parts[2])


@dataclass
class EdgeModifier:
    """One live effect applied to one edge."""

    modifier_id: str
    edge_key: EdgeKey
    speed_multiplier: float = 1.0
    blocked: bool = False
    expires_at_sim_s: float | None = None
    reason: str = ""
    source: str = ""  # "traffic", "weather", "closure", …
    applied_at_sim_s: float = 0.0
    payload: dict[str, str] = field(default_factory=dict)

    def is_expired_at(self, sim_s: float) -> bool:
        return (
            self.expires_at_sim_s is not None
            and sim_s >= self.expires_at_sim_s
        )
