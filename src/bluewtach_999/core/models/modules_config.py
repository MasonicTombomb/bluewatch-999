"""Optional-module configuration (Phase 13).

Lives in ``data/config/modules.yaml``. Opt-in flags for the
coastguard and mountain-rescue modules (and future ones) keep the
core York build from loading their datasets by default.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class OptionalModulesConfig(BaseModel):
    coastguard: bool = Field(default=False)
    mountain_rescue: bool = Field(default=False)
