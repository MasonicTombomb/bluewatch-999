"""Phase 17 — attendance-card catalogue validation.

Every shipped card must reference a vehicle category present in the
fleet YAML, and every ``required_equipment`` id must resolve to an
entry in the shared equipment catalogue.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.core.models import (
    AttendanceCardCatalogue,
    EquipmentCatalogue,
    VehicleProfile,
)


def _data_root() -> Path:
    return Path(__file__).resolve().parents[1] / "data"


@pytest.fixture(scope="module")
def equipment_ids() -> set[str]:
    cm = ConfigManager(roots=[_data_root()])
    cats = cm.load_all("equipment", EquipmentCatalogue)
    assert cats, "no equipment catalogue shipped"
    out: set[str] = set()
    for cat in cats:
        out.update(cat.ids())
    return out


@pytest.fixture(scope="module")
def vehicle_categories() -> set[str]:
    cm = ConfigManager(roots=[_data_root()])
    profiles = cm.load_all("vehicles", VehicleProfile)
    assert profiles, "no vehicle profiles shipped"
    return {p.category for p in profiles}


@pytest.fixture(scope="module")
def all_cards() -> list[AttendanceCardCatalogue]:
    cm = ConfigManager(roots=[_data_root()])
    return cm.load_all("attendance_cards", AttendanceCardCatalogue)


def test_catalogues_loaded(all_cards: list[AttendanceCardCatalogue]) -> None:
    assert all_cards, "no attendance cards shipped"
    total = sum(len(c.cards) for c in all_cards)
    assert total >= 3


def test_every_slot_references_known_category(
    all_cards: list[AttendanceCardCatalogue],
    vehicle_categories: set[str],
) -> None:
    for cat in all_cards:
        for card in cat.cards:
            for slot in card.slots:
                assert slot.category in vehicle_categories, (
                    f"{card.card_id} slot references unknown category "
                    f"{slot.category!r}"
                )
                for sub in slot.substitutions:
                    assert sub in vehicle_categories, (
                        f"{card.card_id} substitution {sub!r} not a vehicle category"
                    )


def test_every_required_equipment_in_catalogue(
    all_cards: list[AttendanceCardCatalogue],
    equipment_ids: set[str],
) -> None:
    for cat in all_cards:
        for card in cat.cards:
            for slot in card.slots:
                for eq in slot.required_equipment:
                    assert eq in equipment_ids, (
                        f"{card.card_id} required_equipment {eq!r} not in "
                        "equipment catalogue"
                    )


def test_card_ids_unique_globally(
    all_cards: list[AttendanceCardCatalogue],
) -> None:
    seen: set[str] = set()
    for cat in all_cards:
        for card in cat.cards:
            assert card.card_id not in seen, f"Duplicate card_id {card.card_id}"
            seen.add(card.card_id)
