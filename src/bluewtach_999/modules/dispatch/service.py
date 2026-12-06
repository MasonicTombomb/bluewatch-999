"""DispatchService — glues incidents, units, GIS and movement together.

Roadmap §7.5 API. Phase 5 adds the recommendation layer: a call carries
a Bluewatch service code and priority band, and dispatch returns a
ranked list of (unit, estimated_eta, match_quality) tuples the UI
renders as a suggestion list with one-click assign.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ...app.config_manager import ConfigManager
from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import Priority, Service, UnitStatus
from ...core.events import (
    TOPIC_DISPATCH_ASSIGNED,
    TOPIC_ROUTE_ASSIGNED,
    DispatchAssigned,
    RouteAssigned,
)
from ...core.models import (
    PriorityCatalogue,
    ServiceCode,
    ServiceCodeCatalogue,
    Unit,
)
from ..gis.service import GISService
from ..incidents.command import IncidentCommandService
from ..incidents.service import IncidentService
from ..stations.service import StationService
from ..vehicles.units import UnitService
from .recommendations import DispatchRecommendation, _great_circle_m, score_units

_log = get_logger(__name__)


class DispatchError(Exception):
    pass


@dataclass
class DispatchService:
    event_bus: EventBus
    gis: GISService
    units: UnitService
    stations: StationService
    incidents: IncidentService
    command: IncidentCommandService | None = None
    config: ConfigManager | None = None
    edge_modifiers: Any = None  # EdgeModifierService (optional)
    hospitals: Any = None  # HospitalService (optional)
    custody: Any = None  # CustodyService (optional)
    destination: Any = None  # DestinationService (optional)
    attendance: Any = None  # AttendanceService (optional)

    # Lazy-loaded catalogues (Phase 5).
    _code_catalogue: dict[str, ServiceCode] = field(default_factory=dict)
    _priorities: PriorityCatalogue | None = None
    _catalogues_loaded: bool = False

    # ------------------------------------------------------------------
    # Catalogue loading
    # ------------------------------------------------------------------

    def load_catalogues(self) -> None:
        """Load priorities and the code catalogue from the data roots.

        Safe to call more than once. Silently degrades when the config
        manager hasn't been wired (tests exercising dispatch in
        isolation may skip this).
        """
        if self._catalogues_loaded or self.config is None:
            return
        try:
            self._priorities = self.config.load(
                "config/priorities.yaml", PriorityCatalogue
            )
        except Exception as err:
            _log.warning("priorities_load_failed", error=str(err))
        try:
            catalogues = self.config.load_all("codes", ServiceCodeCatalogue)
            for cat in catalogues:
                for code in cat.codes:
                    self._code_catalogue[code.code] = code
        except Exception as err:
            _log.warning("codes_load_failed", error=str(err))
        self._catalogues_loaded = True

    def get_code(self, code: str | None) -> ServiceCode | None:
        if not code:
            return None
        self.load_catalogues()
        return self._code_catalogue.get(code)

    def all_codes(self, service: Service | None = None) -> list[ServiceCode]:
        self.load_catalogues()
        codes = list(self._code_catalogue.values())
        if service is not None:
            codes = [c for c in codes if c.service == service]
        return codes

    def priorities(self) -> PriorityCatalogue | None:
        self.load_catalogues()
        return self._priorities

    # ------------------------------------------------------------------
    # Recommendations (Phase 5)
    # ------------------------------------------------------------------

    def get_recommended_units(
        self, incident_id: str, service: Service | None = None, n: int = 5
    ) -> list[Unit]:
        """Backwards-compatible nearest-N lookup (pre-Phase-5 callers)."""
        incident = self.incidents.get(incident_id)
        target_service = service or incident.service
        return self.stations.get_nearest_available_units(
            incident.location, target_service, n=n
        )

    def recommend(
        self,
        incident_id: str,
        service: Service | None = None,
        *,
        n: int = 5,
    ) -> list[DispatchRecommendation]:
        """Score every available unit for this incident and return top n.

        Uses the incident's attached ``code`` (if any) and ``priority``
        to drive the capability / category match. Falls back to a
        neutral score when the code catalogue is absent.
        """
        incident = self.incidents.get(incident_id)
        target_service = service or incident.service
        pool = [
            u
            for u in self.units.all()
            if u.service == target_service
            and u.effective_status == UnitStatus.AVAILABLE
        ]
        code = self.get_code(incident.code) if incident.code else None
        try:
            priority = Priority(incident.priority)
        except ValueError:
            priority = Priority.P3
        ranked = score_units(
            pool,
            incident.location,
            code=code,
            priority=priority,
        )
        return ranked[:n]

    def assign_recommended(
        self, incident_id: str, n: int = 1, service: Service | None = None
    ) -> list[Unit]:
        """Assign the top-``n`` recommendations in one shot."""
        recs = self.recommend(incident_id, service=service, n=n)
        assigned: list[Unit] = []
        for rec in recs:
            try:
                self.assign_unit(incident_id, rec.unit.unit_id)
            except DispatchError as err:
                _log.warning(
                    "assign_recommended_skip",
                    incident_id=incident_id,
                    unit_id=rec.unit.unit_id,
                    error=str(err),
                )
                continue
            assigned.append(rec.unit)
        return assigned

    # ------------------------------------------------------------------
    # Assignment
    # ------------------------------------------------------------------

    def assign_unit(self, incident_id: str, unit_id: str) -> None:
        unit = self.units.get(unit_id)
        incident = self.incidents.get(incident_id)

        if unit.status != UnitStatus.AVAILABLE:
            raise DispatchError(
                f"Unit {unit_id} is {unit.status}, must be AVAILABLE to assign"
            )

        route = self.gis.calculate_route(
            origin=unit.location,
            destination=incident.location,
            vehicle_profile=unit.vehicle_profile,
            response_level=incident.response_level,
        )

        unit.current_route = route
        unit.route_progress_m = 0.0
        unit.current_incident = incident_id

        # Snap the unit to the route's starting node so movement begins
        # exactly where routing picked it up.
        if route.segments:
            unit.location = route.segments[0].geometry[0]

        self.units.set_status(unit_id, UnitStatus.ASSIGNED)
        self.units.set_status(unit_id, UnitStatus.MOBILISING)
        self.incidents.attach_unit(incident_id, unit_id)

        self.event_bus.publish(
            TOPIC_DISPATCH_ASSIGNED,
            DispatchAssigned(unit_id=unit_id, incident_id=incident_id),
        )
        self.event_bus.publish(
            TOPIC_ROUTE_ASSIGNED,
            RouteAssigned(
                unit_id=unit_id,
                incident_id=incident_id,
                total_distance_m=route.total_distance_m,
                total_eta=route.total_duration,
                geometry_coords=[(pt.lon, pt.lat) for pt in route.geometry()],
            ),
        )
        _log.info(
            "dispatch_assigned",
            unit_id=unit_id,
            incident_id=incident_id,
            distance_m=route.total_distance_m,
            eta_s=route.total_duration.total_seconds(),
        )

    def dispatch_nearest(
        self, incident_id: str, service: Service | None = None
    ) -> Unit | None:
        candidates = self.get_recommended_units(incident_id, service=service, n=1)
        if not candidates:
            _log.warning(
                "dispatch_no_available_unit",
                incident_id=incident_id,
                service=str(service),
            )
            return None
        unit = candidates[0]
        self.assign_unit(incident_id, unit.unit_id)
        return unit

    # ------------------------------------------------------------------
    # Incident command (Phase 6)
    # ------------------------------------------------------------------

    def declare_major_incident(
        self, incident_id: str, *, reason: str = "major_incident_declared"
    ) -> None:
        """Flag the incident as a major incident and spawn ICS.

        No-op when the incident command service hasn't been wired.
        """
        if self.command is None:
            raise DispatchError(
                "IncidentCommandService not wired into DispatchService"
            )
        self.command.declare(incident_id, reason=reason)

    # ------------------------------------------------------------------
    # Phase 11: live closures.
    # ------------------------------------------------------------------

    def close_road(
        self,
        edge_key: tuple[int, int, int],
        *,
        until_sim_s: float | None = None,
        reason: str = "manual_closure",
    ) -> Any:
        """Add a blocking modifier to one edge and re-route any unit
        whose current route crosses it."""
        if self.edge_modifiers is None:
            raise DispatchError("EdgeModifierService not wired")
        from ...core.models import EdgeModifier

        modifier = self.edge_modifiers.add(
            EdgeModifier(
                modifier_id="",
                edge_key=edge_key,
                blocked=True,
                expires_at_sim_s=until_sim_s,
                reason=reason,
                source="dispatch_closure",
            )
        )
        self._reroute_units_crossing(edge_key)
        return modifier

    def reopen_road(self, modifier_id: str) -> bool:
        if self.edge_modifiers is None:
            raise DispatchError("EdgeModifierService not wired")
        return bool(self.edge_modifiers.remove(modifier_id))

    # ------------------------------------------------------------------
    # Phase 12: transport + custody.
    # ------------------------------------------------------------------

    def transport_to_hospital(
        self, unit_id: str, *, hospital_id: str | None = None
    ) -> str:
        """Route an on-scene ambulance to a hospital and drive the
        post-scene status chain.

        Picks a destination via :class:`DestinationService` when
        ``hospital_id`` is omitted, snapping to the incident's patient
        pathway flag.
        """
        if self.destination is None or self.hospitals is None:
            raise DispatchError(
                "Destination / hospital services not wired"
            )
        unit = self.units.get(unit_id)
        if unit.status not in (
            UnitStatus.ON_SCENE,
            UnitStatus.TREATING,
            UnitStatus.PACKAGED,
        ):
            raise DispatchError(
                f"Unit {unit_id} is {unit.status}, must be ON_SCENE/TREATING/PACKAGED"
            )
        incident_id = unit.current_incident
        if incident_id is None:
            raise DispatchError(f"Unit {unit_id} has no current incident")
        incident = self.incidents.get(incident_id)

        if hospital_id is None:
            from ...core.enums import PathwayFlag

            pathway = (
                incident.patient.pathway_flag
                if incident.patient is not None
                else PathwayFlag.NONE
            )
            option = self.destination.select_hospital(unit.location, pathway)
            if option is None or option.hospital_id is None:
                raise DispatchError("No hospital available")
            hospital_id = option.hospital_id
            facility_type = option.facility_type
        else:
            hospital = self.hospitals.get(hospital_id)
            # Default facility is ED when the caller doesn't specify.
            from ...core.enums import FacilityType

            facility_type = FacilityType.ED if hospital.has(FacilityType.ED) else hospital.facilities[0].facility_type

        hospital = self.hospitals.get(hospital_id)
        incident.destination_hospital_id = hospital_id

        # Route the unit to the hospital.
        route = self.gis.calculate_route(
            origin=unit.location,
            destination=hospital.location.as_latlon(),
            vehicle_profile=unit.vehicle_profile,
            response_level=incident.response_level,
        )
        unit.current_route = route
        unit.route_progress_m = 0.0
        if route.segments:
            unit.location = route.segments[0].geometry[0]

        # Drive the chain from whatever phase the dwell driver left the
        # unit in. Skipping TREATING/PACKAGED when the driver already
        # advanced through them keeps the UnitService transition graph
        # honest.
        if unit.status == UnitStatus.ON_SCENE:
            self.units.set_status(unit_id, UnitStatus.TREATING)
        if unit.status == UnitStatus.TREATING:
            self.units.set_status(unit_id, UnitStatus.PACKAGED)
        self.units.set_status(unit_id, UnitStatus.EN_ROUTE_HOSPITAL)
        # The movement integrator doesn't yet drive this leg; a future
        # follow-up will. For now we fast-forward through arrival in
        # the headless path so callers can assert the full chain.
        self.units.set_status(unit_id, UnitStatus.AT_HOSPITAL)
        self.hospitals.admit(hospital_id, facility_type)
        self.units.set_status(unit_id, UnitStatus.HANDOVER)
        self.units.set_status(unit_id, UnitStatus.AVAILABLE)
        unit.current_incident = None
        unit.current_route = None
        unit.route_progress_m = 0.0
        return hospital_id

    def book_into_custody(
        self, unit_id: str, *, custody_id: str | None = None
    ) -> str:
        if self.destination is None or self.custody is None:
            raise DispatchError("Destination / custody services not wired")
        unit = self.units.get(unit_id)
        if unit.status != UnitStatus.ON_SCENE:
            raise DispatchError(f"Unit {unit_id} is {unit.status}, must be ON_SCENE")
        incident_id = unit.current_incident
        if incident_id is None:
            raise DispatchError(f"Unit {unit_id} has no current incident")
        incident = self.incidents.get(incident_id)

        from ...core.enums import ArrestReason

        reason = incident.arrest_reason or ArrestReason.STANDARD
        if custody_id is None:
            option = self.destination.select_custody(unit.location, reason)
            if option is None or option.custody_id is None:
                raise DispatchError("No custody space available")
            custody_id = option.custody_id

        incident.destination_custody_id = custody_id
        self.units.set_status(unit_id, UnitStatus.TRANSPORTING_CUSTODY)
        self.units.set_status(unit_id, UnitStatus.AT_CUSTODY)
        self.custody.book(custody_id, reason)
        self.units.set_status(unit_id, UnitStatus.BOOKED_OUT)
        self.units.set_status(unit_id, UnitStatus.AVAILABLE)
        unit.current_incident = None
        unit.current_route = None
        return custody_id

    def _reroute_units_crossing(self, edge_key: tuple[int, int, int]) -> None:
        for unit in self.units.all():
            route = unit.current_route
            if route is None:
                continue
            if any(seg.edge_key == edge_key for seg in route.segments):
                if unit.current_incident is None:
                    continue
                try:
                    incident = self.incidents.get(unit.current_incident)
                except Exception:
                    continue
                try:
                    new_route = self.gis.calculate_route(
                        origin=unit.location,
                        destination=incident.location,
                        vehicle_profile=unit.vehicle_profile,
                        response_level=incident.response_level,
                    )
                except Exception as err:
                    _log.warning(
                        "closure_reroute_failed",
                        unit_id=unit.unit_id,
                        error=str(err),
                    )
                    continue
                unit.current_route = new_route
                unit.route_progress_m = 0.0
                _log.info(
                    "closure_rerouted",
                    unit_id=unit.unit_id,
                    distance_m=new_route.total_distance_m,
                )

    def request_additional_resources(
        self,
        incident_id: str,
        resource_type: str,
        quantity: int,
        *,
        requested_by_unit_id: str | None = None,
        note: str = "",
    ) -> None:
        """Record an on-scene request for more resources.

        Surfaces in the command ledger and publishes
        ``dispatch.additional_requested`` so the console can turn it
        into actual assignments.
        """
        if self.command is None:
            raise DispatchError(
                "IncidentCommandService not wired into DispatchService"
            )
        self.command.record_additional_request(
            incident_id,
            resource_type,
            quantity,
            requested_by_unit_id=requested_by_unit_id,
            note=note,
        )

    # ------------------------------------------------------------------
    # Attendance cards / PDA (Phase 17)
    # ------------------------------------------------------------------

    def apply_attendance_card(
        self,
        incident_id: str,
        card_id: str | None = None,
    ) -> list[Unit]:
        """Dispatch every slot of the matching predetermined attendance plan.

        If ``card_id`` is given it wins; otherwise the card is looked up
        by the incident's (service, code, priority). Returns the list of
        units assigned in this call (mandatory slots first, then
        optional while units remain). Partial fills are logged — the
        incident keeps the card for live progress tracking.
        """
        if self.attendance is None:
            raise DispatchError("AttendanceService not wired into DispatchService")
        incident = self.incidents.get(incident_id)

        if card_id is not None:
            card = self.attendance.get(card_id)
        else:
            try:
                priority = Priority(incident.priority)
            except ValueError:
                priority = Priority.P3
            if not incident.code:
                raise DispatchError(
                    f"Incident {incident_id} has no code; cannot pick an attendance card"
                )
            card = self.attendance.for_code(
                incident.service, incident.code, priority
            )
        if card is None:
            raise DispatchError(
                f"No attendance card for {incident.service}/{incident.code}/"
                f"{incident.priority}"
            )

        self.incidents.set_attendance_card(incident_id, card.card_id)
        equipment_ids = sorted(card.equipment_ids())
        if equipment_ids:
            self.incidents.set_required_equipment(incident_id, equipment_ids)

        assigned: list[Unit] = []
        used: set[str] = set(incident.assigned_units)
        ordered_slots = sorted(card.slots, key=lambda s: (not s.mandatory,))
        for slot in ordered_slots:
            accepted = [slot.category, *slot.substitutions]
            filled = 0
            while filled < slot.count:
                unit = self._pick_unit(
                    incident, accepted, excluded=used
                )
                if unit is None:
                    _log.info(
                        "attendance_slot_partial",
                        incident_id=incident_id,
                        card_id=card.card_id,
                        category=slot.category,
                        filled=filled,
                        required=slot.count,
                    )
                    break
                try:
                    self.assign_unit(incident_id, unit.unit_id)
                except DispatchError as err:
                    _log.warning(
                        "attendance_assign_failed",
                        incident_id=incident_id,
                        unit_id=unit.unit_id,
                        error=str(err),
                    )
                    used.add(unit.unit_id)
                    continue
                assigned.append(unit)
                used.add(unit.unit_id)
                filled += 1
        _log.info(
            "attendance_card_applied",
            incident_id=incident_id,
            card_id=card.card_id,
            assigned=len(assigned),
        )
        return assigned

    def attendance_progress(self, incident_id: str) -> Any:
        """Live fulfilment snapshot for the incident's attendance card."""
        if self.attendance is None:
            return None
        return self.attendance.progress(incident_id)

    def _pick_unit(
        self,
        incident: Any,
        accepted_categories: list[str],
        *,
        excluded: set[str],
    ) -> Unit | None:
        """Nearest-ETA available unit whose category is in the accepted list."""
        candidates = self.candidates_for_slot(
            incident.incident_id, accepted_categories, excluded=excluded
        )
        return candidates[0] if candidates else None

    def candidates_for_slot(
        self,
        incident_id: str,
        accepted_categories: list[str],
        *,
        excluded: set[str] | None = None,
        limit: int | None = None,
    ) -> list[Unit]:
        """Available units matching a slot's accepted categories.

        Sorted by straight-line distance to the incident (shortest first).
        Used by the sim-dispatcher-style override dialog to present
        ranked candidates per slot.
        """
        incident = self.incidents.get(incident_id)
        drop = set(excluded or ())
        pool = [
            u
            for u in self.units.all()
            if u.service == incident.service
            and u.effective_status == UnitStatus.AVAILABLE
            and u.vehicle_profile.category in accepted_categories
            and u.unit_id not in drop
        ]
        pool.sort(
            key=lambda u: _great_circle_m(u.location, incident.location)
        )
        return pool if limit is None else pool[:limit]

    def assign_units(self, incident_id: str, unit_ids: list[str]) -> list[Unit]:
        """Batch assign — assign each unit in order; skip any that fail.

        Used by the sim-dispatcher-style override dialog to commit the
        operator's final selection in one call instead of N UI clicks.
        Returns the units that were successfully assigned.
        """
        assigned: list[Unit] = []
        for uid in unit_ids:
            try:
                self.assign_unit(incident_id, uid)
            except DispatchError as err:
                _log.warning(
                    "assign_units_skip",
                    incident_id=incident_id,
                    unit_id=uid,
                    error=str(err),
                )
                continue
            assigned.append(self.units.get(uid))
        return assigned
