"""Thin controller between UI windows and the service layer."""

from __future__ import annotations

import json
from dataclasses import dataclass

from ..core.enums import Service
from ..core.models import Incident, LatLon, Unit
from ..core.models.geo import LatLon as _LatLon  # re-export for UI
from .application import Application
from .logging_manager import get_logger

__all__ = ["Controller", "LatLon"]
_log = get_logger(__name__)


@dataclass
class Controller:
    app: Application

    def create_test_incident(
        self, location: LatLon, service: Service, title: str | None = None
    ) -> Incident:
        incident: Incident = self.app.incidents.create(
            service,
            location,
            title or f"Test {service.value} incident",
        )
        return incident

    def parse_map_click(self, payload: str) -> LatLon | None:
        """Decode the JSON blob the map bridge emits on a feature click."""
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            _log.warning("map_click_bad_payload", payload=payload)
            return None
        lat = data.get("latitude")
        lon = data.get("longitude")
        if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
            return None
        return _LatLon(lat=float(lat), lon=float(lon))

    def dispatch_nearest(
        self, incident: Incident, service: Service | None = None
    ) -> Unit | None:
        unit: Unit | None = self.app.dispatch.dispatch_nearest(
            incident.incident_id, service=service
        )
        return unit

    def random_incident_location(self) -> LatLon | None:
        """Return a plausible random on-road location for a new incident.

        Thin passthrough that lets UI code depend on the controller rather
        than reaching into ``app.gis`` directly.
        """
        if self.app.gis is None:
            return None
        location: LatLon = self.app.gis.random_location()
        return location
