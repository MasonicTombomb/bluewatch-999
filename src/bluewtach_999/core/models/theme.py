"""Theme catalogue schema (roadmap §13, Phase 10).

Each theme YAML in ``data/config/themes/<name>.yaml`` defines the full
palette the UI consumes: base surfaces, text ramp, accent, status /
priority / service colour maps, and the font stack. The
``ThemeManager`` picks one and rebuilds the global stylesheet.

A theme is a *flat* palette — no inheritance between themes — so a
single YAML file is enough to read and reason about one.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from ..enums import Priority, Service, UnitStatus

# Required palette keys. Any theme missing one of these fails to load.
REQUIRED_SURFACE_KEYS: tuple[str, ...] = (
    "base",
    "panel",
    "panel_alt",
    "border",
)
REQUIRED_TEXT_KEYS: tuple[str, ...] = ("primary", "muted", "subtle")


class SurfacePalette(BaseModel):
    """Background / border tones."""

    base: str
    panel: str
    panel_alt: str
    border: str


class TextPalette(BaseModel):
    """Text-ramp tones, from loudest to subtlest."""

    primary: str
    muted: str
    subtle: str


class StatusPalette(BaseModel):
    """Status indicator colours (mapped by UnitStatus)."""

    ok: str
    warn: str
    active: str
    scene: str
    muted: str


class PriorityPalette(BaseModel):
    p1: str
    p2: str
    p3: str
    p4: str
    p5: str


class ServicePalette(BaseModel):
    police: str
    fire_rescue: str
    ambulance: str


class Theme(BaseModel):
    """One UI theme."""

    theme_id: str = Field(min_length=1)
    display_name: str = Field(min_length=1)
    description: str | None = None
    kind: str = Field(
        default="dark",
        description="Hint — 'dark', 'light', 'high_contrast', 'monochrome'.",
    )
    font_family: str = (
        "-apple-system, 'SF Pro Text', 'Segoe UI', sans-serif"
    )
    monospace_family: str = "'SF Mono', 'Menlo', monospace"
    base_font_size_pt: float = Field(default=12.0, gt=0)
    surface: SurfacePalette
    text: TextPalette
    accent: str
    status: StatusPalette
    priority: PriorityPalette
    service: ServicePalette

    @model_validator(mode="after")
    def _cross_check(self) -> Theme:
        if not self.accent.startswith("#"):
            raise ValueError("accent must be a hex colour string")
        return self

    # Convenience lookups used by the stylesheet builder.
    def status_for(self, status: UnitStatus) -> str:
        return {
            UnitStatus.AVAILABLE: self.status.ok,
            UnitStatus.ASSIGNED: self.status.warn,
            UnitStatus.MOBILISING: self.status.warn,
            UnitStatus.EN_ROUTE: self.status.active,
            UnitStatus.ON_SCENE: self.status.scene,
            UnitStatus.AT_HOSPITAL: self.status.active,
            UnitStatus.RETURNING: self.status.muted,
            UnitStatus.REFUELLING: self.status.muted,
            UnitStatus.UNAVAILABLE: self.status.muted,
            UnitStatus.OUT_OF_SERVICE: self.status.muted,
        }.get(status, self.text.muted)

    def priority_for(self, priority: str | Priority) -> str:
        key = str(priority).lower()
        return {
            "p1": self.priority.p1,
            "p2": self.priority.p2,
            "p3": self.priority.p3,
            "p4": self.priority.p4,
            "p5": self.priority.p5,
        }.get(key, self.text.muted)

    def service_for(self, service: Service) -> str:
        return {
            Service.POLICE: self.service.police,
            Service.FIRE_RESCUE: self.service.fire_rescue,
            Service.AMBULANCE: self.service.ambulance,
        }.get(service, self.accent)
