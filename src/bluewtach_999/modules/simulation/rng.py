"""SimulationRng — the single source of randomness (roadmap §12.2).

Phase 9 pulls every stochastic call in the simulation through one
``SimulationRng`` instance. The instance is seedable, cloneable, and
exposes an incrementing ``call_count`` so test harnesses can verify
that two parallel runs consumed the same number of random values.

Design:

- Facade over :class:`random.Random` with the methods the simulation
  actually uses (``random``, ``uniform``, ``randint``, ``choice``,
  ``choices``, ``gauss``).
- Each call increments ``call_count`` so divergence is detectable.
- ``snapshot()`` / ``restore(state)`` round-trip the internal state,
  letting save/load (Phase 13) and replay resume mid-stream.
- ``spawn(label)`` returns a child RNG seeded deterministically from
  the parent's state and the label; use it when a subsystem wants
  its own independent stream that still derives from the parent
  seed (e.g. caller-behaviour error rolls vs. progression jitter).
"""

from __future__ import annotations

import hashlib
import random
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, TypeVar

T = TypeVar("T")

DEFAULT_SEED = 20_260_101


def _spawn_seed(parent_state: tuple[Any, ...], label: str) -> int:
    """Derive a child seed from a parent RNG state and a label.

    Uses SHA-256 so renaming a label changes every downstream value
    but the same (parent state, label) pair always produces the same
    seed.
    """
    digest = hashlib.sha256()
    digest.update(repr(parent_state).encode())
    digest.update(b"::")
    digest.update(label.encode())
    return int.from_bytes(digest.digest()[:8], "big", signed=False)


@dataclass
class SimulationRng:
    """Deterministic RNG facade."""

    seed: int = DEFAULT_SEED
    _rng: random.Random = field(init=False)
    _call_count: int = field(default=0, init=False)
    _lock: threading.RLock = field(default_factory=threading.RLock, init=False)

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    @property
    def call_count(self) -> int:
        return self._call_count

    def snapshot(self) -> tuple[Any, ...]:
        with self._lock:
            return (self._call_count, self._rng.getstate())

    def restore(self, state: tuple[Any, ...]) -> None:
        with self._lock:
            call_count, rng_state = state
            self._call_count = int(call_count)
            self._rng.setstate(rng_state)

    def reseed(self, seed: int) -> None:
        with self._lock:
            self.seed = seed
            self._rng = random.Random(seed)
            self._call_count = 0

    def spawn(self, label: str) -> SimulationRng:
        with self._lock:
            child_seed = _spawn_seed(self._rng.getstate(), label)
        return SimulationRng(seed=child_seed)

    # ------------------------------------------------------------------
    # Random values
    # ------------------------------------------------------------------

    def random(self) -> float:
        with self._lock:
            self._call_count += 1
            return self._rng.random()

    def uniform(self, lo: float, hi: float) -> float:
        with self._lock:
            self._call_count += 1
            return self._rng.uniform(lo, hi)

    def randint(self, lo: int, hi: int) -> int:
        with self._lock:
            self._call_count += 1
            return self._rng.randint(lo, hi)

    def choice(self, seq: Sequence[T]) -> T:
        if not seq:
            raise IndexError("SimulationRng.choice from empty sequence")
        with self._lock:
            self._call_count += 1
            return self._rng.choice(seq)

    def choices(
        self,
        population: Sequence[T],
        *,
        weights: Iterable[float] | None = None,
        k: int = 1,
    ) -> list[T]:
        with self._lock:
            self._call_count += 1
            return self._rng.choices(
                population, weights=list(weights) if weights else None, k=k
            )

    def gauss(self, mu: float = 0.0, sigma: float = 1.0) -> float:
        with self._lock:
            self._call_count += 1
            return self._rng.gauss(mu, sigma)

    def roll(self, probability: float) -> bool:
        """Return True with the given probability (0..1)."""
        return self.random() < probability
