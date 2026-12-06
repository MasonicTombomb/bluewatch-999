"""OnSceneDwellDriver — auto-advance ambulance on-scene phase chain.

Each call carries an :class:`OnSceneDwell`. When an ambulance unit
transitions to ``ON_SCENE`` the driver notes the sim-time, and on
every subsequent tick checks whether the current dwell window has
elapsed. On elapse it advances the unit through
``ON_SCENE → TREATING → PACKAGED`` — then publishes
``incident.ready_for_transport`` so the UI can present the
pre-alert dialog.

Fire and police calls have no ambulance-shaped dwell: the driver
is a no-op for units outside :class:`Service.AMBULANCE`.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import Service, UnitStatus
from ...core.events import (
    TOPIC_INCIDENT_READY_FOR_TRANSPORT,
    TOPIC_UNIT_STATUS_CHANGED,
    UnitStatusChanged,
)
from ...core.models import OnSceneDwell
from ..incidents.service import IncidentError, IncidentService
from ..vehicles.units import UnitService

_log = get_logger(__name__)


_NEXT_STATUS: dict[UnitStatus, UnitStatus] = {
    UnitStatus.ON_SCENE: UnitStatus.TREATING,
    UnitStatus.TREATING: UnitStatus.PACKAGED,
}


@dataclass
class _Timer:
    unit_id: str
    incident_id: str
    current_phase: UnitStatus
    phase_started_sim_s: float
    dwell: OnSceneDwell


DEFAULT_DWELL = OnSceneDwell()


@dataclass
class OnSceneDwellDriver:
    event_bus: EventBus
    incidents: IncidentService
    units: UnitService
    _dwell_by_call: dict[str, OnSceneDwell] = field(default_factory=dict)
    _timers: dict[str, _Timer] = field(default_factory=dict)
    _elapsed_sim_s: float = field(default=0.0, init=False)
    _packaging_done: set[str] = field(default_factory=set)
    _lock: threading.RLock = field(default_factory=threading.RLock, init=False)

    def __post_init__(self) -> None:
        self.event_bus.subscribe(TOPIC_UNIT_STATUS_CHANGED, self._on_status)

    def register_dwells(self, by_call_id: dict[str, OnSceneDwell]) -> None:
        self._dwell_by_call.update(by_call_id)

    def _dwell_for_incident(self, incident_id: str) -> OnSceneDwell:
        try:
            incident = self.incidents.get(incident_id)
        except IncidentError:
            return DEFAULT_DWELL
        if incident.call_id and incident.call_id in self._dwell_by_call:
            return self._dwell_by_call[incident.call_id]
        return DEFAULT_DWELL

    def _phase_duration(self, timer: _Timer) -> float:
        if timer.current_phase == UnitStatus.ON_SCENE:
            return timer.dwell.on_scene_s
        if timer.current_phase == UnitStatus.TREATING:
            return timer.dwell.treating_s
        if timer.current_phase == UnitStatus.PACKAGED:
            return timer.dwell.packaging_s
        return 0.0

    # ------------------------------------------------------------------
    # Event + tick hooks
    # ------------------------------------------------------------------

    def _on_status(self, payload: object) -> None:
        if not isinstance(payload, UnitStatusChanged):
            return
        try:
            unit = self.units.get(payload.unit_id)
        except Exception:
            return
        if unit.service != Service.AMBULANCE:
            return
        incident_id = unit.current_incident
        if incident_id is None:
            return
        with self._lock:
            if payload.current == UnitStatus.ON_SCENE:
                self._timers[payload.unit_id] = _Timer(
                    unit_id=payload.unit_id,
                    incident_id=incident_id,
                    current_phase=UnitStatus.ON_SCENE,
                    phase_started_sim_s=self._elapsed_sim_s,
                    dwell=self._dwell_for_incident(incident_id),
                )
                self._packaging_done.discard(payload.unit_id)
                return
            # Status jumped out of the dwell chain — drop the timer so we
            # don't fire stale transitions.
            if payload.current not in (
                UnitStatus.TREATING,
                UnitStatus.PACKAGED,
                UnitStatus.ON_SCENE,
            ):
                self._timers.pop(payload.unit_id, None)
                self._packaging_done.discard(payload.unit_id)
                return
            # We moved the unit ourselves — refresh the timer start.
            timer = self._timers.get(payload.unit_id)
            if timer is not None and payload.current in (
                UnitStatus.TREATING,
                UnitStatus.PACKAGED,
            ):
                timer.current_phase = payload.current
                timer.phase_started_sim_s = self._elapsed_sim_s

    def on_tick(self, dt_s: float) -> None:
        with self._lock:
            self._elapsed_sim_s += dt_s
            ready: list[tuple[str, UnitStatus]] = []
            fire_transport: list[_Timer] = []
            for timer in list(self._timers.values()):
                duration = self._phase_duration(timer)
                if duration <= 0:
                    continue
                if self._elapsed_sim_s - timer.phase_started_sim_s < duration:
                    continue
                next_status = _NEXT_STATUS.get(timer.current_phase)
                if next_status is not None:
                    ready.append((timer.unit_id, next_status))
                elif (
                    timer.current_phase == UnitStatus.PACKAGED
                    and timer.unit_id not in self._packaging_done
                ):
                    self._packaging_done.add(timer.unit_id)
                    fire_transport.append(timer)

        for unit_id, target in ready:
            try:
                self.units.set_status(unit_id, target)
            except Exception as err:
                _log.warning(
                    "dwell_transition_failed",
                    unit_id=unit_id,
                    target=target.value,
                    error=str(err),
                )

        for timer in fire_transport:
            self.event_bus.publish(
                TOPIC_INCIDENT_READY_FOR_TRANSPORT,
                {
                    "incident_id": timer.incident_id,
                    "unit_id": timer.unit_id,
                },
            )
            _log.info(
                "ready_for_transport",
                incident_id=timer.incident_id,
                unit_id=timer.unit_id,
            )
