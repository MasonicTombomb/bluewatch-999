"""StationService — station registry and resource allocator (roadmap §5).

Phase 3 responsibilities:

- Load every YAML under ``data/stations/<service>/``.
- Instantiate each station's declared units (as per its YAML) into the
  :class:`UnitService`, placed at the station's geographic location in
  ``AVAILABLE`` status.
- Answer "which station is nearest to ``X``?" and "what resources does
  station ``Y`` have right now?".
- Mark a unit allocated / released as dispatch moves it on and off jobs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ...app.config_manager import ConfigManager
from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import Service, UnitStatus
from ...core.events import TOPIC_STATION_REGISTERED, StationRegistered
from ...core.models import LatLon, Station, Unit, VehicleProfile
from ..vehicles.units import UnitService

_log = get_logger(__name__)


class StationError(Exception):
    """Raised on missing-station / missing-unit lookups."""


@dataclass
class StationService:
    config: ConfigManager
    event_bus: EventBus
    unit_service: UnitService
    _stations: dict[str, Station] = field(default_factory=dict)
    # station_id -> list of unit_ids housed there (regardless of status)
    _units_by_station: dict[str, list[str]] = field(default_factory=dict)

    # ------------------------------------------------------------------
    # Bootstrap
    # ------------------------------------------------------------------

    def load_all(self) -> None:
        """Walk ``data/stations/`` and register everything found.

        Stations declared in user content shadow shipped ones with the
        same relative path (ConfigManager handles the search order).
        """
        stations = self.config.load_all("stations", Station)
        for station in stations:
            self.register(station)

    def register(self, station: Station) -> None:
        if station.station_id in self._stations:
            raise StationError(f"Station {station.station_id!r} already registered")
        self._stations[station.station_id] = station

        # Instantiate every declared unit at the station's location.
        unit_ids: list[str] = []
        for unit_spec in station.units:
            profile = self._load_vehicle_profile(unit_spec.vehicle_profile)
            unit = Unit(
                unit_id=unit_spec.unit_id,
                service=station.service,
                vehicle_profile=profile,
                home_station=station.station_id,
                location=station.location.as_latlon(),
                status=UnitStatus.AVAILABLE,
                crew=dict(unit_spec.crew),
            )
            self.unit_service.register(unit)
            unit_ids.append(unit.unit_id)
        self._units_by_station[station.station_id] = unit_ids

        self.event_bus.publish(
            TOPIC_STATION_REGISTERED,
            StationRegistered(
                station_id=station.station_id,
                name=station.name,
                service=station.service,
                location=station.location.as_latlon(),
            ),
        )
        _log.info(
            "station_registered",
            station_id=station.station_id,
            service=str(station.service),
            units=len(unit_ids),
        )

    def _load_vehicle_profile(self, profile_id: str) -> VehicleProfile:
        """Resolve a ``vehicle_profile`` id to its YAML-defined profile.

        We search the catalogue for a matching ``vehicle_profile`` field
        rather than relying on a fixed directory layout — authors can file
        a new vehicle anywhere under ``data/vehicles/`` and it stays
        discoverable.
        """
        for profile in self.config.load_all("vehicles", VehicleProfile):
            if profile.vehicle_profile == profile_id:
                return profile
        raise StationError(f"No vehicle profile named {profile_id!r}")

    # ------------------------------------------------------------------
    # Public API (roadmap §5.5)
    # ------------------------------------------------------------------

    def get(self, station_id: str) -> Station:
        try:
            return self._stations[station_id]
        except KeyError as err:
            raise StationError(f"Unknown station {station_id!r}") from err

    def all(self) -> list[Station]:
        return list(self._stations.values())

    def get_station_units(self, station_id: str) -> list[Unit]:
        unit_ids = self._units_by_station.get(station_id, [])
        return [self.unit_service.get(uid) for uid in unit_ids]

    def get_available_resources(self, station_id: str) -> list[Unit]:
        return [
            u
            for u in self.get_station_units(station_id)
            if u.effective_status == UnitStatus.AVAILABLE
        ]

    def get_nearest_station(self, point: LatLon, service: Service) -> Station:
        candidates = [s for s in self._stations.values() if s.service == service]
        if not candidates:
            raise StationError(f"No stations registered for service {service!r}")
        return min(
            candidates,
            key=lambda s: _distance_m(point, s.location.as_latlon()),
        )

    def get_nearest_available_units(
        self, point: LatLon, service: Service, n: int = 5
    ) -> list[Unit]:
        available = [
            u
            for u in self.unit_service.all()
            if u.service == service and u.effective_status == UnitStatus.AVAILABLE
        ]
        available.sort(key=lambda u: _distance_m(point, u.location))
        return available[:n]


# ----------------------------------------------------------------------
# Distance helper (great-circle, good enough for < 100 km scopes)
# ----------------------------------------------------------------------


_EARTH_RADIUS_M = 6_371_000.0


def _distance_m(a: LatLon, b: LatLon) -> float:
    phi1 = math.radians(a.lat)
    phi2 = math.radians(b.lat)
    dphi = math.radians(b.lat - a.lat)
    dlam = math.radians(b.lon - a.lon)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * _EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))
