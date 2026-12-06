"""AttendanceService — predetermined attendance plans (Phase 17).

Loads attendance-card catalogues and evaluates live card progress
against the units assigned to an incident. Independent of
``DispatchService`` so tests can exercise it without a routing engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ...app.config_manager import ConfigError, ConfigManager
from ...app.logging_manager import get_logger
from ...core.enums import Priority, Service, UnitStatus
from ...core.models import (
    AttendanceCard,
    AttendanceCardCatalogue,
    AttendanceCardSlot,
    Unit,
)

if TYPE_CHECKING:
    from ..incidents.service import IncidentService
    from ..vehicles.units import UnitService

_log = get_logger(__name__)

# Statuses that count as "committed to" an incident for card-progress
# bookkeeping. Pre-ON_SCENE statuses satisfy slot assignment; equipment
# clearing only accepts on-scene and later.
_COMMITTED_STATUSES = frozenset(
    {
        UnitStatus.ASSIGNED,
        UnitStatus.MOBILISING,
        UnitStatus.EN_ROUTE,
        UnitStatus.ON_SCENE,
        UnitStatus.TREATING,
        UnitStatus.PACKAGED,
        UnitStatus.EN_ROUTE_HOSPITAL,
    }
)

_ON_SCENE_STATUSES = frozenset(
    {
        UnitStatus.ON_SCENE,
        UnitStatus.TREATING,
        UnitStatus.PACKAGED,
    }
)


@dataclass
class SlotProgress:
    """Live fulfilment of one card slot."""

    category: str
    required: int
    assigned_unit_ids: list[str] = field(default_factory=list)
    on_scene_unit_ids: list[str] = field(default_factory=list)
    mandatory: bool = True

    @property
    def assigned(self) -> int:
        return len(self.assigned_unit_ids)

    @property
    def on_scene(self) -> int:
        return len(self.on_scene_unit_ids)

    @property
    def fulfilled(self) -> bool:
        return self.on_scene >= self.required


@dataclass
class AttendanceProgress:
    """Overall fulfilment snapshot for one incident's card."""

    incident_id: str
    card_id: str
    slots: list[SlotProgress]
    missing_equipment: list[str]

    @property
    def all_assigned(self) -> bool:
        return all(sp.assigned >= sp.required for sp in self.slots if sp.mandatory)

    @property
    def all_on_scene(self) -> bool:
        return all(sp.on_scene >= sp.required for sp in self.slots if sp.mandatory)

    @property
    def clear(self) -> bool:
        return self.all_on_scene and not self.missing_equipment


class AttendanceService:
    """Catalogue loader + card-progress evaluator."""

    def __init__(
        self,
        config: ConfigManager | None,
        units: UnitService,
        incidents: IncidentService,
    ) -> None:
        self.config = config
        self.units = units
        self.incidents = incidents
        self._cards: dict[str, AttendanceCard] = {}
        self._by_code: dict[tuple[Service, str, Priority], AttendanceCard] = {}
        self._loaded = False

    # ------------------------------------------------------------------
    # Catalogue
    # ------------------------------------------------------------------

    def load(self) -> None:
        if self._loaded or self.config is None:
            self._loaded = True
            return
        try:
            cats = self.config.load_all(
                "attendance_cards", AttendanceCardCatalogue
            )
        except ConfigError as err:
            _log.warning("attendance_cards_load_failed", error=str(err))
            self._loaded = True
            return
        for cat in cats:
            for card in cat.cards:
                self._cards[card.card_id] = card
                self._by_code[(card.service, card.code, card.priority)] = card
        self._loaded = True
        _log.info("attendance_cards_loaded", count=len(self._cards))

    def all_cards(self) -> list[AttendanceCard]:
        self.load()
        return list(self._cards.values())

    def get(self, card_id: str) -> AttendanceCard | None:
        self.load()
        return self._cards.get(card_id)

    def for_code(
        self, service: Service, code: str, priority: Priority
    ) -> AttendanceCard | None:
        self.load()
        return self._by_code.get((service, code, priority))

    # ------------------------------------------------------------------
    # Progress
    # ------------------------------------------------------------------

    def progress(self, incident_id: str) -> AttendanceProgress | None:
        incident = self.incidents.get(incident_id)
        if not incident.attendance_card_id:
            return None
        card = self.get(incident.attendance_card_id)
        if card is None:
            return None

        assigned_units: list[Unit] = []
        for uid in incident.assigned_units:
            try:
                assigned_units.append(self.units.get(uid))
            except Exception:
                continue
        committed = [
            u for u in assigned_units if u.status in _COMMITTED_STATUSES
        ]
        on_scene = [u for u in assigned_units if u.status in _ON_SCENE_STATUSES]

        slots = [self._slot_progress(s, committed, on_scene) for s in card.slots]
        missing = self._missing_equipment(incident.required_equipment, on_scene)
        return AttendanceProgress(
            incident_id=incident_id,
            card_id=card.card_id,
            slots=slots,
            missing_equipment=sorted(missing),
        )

    def _slot_progress(
        self,
        slot: AttendanceCardSlot,
        committed: list[Unit],
        on_scene: list[Unit],
    ) -> SlotProgress:
        accepted = {slot.category, *slot.substitutions}
        assigned_ids = [
            u.unit_id for u in committed if u.vehicle_profile.category in accepted
        ]
        on_scene_ids = [
            u.unit_id for u in on_scene if u.vehicle_profile.category in accepted
        ]
        return SlotProgress(
            category=slot.category,
            required=slot.count,
            assigned_unit_ids=assigned_ids[: slot.count],
            on_scene_unit_ids=on_scene_ids[: slot.count],
            mandatory=slot.mandatory,
        )

    @staticmethod
    def _missing_equipment(required: list[str], on_scene: list[Unit]) -> set[str]:
        carried: set[str] = set()
        for u in on_scene:
            for it in u.vehicle_profile.equipment:
                carried.add(it.item)
        return {item for item in required if item not in carried}
