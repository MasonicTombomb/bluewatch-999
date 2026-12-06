"""GISService — the public surface everyone else talks to (roadmap §3.9).

Phase 1 implements the routing/snapping half. Methods that depend on other
services (``get_nearest_station``, ``get_nearest_available_units``) will land
once Stage 3 registers stations.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import timedelta

from ...app.config_manager import ConfigManager
from ...app.logging_manager import get_logger
from ...core.enums import ResponseLevel
from ...core.models import (
    LatLon,
    Region,
    Route,
    ServiceResponseProfiles,
    SnappedPoint,
    VehicleProfile,
)
from ...core.models.road_profile import RoadProfiles
from ...core.services.routing import RoutingEngine
from .region_loader import LoadedRegion, load_region
from .routing_networkx import NetworkxRoutingEngine

_log = get_logger(__name__)


@dataclass
class GISService:
    """GIS entrypoint used by dispatch, incidents and the map window."""

    loaded_region: LoadedRegion
    routing_engine: RoutingEngine
    road_profiles: RoadProfiles
    response_profiles: dict[str, ServiceResponseProfiles]

    @classmethod
    def for_region(
        cls,
        region_id: str,
        *,
        config: ConfigManager | None = None,
        allow_download: bool = True,
    ) -> GISService:
        config = config or ConfigManager()
        region = config.load(f"regions/{region_id}/region.yaml", Region)
        road_profiles = config.load("config/road_profiles.yaml", RoadProfiles)
        response_profiles: dict[str, ServiceResponseProfiles] = {}
        for service in ("police", "ambulance", "fire_rescue"):
            response_profiles[service] = config.load(
                f"response_levels/{service}.yaml", ServiceResponseProfiles
            )
        loaded = load_region(region, allow_download=allow_download)
        _log.info(
            "gis_ready",
            region=region.region_id,
            nodes=loaded.graph.number_of_nodes(),
            edges=loaded.graph.number_of_edges(),
        )
        engine = NetworkxRoutingEngine(
            graph=loaded.graph,
            road_profiles=road_profiles,
            response_profiles=response_profiles,
            urban_bbox=loaded.urban_bbox,
        )
        return cls(
            loaded_region=loaded,
            routing_engine=engine,
            road_profiles=road_profiles,
            response_profiles=response_profiles,
        )

    # ------------------------------------------------------------------
    # Roadmap §3.9 API surface
    # ------------------------------------------------------------------

    def get_location(self, point: LatLon) -> SnappedPoint:
        return self.routing_engine.snap_to_road(point)

    def calculate_route(
        self,
        origin: LatLon,
        destination: LatLon,
        vehicle_profile: VehicleProfile,
        response_level: ResponseLevel,
    ) -> Route:
        return self.routing_engine.route(origin, destination, vehicle_profile, response_level)

    @staticmethod
    def get_route_distance(route: Route) -> float:
        return route.total_distance_m

    @staticmethod
    def get_route_eta(route: Route) -> timedelta:
        return route.total_duration

    def random_location(self, rng: random.Random | None = None) -> LatLon:
        """Return a plausible random on-road location within the loaded region.

        Picks a random node from the OSMnx road graph — every node sits on
        drivable infrastructure, so the result is always a valid incident
        origin. The optional ``rng`` lets tests (and the Phase 9 replay
        system) produce reproducible sequences.
        """
        rng = rng or random.Random()
        graph = self.loaded_region.graph
        if graph.number_of_nodes() == 0:
            raise RuntimeError("Loaded region has no nodes")
        node_id = rng.choice(list(graph.nodes()))
        data = graph.nodes[node_id]
        return LatLon(lat=float(data["y"]), lon=float(data["x"]))
