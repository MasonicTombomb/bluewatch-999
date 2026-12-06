"""Equipment catalogue schema (Phase 17).

Canonical definitions for the typed equipment ids referenced by vehicle
``equipment`` lists and attendance-card ``required_equipment`` lists.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from ..enums import Service


class EquipmentCatalogueItem(BaseModel):
    """One entry in the shared equipment catalogue."""

    item: str
    display_name: str
    category: str
    services: list[Service] = Field(default_factory=list)
    description: str | None = None


class EquipmentCatalogue(BaseModel):
    """Top-level document for ``data/equipment/*.yaml``."""

    items: list[EquipmentCatalogueItem] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> EquipmentCatalogue:
        seen: set[str] = set()
        for it in self.items:
            if it.item in seen:
                raise ValueError(f"Duplicate equipment id {it.item!r}")
            seen.add(it.item)
        return self

    def ids(self) -> set[str]:
        return {it.item for it in self.items}
