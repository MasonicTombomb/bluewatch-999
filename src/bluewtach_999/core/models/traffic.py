"""Traffic + weather catalogue schemas (Phase 11)."""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator


class TrafficProfile(BaseModel):
    """Diurnal traffic profile.

    ``hours`` is a 24-entry map whose keys are "0".."23" and whose
    values are per-highway-class multipliers.
    """

    hours: dict[str, dict[str, float]] = Field(min_length=24)

    @model_validator(mode="after")
    def _validate_hours(self) -> TrafficProfile:
        expected = {str(h) for h in range(24)}
        missing = expected - set(self.hours.keys())
        if missing:
            raise ValueError(f"TrafficProfile missing hours: {sorted(missing)}")
        for h, lookup in self.hours.items():
            for cls, mult in lookup.items():
                if mult <= 0:
                    raise ValueError(
                        f"TrafficProfile hour {h!r} class {cls!r} multiplier must be > 0"
                    )
        return self

    def multiplier(self, hour: int, highway_class: str) -> float:
        lookup = self.hours.get(str(hour % 24), {})
        return float(lookup.get(highway_class, 1.0))


class WeatherRegime(BaseModel):
    display_name: str
    speed_multiplier: float = Field(gt=0, le=1.5)
    deceleration_multiplier: float = Field(gt=0, le=1.5)
    visibility: float = Field(gt=0, le=1.0)


class WeatherCatalogue(BaseModel):
    regimes: dict[str, WeatherRegime] = Field(min_length=1)
    default_regime: str

    @model_validator(mode="after")
    def _default_present(self) -> WeatherCatalogue:
        if self.default_regime not in self.regimes:
            raise ValueError(
                f"default_regime {self.default_regime!r} is not in regimes map"
            )
        return self

    def regime(self, regime_id: str) -> WeatherRegime:
        try:
            return self.regimes[regime_id]
        except KeyError as err:
            raise KeyError(f"No weather regime {regime_id!r}") from err
