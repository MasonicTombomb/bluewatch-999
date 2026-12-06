"""ChainDriver — spawn follow-on incidents from a running one (Phase 18).

Subscribes to ``incident.escalated`` and ``unit.status_changed``. When
one of the shipped :class:`ChainRule` records matches, schedules a
``chain.spawn_requested`` event on the scheduler at the rule's delay;
on firing, ``_on_spawn`` starts the target call at an offset from the
source's location.

Deterministic given the same RNG state + the same event stream — the
driver uses the simulation RNG for the probability roll only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from ...app.config_manager import ConfigError, ConfigManager
from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import UnitStatus
from ...core.events import (
    TOPIC_INCIDENT_ESCALATED,
    TOPIC_UNIT_STATUS_CHANGED,
)
from ...core.models import (
    ChainCatalogue,
    ChainRule,
    LatLon,
)
from ..calls.service import CallService
from ..incidents.service import IncidentError, IncidentService
from ..simulation.rng import SimulationRng
from ..simulation.scheduler import Scheduler
from ..vehicles.units import UnitError, UnitService

_log = get_logger(__name__)

TOPIC_CHAIN_SPAWN_REQUESTED = "chain.spawn_requested"
TOPIC_CHAIN_SPAWNED = "chain.spawned"

_EARTH_RADIUS_M = 6_371_000.0


def _offset_latlon(origin: LatLon, bearing_deg: float, distance_m: float) -> LatLon:
    """Great-circle destination point given origin + bearing + distance."""
    if distance_m <= 0:
        return origin
    br = math.radians(bearing_deg)
    d_over_r = distance_m / _EARTH_RADIUS_M
    lat1 = math.radians(origin.lat)
    lon1 = math.radians(origin.lon)
    lat2 = math.asin(
        math.sin(lat1) * math.cos(d_over_r)
        + math.cos(lat1) * math.sin(d_over_r) * math.cos(br)
    )
    lon2 = lon1 + math.atan2(
        math.sin(br) * math.sin(d_over_r) * math.cos(lat1),
        math.cos(d_over_r) - math.sin(lat1) * math.sin(lat2),
    )
    return LatLon(lat=math.degrees(lat2), lon=math.degrees(lon2))


@dataclass
class ChainDriver:
    event_bus: EventBus
    scheduler: Scheduler
    calls: CallService
    incidents: IncidentService
    units: UnitService
    rng: SimulationRng
    config: ConfigManager | None = None

    _rules: list[ChainRule] = field(default_factory=list)
    _fired_rules: set[tuple[str, str]] = field(default_factory=set)  # (rule_id, incident_id)
    _loaded: bool = False
    _subscribed: bool = False
    _spawned: int = 0

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------

    def load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if self.config is None:
            return
        try:
            catalogues = self.config.load_all("chains", ChainCatalogue)
        except ConfigError as err:
            _log.warning("chain_catalogue_load_failed", error=str(err))
            return
        seen: set[str] = set()
        for cat in catalogues:
            for rule in cat.rules:
                if rule.rule_id in seen:
                    _log.warning("chain_rule_duplicate", rule_id=rule.rule_id)
                    continue
                seen.add(rule.rule_id)
                self._rules.append(rule)
        _log.info("chain_catalogue_loaded", count=len(self._rules))

    def subscribe(self) -> None:
        """Install bus subscriptions. Idempotent."""
        if self._subscribed:
            return
        self.event_bus.subscribe(TOPIC_INCIDENT_ESCALATED, self._on_escalated)
        self.event_bus.subscribe(
            TOPIC_UNIT_STATUS_CHANGED, self._on_unit_status
        )
        self.event_bus.subscribe(TOPIC_CHAIN_SPAWN_REQUESTED, self._on_spawn)
        self._subscribed = True

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    @property
    def total_spawned(self) -> int:
        return self._spawned

    def rules(self) -> list[ChainRule]:
        return list(self._rules)

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _on_escalated(self, payload: Any) -> None:
        self.load()
        incident_id = getattr(payload, "incident_id", None)
        stage_id = getattr(payload, "stage_id", None)
        if incident_id is None or stage_id is None:
            return
        for rule in self._rules:
            if rule.trigger.on_stage_id != stage_id:
                continue
            self._maybe_queue(rule, incident_id)

    def _on_unit_status(self, payload: Any) -> None:
        self.load()
        current = getattr(payload, "current", None)
        unit_id = getattr(payload, "unit_id", None)
        if current is None or unit_id is None:
            return
        try:
            unit = self.units.get(unit_id)
        except UnitError:
            return
        incident_id = unit.current_incident
        if incident_id is None:
            return
        for rule in self._rules:
            trig = rule.trigger.on_unit_status
            if trig is None or UnitStatus(trig) != current:
                continue
            self._maybe_queue(rule, incident_id)

    def _on_spawn(self, payload: Any) -> None:
        if not isinstance(payload, dict):
            return
        call_id = payload.get("call_id")
        lat = payload.get("lat")
        lon = payload.get("lon")
        source_id = payload.get("source_incident_id", "")
        rule_id = payload.get("rule_id", "")
        if not call_id or lat is None or lon is None:
            return
        try:
            incident = self.calls.start_call(
                str(call_id), LatLon(lat=float(lat), lon=float(lon))
            )
        except Exception as err:
            _log.warning(
                "chain_spawn_failed",
                rule_id=rule_id,
                call_id=call_id,
                error=str(err),
            )
            return
        self._spawned += 1
        self.event_bus.publish(
            TOPIC_CHAIN_SPAWNED,
            {
                "rule_id": rule_id,
                "source_incident_id": source_id,
                "spawned_incident_id": incident.incident_id,
                "call_id": call_id,
            },
        )
        _log.info(
            "chain_spawned",
            rule_id=rule_id,
            source=source_id,
            spawned=incident.incident_id,
            call_id=call_id,
        )

    # ------------------------------------------------------------------
    # Rule evaluation
    # ------------------------------------------------------------------

    def _maybe_queue(self, rule: ChainRule, incident_id: str) -> None:
        key = (rule.rule_id, incident_id)
        if key in self._fired_rules:
            return
        try:
            incident = self.incidents.get(incident_id)
        except IncidentError:
            return
        if not self._matches_source(rule, incident):
            return
        if rule.probability < 1.0 and not self.rng.roll(rule.probability):
            return

        target_location = _offset_latlon(
            incident.location,
            rule.offset.offset_bearing_deg,
            rule.offset.offset_m,
        )
        payload = {
            "rule_id": rule.rule_id,
            "source_incident_id": incident_id,
            "call_id": rule.target_call_id,
            "lat": target_location.lat,
            "lon": target_location.lon,
        }
        if rule.offset.delay_s > 0:
            self.scheduler.schedule(
                TOPIC_CHAIN_SPAWN_REQUESTED,
                payload,
                in_s=rule.offset.delay_s,
                tag=f"chain:{rule.rule_id}",
            )
        else:
            self.event_bus.publish(TOPIC_CHAIN_SPAWN_REQUESTED, payload)
        self._fired_rules.add(key)

    def _matches_source(self, rule: ChainRule, incident: Any) -> bool:
        trig = rule.trigger
        if trig.require_source_tags:
            # Look up the source call's tags; a generated incident without a
            # call reference fails the tag gate rather than matching noisily.
            call_id = incident.call_id
            if call_id is None:
                return False
            try:
                call = self.calls.get_call(call_id)
            except Exception:
                return False
            if not all(t in call.tags for t in trig.require_source_tags):
                return False
        if trig.require_gathered_info:
            for k, v in trig.require_gathered_info.items():
                if str(incident.gathered_info.get(k)) != str(v):
                    return False
        return True
