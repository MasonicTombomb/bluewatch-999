"""Fixed-step simulation clock.

The clock runs on a ``QThread`` so vehicle movement and incident timers are
decoupled from the UI refresh rate (roadmap §12.1). It supports pause and
1×/2×/4×/8× multipliers.

Design:

- Tick interval is fixed (default 100 ms real-time at 1×). At 2× the clock
  fires every 50 ms real-time; at 8×, every 12.5 ms — bounded by
  ``MIN_INTERVAL_MS`` so we never saturate the CPU.
- Each tick emits ``tick`` with the simulated ``dt`` in seconds. Subscribers
  (movement integrator, incident timers, …) advance their state by that dt.
- The clock is a plain object usable without Qt for headless tests; when
  given a ``QThread`` to live on, it can also be started/stopped from the UI.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger

_log = get_logger(__name__)

TOPIC_SIMULATION_TICK = "simulation.tick"

MIN_INTERVAL_MS = 10
DEFAULT_INTERVAL_MS = 100

_SPEED_MULTIPLIERS: dict[str, float] = {
    "paused": 0.0,
    "1x": 1.0,
    "2x": 2.0,
    "4x": 4.0,
    "8x": 8.0,
}


@dataclass(frozen=True, slots=True)
class TickMetrics:
    """One-tick instrumentation snapshot (Phase 9)."""

    tick_count: int
    elapsed_sim_s: float
    last_tick_sim_dt: float
    last_tick_wall_ms: float
    wall_sim_ratio: float
    handlers_run_total: int
    recent_mean_wall_ms: float
    recent_mean_sim_dt: float


@dataclass
class SimulationClock:
    event_bus: EventBus
    tick_interval_ms: int = DEFAULT_INTERVAL_MS
    speed: str = "1x"

    _running: bool = field(default=False, init=False)
    _lock: threading.RLock = field(default_factory=threading.RLock, init=False)
    _thread: threading.Thread | None = field(default=None, init=False)
    _elapsed_sim_s: float = field(default=0.0, init=False)
    _tick_handlers: list[Callable[[float], None]] = field(default_factory=list, init=False)
    _tick_count: int = field(default=0, init=False)
    _handlers_run_total: int = field(default=0, init=False)
    _last_tick_sim_dt: float = field(default=0.0, init=False)
    _last_tick_wall_ms: float = field(default=0.0, init=False)
    _recent_sim_dt: deque[float] = field(
        default_factory=lambda: deque(maxlen=100), init=False
    )
    _recent_wall_ms: deque[float] = field(
        default_factory=lambda: deque(maxlen=100), init=False
    )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            self._running = True
            self._thread = threading.Thread(
                target=self._run, name="bluewatch-sim", daemon=True
            )
            self._thread.start()
            _log.info("simulation_clock_started", interval_ms=self.tick_interval_ms, speed=self.speed)

    def stop(self) -> None:
        with self._lock:
            self._running = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        _log.info("simulation_clock_stopped")

    def set_speed(self, speed: str) -> None:
        if speed not in _SPEED_MULTIPLIERS:
            raise ValueError(f"Unknown simulation speed {speed!r}")
        with self._lock:
            self.speed = speed
        _log.info("simulation_speed", speed=speed)

    @property
    def elapsed_sim_s(self) -> float:
        return self._elapsed_sim_s

    def on_tick(self, handler: Callable[[float], None]) -> Callable[[], None]:
        """Register a direct tick handler called synchronously on the sim thread.

        Prefer subscribing to :data:`TOPIC_SIMULATION_TICK` when you don't
        need the lowest-latency handler. Direct handlers are for the movement
        integrator, which runs every tick.
        """
        self._tick_handlers.append(handler)

        def _unregister() -> None:
            if handler in self._tick_handlers:
                self._tick_handlers.remove(handler)

        return _unregister

    def tick_once(self, dt_s: float) -> None:
        """Advance the simulation by ``dt_s`` seconds (headless-test helper)."""
        self._dispatch(dt_s)

    def step_once(self) -> None:
        """Advance exactly one default-interval sim-tick.

        The step converts the configured ``tick_interval_ms`` into a
        sim-dt using the current speed multiplier; ``"paused"`` still
        steps forward one interval so a human can inch through time
        a tick at a time.
        """
        multiplier = _SPEED_MULTIPLIERS.get(self.speed, 1.0) or 1.0
        sim_dt = (self.tick_interval_ms / 1000.0) * multiplier
        self._dispatch(sim_dt)

    def seek_to(self, sim_s: float) -> int:
        """Advance the clock to the given sim-seconds in one synthetic tick.

        Only safe when the clock isn't running; typical callers are
        the replay viewer (which drives time by seeking).
        Returns the number of ticks dispatched (always 1 or 0).
        """
        if sim_s < self._elapsed_sim_s:
            raise ValueError(
                f"seek_to cannot go backwards ({sim_s} < {self._elapsed_sim_s})"
            )
        delta = sim_s - self._elapsed_sim_s
        if delta <= 0:
            return 0
        self._dispatch(delta)
        return 1

    @property
    def metrics(self) -> TickMetrics:
        if self._recent_wall_ms:
            mean_wall = sum(self._recent_wall_ms) / len(self._recent_wall_ms)
        else:
            mean_wall = 0.0
        if self._recent_sim_dt:
            mean_sim = sum(self._recent_sim_dt) / len(self._recent_sim_dt)
        else:
            mean_sim = 0.0
        ratio = (
            (mean_wall / 1000.0) / mean_sim if mean_sim > 0 else 0.0
        )
        return TickMetrics(
            tick_count=self._tick_count,
            elapsed_sim_s=self._elapsed_sim_s,
            last_tick_sim_dt=self._last_tick_sim_dt,
            last_tick_wall_ms=self._last_tick_wall_ms,
            wall_sim_ratio=ratio,
            handlers_run_total=self._handlers_run_total,
            recent_mean_wall_ms=mean_wall,
            recent_mean_sim_dt=mean_sim,
        )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _run(self) -> None:
        last_real = time.monotonic()
        while True:
            with self._lock:
                if not self._running:
                    return
                multiplier = _SPEED_MULTIPLIERS[self.speed]
                interval_ms = max(MIN_INTERVAL_MS, self.tick_interval_ms)
            time.sleep(interval_ms / 1000.0)
            now = time.monotonic()
            real_dt = now - last_real
            last_real = now
            sim_dt = real_dt * multiplier
            if sim_dt > 0:
                try:
                    self._dispatch(sim_dt)
                except Exception as err:
                    # The sim loop must survive a bad tick.
                    _log.warning("simulation_tick_dispatch_failed", error=str(err))

    def _dispatch(self, sim_dt: float) -> None:
        wall_start = time.monotonic()
        self._elapsed_sim_s += sim_dt
        # Direct handlers first (movement must run before anything that reads
        # the updated unit positions). One raising handler must never stop the
        # others firing — most tick subscribers are independent.
        ran = 0
        for handler in list(self._tick_handlers):
            try:
                handler(sim_dt)
            except Exception as err:
                _log.warning(
                    "simulation_tick_handler_raised",
                    handler=getattr(handler, "__qualname__", repr(handler)),
                    error=str(err),
                )
            else:
                ran += 1
        try:
            self.event_bus.publish(TOPIC_SIMULATION_TICK, sim_dt)
        except Exception as err:
            _log.warning("simulation_tick_publish_failed", error=str(err))
        wall_ms = (time.monotonic() - wall_start) * 1000.0
        self._tick_count += 1
        self._handlers_run_total += ran
        self._last_tick_sim_dt = sim_dt
        self._last_tick_wall_ms = wall_ms
        self._recent_sim_dt.append(sim_dt)
        self._recent_wall_ms.append(wall_ms)
