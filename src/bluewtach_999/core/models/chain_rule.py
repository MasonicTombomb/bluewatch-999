"""Incident chain rules (Phase 18).

A ``ChainRule`` says: when the *source* incident reaches a certain
condition (an escalation stage, or an assigned unit hitting a given
status), spawn a *target* call at an offset from the source's location
after an optional delay, with a probability.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from ..enums import UnitStatus


class ChainTrigger(BaseModel):
    """What fires the chain. Exactly one of the trigger fields is set."""

    on_stage_id: str | None = None
    on_unit_status: UnitStatus | None = None
    require_source_tags: list[str] = Field(default_factory=list)
    require_gathered_info: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _one_trigger(self) -> ChainTrigger:
        if (self.on_stage_id is None) == (self.on_unit_status is None):
            raise ValueError(
                "ChainTrigger needs exactly one of on_stage_id or on_unit_status"
            )
        return self


class ChainOffset(BaseModel):
    """Spatial + temporal offset for the spawned incident."""

    delay_s: float = Field(default=0.0, ge=0.0)
    offset_m: float = Field(default=0.0, ge=0.0)
    offset_bearing_deg: float = Field(default=0.0, ge=0.0, lt=360.0)


class ChainRule(BaseModel):
    """One rule mapping a source event to a spawned target call."""

    rule_id: str
    trigger: ChainTrigger
    target_call_id: str
    offset: ChainOffset = Field(default_factory=ChainOffset)
    probability: float = Field(default=1.0, ge=0.0, le=1.0)
    note: str | None = None


class ChainCatalogue(BaseModel):
    """Top-level document for ``data/chains/<name>.yaml``."""

    rules: list[ChainRule] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> ChainCatalogue:
        seen: set[str] = set()
        for r in self.rules:
            if r.rule_id in seen:
                raise ValueError(f"Duplicate chain rule_id {r.rule_id!r}")
            seen.add(r.rule_id)
        return self
