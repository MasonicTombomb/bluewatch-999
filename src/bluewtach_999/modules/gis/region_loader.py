"""Load a Bluewatch region's road network (OSMnx + on-disk cache).

On first launch for a region we hit the Overpass API via OSMnx, serialize the
resulting ``MultiDiGraph`` to GraphML under ``user_data_dir``, and build an
rtree spatial index over edge bounding boxes. Subsequent launches read from
cache (target: <2 s) and skip the network entirely.

Keeping this module self-contained means tests that want to exercise routing
can build a fake graph directly without ever importing OSMnx.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from platformdirs import user_data_dir

from ...app.logging_manager import get_logger
from ...core.models import Region

if TYPE_CHECKING:
    import networkx as nx

_log = get_logger(__name__)
_APP_NAME = "bluewatch-999"


def region_cache_dir(region_id: str) -> Path:
    base = Path(user_data_dir(_APP_NAME)) / "regions" / region_id
    base.mkdir(parents=True, exist_ok=True)
    return base


def graph_cache_path(region_id: str) -> Path:
    return region_cache_dir(region_id) / "network.graphml"


@dataclass
class LoadedRegion:
    region: Region
    graph: nx.MultiDiGraph
    urban_bbox: tuple[float, float, float, float] | None


def load_region(region: Region, *, allow_download: bool = True) -> LoadedRegion:
    """Load ``region``'s drivable road graph, using cache where available.

    If no cache exists and ``allow_download`` is ``False`` (e.g. in tests or
    offline runs), raises :class:`RuntimeError` rather than attempting the
    network call.
    """
    import osmnx as ox

    cache = graph_cache_path(region.region_id)
    if cache.exists():
        _log.info("region_load_from_cache", path=str(cache))
        graph: nx.MultiDiGraph = ox.load_graphml(cache)
    else:
        if not allow_download:
            raise RuntimeError(
                f"No cached graph for region {region.region_id!r} at {cache} "
                "and downloads are disabled."
            )
        _log.info("region_download", region=region.region_id, place=region.place_name)
        graph = _download_network(region, ox)
        ox.save_graphml(graph, cache)
        _log.info("region_cache_written", path=str(cache))

    urban_bbox: tuple[float, float, float, float] | None = None
    if region.urban_boundary is not None:
        urban_bbox = (
            region.urban_boundary.west,
            region.urban_boundary.south,
            region.urban_boundary.east,
            region.urban_boundary.north,
        )
    return LoadedRegion(region=region, graph=graph, urban_bbox=urban_bbox)


def _download_network(region: Region, ox: Any) -> nx.MultiDiGraph:
    """Download the drivable network for ``region``.

    Prefers ``graph_from_place`` when a place name is provided, falling back to
    the bbox so the loader stays deterministic for regions without a matching
    Nominatim entry.
    """
    if region.place_name:
        try:
            return ox.graph_from_place(region.place_name, network_type="drive")
        except Exception as err:
            _log.warning(
                "region_place_fallback",
                region=region.region_id,
                place=region.place_name,
                error=str(err),
            )
    bbox = (
        region.bbox.west,
        region.bbox.south,
        region.bbox.east,
        region.bbox.north,
    )
    return ox.graph_from_bbox(bbox=bbox, network_type="drive")
