"""Response-profile schema loaded from data/response_levels/*.yaml."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..enums import ResponseLevel, Service


class ResponseProfile(BaseModel):
    display_name: str
    speed_multiplier: float = Field(gt=0)
    junction_penalty_multiplier: float = Field(ge=0)
    emergency_lights: bool = False
    siren: bool = False


class ServiceResponseProfiles(BaseModel):
    service: Service
    profiles: dict[ResponseLevel, ResponseProfile]

    def profile(self, level: ResponseLevel) -> ResponseProfile:
        return self.profiles[level]
