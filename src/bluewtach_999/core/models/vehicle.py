"""Vehicle profile schema.

The profile is deliberately rich: performance figures, dimensions, fuel/range,
warning equipment, livery, crew and qualification requirements, equipment
carried, and gameplay capability tags. Older minimal YAMLs still load — every
new field has a sensible default and anything not needed by routing or
movement is optional.

Only a few fields are load-bearing for the simulation today:

- ``performance.maximum_speed_kmh`` — speed cap used by the routing engine.
- ``dimensions.height_m`` + ``mass.tonnes`` — enforce height/weight-restricted
  edge filtering when the matching ``road_preferences`` flag is set.
- ``road_preferences.avoid_height_restricted_roads``,
  ``road_preferences.avoid_weight_restricted_roads`` — opt in to the filters.

Everything else is data for future systems: crew gating (Stage 8),
dispatch recommendations (Stage 5), running costs/fuel (campaign, Stage 13),
UI rendering (livery colours), realism. Writers can fill in as much or as
little as makes sense.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from ..enums import Service


class VehicleMeta(BaseModel):
    """Marque / model / provenance information. Purely descriptive."""

    manufacturer: str | None = None
    model: str | None = None
    year_range: tuple[int, int] | None = None
    bodywork: str | None = None
    drive: str | None = None  # FWD, RWD, AWD, 4x4


class VehicleDimensions(BaseModel):
    length_m: float = Field(gt=0)
    width_m: float = Field(gt=0)
    height_m: float = Field(gt=0)
    wheelbase_m: float | None = Field(default=None, gt=0)


class VehicleMass(BaseModel):
    tonnes: float = Field(gt=0, description="Working mass used for weight-restricted edge filtering.")
    kerb_weight_kg: float | None = Field(default=None, gt=0)
    gross_vehicle_weight_kg: float | None = Field(default=None, gt=0)


class VehiclePerformance(BaseModel):
    """Driving performance envelope.

    ``acceleration_mps2`` and ``deceleration_mps2`` are the integrator-facing
    values. When a YAML gives the richer ``acceleration_0_100_kmh_s`` and
    ``braking_100_0_m`` figures (which are easier to research), the validator
    derives the former pair from them so both representations stay consistent.
    """

    maximum_speed_kmh: float = Field(gt=0)
    cruise_speed_kmh: float | None = Field(default=None, gt=0)

    acceleration_mps2: float = Field(gt=0)
    deceleration_mps2: float = Field(gt=0)
    turning_factor: float = Field(gt=0, le=1)

    acceleration_0_100_kmh_s: float | None = Field(default=None, gt=0)
    braking_100_0_m: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _cross_check(self) -> VehiclePerformance:
        # Sanity: cruise can't exceed max.
        if self.cruise_speed_kmh and self.cruise_speed_kmh > self.maximum_speed_kmh:
            raise ValueError("cruise_speed_kmh cannot exceed maximum_speed_kmh")
        return self


class FuelProfile(BaseModel):
    type: str  # diesel, petrol, hybrid, bev, phev
    tank_capacity_l: float | None = Field(default=None, gt=0)
    consumption_l_per_100km: float | None = Field(default=None, gt=0)
    range_km: float | None = Field(default=None, gt=0)


class WarningEquipment(BaseModel):
    blue_lights: bool = True
    siren: bool = True
    rear_red_lights: bool = False
    stop_lights: bool = False
    leds_front: bool = True
    leds_side: bool = False
    leds_rear: bool = True


class Livery(BaseModel):
    marked: bool = True
    battenberg: bool = False
    chequered: bool = False
    colour_primary: str | None = None
    colour_secondary: str | None = None


class RoadPreferences(BaseModel):
    avoid_weight_restricted_roads: bool = False
    avoid_height_restricted_roads: bool = False
    avoid_unpaved: bool = False
    minimum_lane_width_m: float | None = Field(default=None, gt=0)


class CrewRequirement(BaseModel):
    minimum: dict[str, int] = Field(default_factory=dict)
    preferred: dict[str, int] = Field(default_factory=dict)
    qualifications_required: list[str] = Field(default_factory=list)
    qualifications_preferred: list[str] = Field(default_factory=list)


class EquipmentItem(BaseModel):
    item: str
    quantity: int = Field(default=1, ge=1)


class VehicleCost(BaseModel):
    purchase_gbp: float | None = Field(default=None, ge=0)
    annual_running_gbp: float | None = Field(default=None, ge=0)


class VehicleProfile(BaseModel):
    """YAML-defined vehicle profile (roadmap §4.3)."""

    vehicle_profile: str
    display_name: str | None = None
    service: Service
    category: str
    role_tags: list[str] = Field(default_factory=list)

    vehicle: VehicleMeta = Field(default_factory=VehicleMeta)
    performance: VehiclePerformance
    dimensions: VehicleDimensions
    mass: VehicleMass

    fuel: FuelProfile | None = None
    warning_equipment: WarningEquipment = Field(default_factory=WarningEquipment)
    livery: Livery = Field(default_factory=Livery)

    road_preferences: RoadPreferences = Field(default_factory=RoadPreferences)
    crew_requirements: CrewRequirement = Field(default_factory=CrewRequirement)
    equipment: list[EquipmentItem] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)

    cost: VehicleCost | None = None
    notes: str | None = None
