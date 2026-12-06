"""Qt map window — a QWebEngineView hosting MapLibre via a QWebChannel bridge.

The window subscribes to :mod:`bluewtach_999.core.events` topics and relays
GeoJSON deltas through Qt signals into the JS layer. All UI state lives in JS;
Python only pushes data.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QObject, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWebEngineCore import QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QMainWindow, QStatusBar

from ..app.application import Application
from ..app.logging_manager import get_logger
from ..core.events import (
    TOPIC_INCIDENT_CREATED,
    TOPIC_ROUTE_ASSIGNED,
    TOPIC_STATION_REGISTERED,
    TOPIC_UNIT_POSITION,
    IncidentCreated,
    RouteAssigned,
    StationRegistered,
    VehiclePosition,
)

_log = get_logger(__name__)
_ASSET_DIR = Path(__file__).resolve().parent / "map_assets"


class MapBridge(QObject):
    """QWebChannel-exposed object the JS layer subscribes to."""

    vehiclesUpdated = pyqtSignal(str)
    routesUpdated = pyqtSignal(str)
    incidentsUpdated = pyqtSignal(str)
    stationsUpdated = pyqtSignal(str)
    hospitalsUpdated = pyqtSignal(str)
    viewRequested = pyqtSignal(str)

    featureClicked = pyqtSignal(str)
    # Python-side fire-when-JS-connects signal — MapWindow uses it to
    # flush the cached layers that were populated during __init__ (the
    # QWebChannel handshake runs after HTML/JS load, so slots connected
    # inside bridge.js are not alive when we first emit).
    mapReady = pyqtSignal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._ready = False

    @pyqtSlot()
    def on_map_ready(self) -> None:
        self._ready = True
        _log.info("map_bridge_ready")
        self.mapReady.emit()

    @pyqtSlot(str)
    def on_feature_clicked(self, payload: str) -> None:
        self.featureClicked.emit(payload)

    @pyqtSlot(str)
    def log(self, message: str) -> None:
        _log.info("map_js", message=message)

    @property
    def ready(self) -> bool:
        return self._ready


class MapWindow(QMainWindow):
    def __init__(self, app: Application) -> None:
        super().__init__()
        self.app = app
        self.setWindowTitle("Bluewatch: 999 — GIS")
        self.resize(1100, 820)

        self.view = QWebEngineView(self)
        settings = self.view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.AllowRunningInsecureContent, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, False)

        # OSM's tile usage policy expects an identifying User-Agent; default
        # QtWebEngine UA ("Mozilla/5.0 ... QtWebEngine/...") works but is less
        # polite than naming the app.
        profile = self.view.page().profile()
        profile.setHttpUserAgent("Bluewatch-999/0.1 (+https://github.com/MasonicTombomb/)")

        self.bridge = MapBridge(self)
        self.channel = QWebChannel(self.view.page())
        self.channel.registerObject("bridge", self.bridge)
        self.view.page().setWebChannel(self.channel)

        self.setCentralWidget(self.view)
        self.status = QStatusBar(self)
        self.setStatusBar(self.status)
        if app.gis is not None:
            region = app.gis.loaded_region.region
            graph = app.gis.loaded_region.graph
            self.status.showMessage(
                f"{region.display_name}  ·  "
                f"{graph.number_of_nodes():,} nodes · {graph.number_of_edges():,} edges"
            )

        index = _ASSET_DIR / "index.html"
        self.view.load(QUrl.fromLocalFile(str(index)))

        self._subs: list[Any] = []
        bus = app.event_bus
        self._subs.append(
            bus.subscribe(TOPIC_UNIT_POSITION, self._emit_vehicles_from_cache)
        )
        self._subs.append(bus.subscribe(TOPIC_ROUTE_ASSIGNED, self._emit_route))
        self._subs.append(bus.subscribe(TOPIC_INCIDENT_CREATED, self._emit_incident))
        self._subs.append(bus.subscribe(TOPIC_STATION_REGISTERED, self._emit_station))

        self._vehicles: dict[str, dict[str, Any]] = {}
        self._stations: dict[str, dict[str, Any]] = {}
        self._incidents: dict[str, dict[str, Any]] = {}
        self._route_features: dict[str, dict[str, Any]] = {}
        self._hospitals: dict[str, dict[str, Any]] = {}

        if app.gis is not None:
            region = app.gis.loaded_region.region
            self.bridge.viewRequested.emit(
                json.dumps(
                    {
                        "latitude": region.default_view.latitude,
                        "longitude": region.default_view.longitude,
                        "zoom": region.default_view.zoom,
                    }
                )
            )

        # Stations register during Application.bootstrap, before this window
        # exists, so we re-emit them from the current registry now.
        if app.stations is not None:
            for station in app.stations.all():
                self._emit_station(
                    StationRegistered(
                        station_id=station.station_id,
                        name=station.name,
                        service=station.service,
                        location=station.location.as_latlon(),
                    )
                )

        # Hospitals have no registration event — pull them straight from
        # the service into the cache; the flush happens after the
        # QWebChannel handshake via the ``mapReady`` signal below.
        if app.hospitals is not None:
            for hospital in app.hospitals.all():
                point = hospital.location.as_latlon()
                self._hospitals[hospital.hospital_id] = {
                    "type": "Feature",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [point.lon, point.lat],
                    },
                    "properties": {
                        "hospital_id": hospital.hospital_id,
                        "name": hospital.name,
                        "facilities": [f.facility_type.value for f in hospital.facilities],
                    },
                }

        # Everything cached during __init__ was emitted before QWebChannel
        # finished its handshake, so the JS layer never heard it. Re-emit
        # when the bridge reports ready.
        self.bridge.mapReady.connect(self._flush_cached_layers)

    def _flush_cached_layers(self) -> None:
        _log.info(
            "map_flush_cache",
            vehicles=len(self._vehicles),
            stations=len(self._stations),
            incidents=len(self._incidents),
            hospitals=len(self._hospitals),
            routes=len(self._route_features),
        )
        if self._stations:
            self.bridge.stationsUpdated.emit(_fc(self._stations.values()))
        if self._hospitals:
            self.bridge.hospitalsUpdated.emit(_fc(self._hospitals.values()))
        if self._incidents:
            self.bridge.incidentsUpdated.emit(_fc(self._incidents.values()))
        if self._vehicles:
            self.bridge.vehiclesUpdated.emit(_fc(self._vehicles.values()))
        if self._route_features:
            self.bridge.routesUpdated.emit(_fc(self._route_features.values()))
        if self.app.gis is not None:
            region = self.app.gis.loaded_region.region
            self.bridge.viewRequested.emit(
                json.dumps(
                    {
                        "latitude": region.default_view.latitude,
                        "longitude": region.default_view.longitude,
                        "zoom": region.default_view.zoom,
                    }
                )
            )

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _emit_vehicles_from_cache(self, payload: Any) -> None:
        if not isinstance(payload, VehiclePosition):
            return
        self._vehicles[payload.unit_id] = {
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [payload.location.lon, payload.location.lat],
            },
            "properties": {
                "unit_id": payload.unit_id,
                "bearing": payload.bearing_deg,
                "speed_mps": payload.speed_mps,
            },
        }
        self.bridge.vehiclesUpdated.emit(_fc(self._vehicles.values()))

    def _emit_route(self, payload: Any) -> None:
        if not isinstance(payload, RouteAssigned):
            return
        self._route_features[payload.unit_id] = {
            "type": "Feature",
            "geometry": {
                "type": "LineString",
                "coordinates": [[lon, lat] for lon, lat in payload.geometry_coords],
            },
            "properties": {
                "unit_id": payload.unit_id,
                "incident_id": payload.incident_id,
            },
        }
        self.bridge.routesUpdated.emit(_fc(self._route_features.values()))

    def _emit_incident(self, payload: Any) -> None:
        if not isinstance(payload, IncidentCreated):
            return
        self._incidents[payload.incident_id] = {
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [payload.location.lon, payload.location.lat],
            },
            "properties": {
                "incident_id": payload.incident_id,
                "service": payload.service.value,
                "title": payload.title,
                "priority": payload.priority,
            },
        }
        self.bridge.incidentsUpdated.emit(_fc(self._incidents.values()))

    def _emit_station(self, payload: Any) -> None:
        if not isinstance(payload, StationRegistered):
            return
        self._stations[payload.station_id] = {
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [payload.location.lon, payload.location.lat],
            },
            "properties": {
                "station_id": payload.station_id,
                "name": payload.name,
                "service": payload.service.value,
            },
        }
        self.bridge.stationsUpdated.emit(_fc(self._stations.values()))

    # ------------------------------------------------------------------
    # Transient overlays (staged incident pin)
    # ------------------------------------------------------------------

    _STAGED_KEY = "__STAGED__"

    def show_staged_pin(self, lat: float, lon: float) -> None:
        """Drop a transient pin at (lat, lon) in the incidents layer.

        A real ``IncidentCreated`` event from dispatch overwrites the layer
        naturally — the staged pin disappears once the actual incident lands.
        """
        self._incidents[self._STAGED_KEY] = {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {
                "incident_id": "STAGED",
                "label": "Staged click",
            },
        }
        self.bridge.incidentsUpdated.emit(_fc(self._incidents.values()))

    def clear_staged_pin(self) -> None:
        if self._incidents.pop(self._STAGED_KEY, None) is not None:
            self.bridge.incidentsUpdated.emit(_fc(self._incidents.values()))


def _fc(features: Any) -> str:
    """Serialise an iterable of GeoJSON features as a FeatureCollection string."""
    return json.dumps({"type": "FeatureCollection", "features": list(features)})
