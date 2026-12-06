"""Phase 9 determinism tests.

Two instances booted with the same seed must produce byte-identical
replay JSONL for the same scenario. The scenario exercises:

- the scheduler (ordered fires),
- the RNG (payloads built from rng.choice / rng.randint / rng.gauss),
- the recorder's serialisation.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from bluewtach_999.app.event_bus import EventBus
from bluewtach_999.modules.simulation.replay import ReplayRecorder
from bluewtach_999.modules.simulation.rng import SimulationRng
from bluewtach_999.modules.simulation.scheduler import Scheduler


@dataclass
class _FakeClock:
    elapsed_sim_s: float = 0.0


_WORDS = ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot")
_TOPICS = ("scenario.ping",)


def _run_scenario(path: Path, seed: int = 42) -> None:
    bus = EventBus()
    clock = _FakeClock()
    rng = SimulationRng(seed=seed)
    sched = Scheduler(event_bus=bus)

    # Schedule 50 events across sim time, each payload built from RNG.
    for i in range(50):
        sched.schedule(
            "scenario.ping",
            payload={
                "i": i,
                "word": rng.choice(_WORDS),
                "n": rng.randint(0, 99),
                "x": round(rng.gauss(mu=0.0, sigma=1.0), 4),
            },
            in_s=float(i) * 0.1 + 0.1,
        )

    recorder = ReplayRecorder(
        event_bus=bus, path=path, clock=clock, topics=_TOPICS
    )
    recorder.start()
    try:
        for _ in range(60):  # 6s @ 100 ms
            clock.elapsed_sim_s = round(clock.elapsed_sim_s + 0.1, 3)
            sched.on_tick(0.1)
    finally:
        recorder.stop()


def test_same_seed_produces_byte_identical_replay(tmp_path: Path) -> None:
    a = tmp_path / "a.jsonl"
    b = tmp_path / "b.jsonl"
    _run_scenario(a, seed=1337)
    _run_scenario(b, seed=1337)
    assert a.read_bytes() == b.read_bytes()


def test_different_seeds_diverge(tmp_path: Path) -> None:
    a = tmp_path / "a.jsonl"
    b = tmp_path / "b.jsonl"
    _run_scenario(a, seed=1337)
    _run_scenario(b, seed=9999)
    assert a.read_bytes() != b.read_bytes()


def test_rng_snapshot_round_trips() -> None:
    rng = SimulationRng(seed=7)
    for _ in range(25):
        rng.random()
    snap = rng.snapshot()
    before = [rng.random() for _ in range(10)]

    rng.restore(snap)
    after = [rng.random() for _ in range(10)]
    assert before == after
    assert rng.call_count == 25 + 10


def test_rng_spawn_is_stable() -> None:
    parent_a = SimulationRng(seed=100)
    parent_b = SimulationRng(seed=100)
    child_a = parent_a.spawn("traffic")
    child_b = parent_b.spawn("traffic")
    assert [child_a.random() for _ in range(5)] == [
        child_b.random() for _ in range(5)
    ]
    diff_label = parent_a.spawn("weather")
    assert diff_label.seed != child_a.seed
