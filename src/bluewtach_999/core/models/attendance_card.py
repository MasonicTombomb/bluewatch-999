"""Attendance-card (predetermined attendance / PDA) schema (Phase 17).

A card maps one Bluewatch service code at a given priority to a list of
vehicle-category slots that dispatch should fill in one click. Each slot
may name substitutions and the equipment that a filling unit should
carry so mission-clearing checks have a typed input.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from ..enums import Priority, Service


class AttendanceCardSlot(BaseModel):
    """One required slot in a card: a vehicle category + count."""

    category: str
    count: int = Field(default=1, ge=1)
    substitutions: list[str] = Field(default_factory=list)
    required_equipment: list[str] = Field(default_factory=list)
    mandatory: bool = True


class AttendanceCard(BaseModel):
    """A predetermined attendance plan for one (code, priority) pair."""

    card_id: str
    service: Service
    code: str
    priority: Priority
    display_name: str | None = None
    description: str | None = None
    slots: list[AttendanceCardSlot] = Field(min_length=1)
    officer_required: bool = False

    def categories(self) -> set[str]:
        out: set[str] = set()
        for s in self.slots:
            out.add(s.category)
            out.update(s.substitutions)
        return out

    def equipment_ids(self) -> set[str]:
        return {eq for s in self.slots for eq in s.required_equipment}


class AttendanceCardCatalogue(BaseModel):
    """Top-level document for ``data/attendance_cards/<service>/*.yaml``."""

    service: Service
    cards: list[AttendanceCard] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> AttendanceCardCatalogue:
        seen: set[str] = set()
        for c in self.cards:
            if c.card_id in seen:
                raise ValueError(f"Duplicate card_id {c.card_id!r}")
            seen.add(c.card_id)
            if c.service != self.service:
                raise ValueError(
                    f"Card {c.card_id} service {c.service} != catalogue {self.service}"
                )
        return self
