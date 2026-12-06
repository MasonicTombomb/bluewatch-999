"""Two-vehicle GPS demo: nimble vs heavy.

Launches the Bluewatch map with York loaded, then dispatches a **BMW 330d
response car** and a **Scania fire pump** from different stations to the
same incident — at the same ``emergency`` response level. The two vehicles
share the GPS, but the dynamics module (``modules/gis/vehicle_dynamics``)
feeds different speed caps, junction penalties and surface preferences to
the routing engine, so you should see:

- The pump pick a different (possibly longer, fewer-junction) route.
- The pump clearly lagging the car as the simulation runs.
- Both ETAs shrinking live via ``Unit.remaining_eta``.

Run:

    uv run python scripts/demo_vehicle_move.py
"""

from __future__ import annotations

import json
import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from bluewtach_999.app.application import Application
from bluewtach_999.core.enums import ResponseLevel, Service, UnitStatus
from bluewtach_999.core.models import LatLon, Route, Unit, VehicleProfile
from bluewtach_999.ui.dispatch_console import DispatchConsole
from bluewtach_999.ui.theme import apply_theme

# Both vehicles start from the same origin and head to the same destination
# so the vehicle-dynamics difference is a pure apples-to-apples comparison.
ORIGIN = LatLon(lat=53.9629, lon=-1.0860)      # a point near Monk Bar
DESTINATION = LatLon(lat=53.9578, lon=-1.0932)  # near York Railway Station


def _fc(features: list[dict]) -> str:
    return json.dumps({"type": "FeatureCollection", "features": features})


def _route_feature(route: Route, label: str) -> dict:
    return {
        "type": "Feature",
        "geometry": {
            "type": "LineString",
            "coordinates": [[pt.lon, pt.lat] for pt in route.geometry()],
        },
        "properties": {"label": label},
    }


def _point_feature(point: LatLon, props: dict) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [point.lon, point.lat]},
        "properties": props,
    }


def _make_unit(
    *,
    unit_id: str,
    service: Service,
    station: str,
    profile: VehicleProfile,
    route: Route,
) -> Unit:
    start = route.segments[0].geometry[0] if route.segments else route.origin  # type: ignore[arg-type]
    return Unit(
        unit_id=unit_id,
        service=service,
        vehicle_profile=profile,
        home_station=station,
        location=start,  # type: ignore[arg-type]
        status=UnitStatus.MOBILISING,
        current_route=route,
        current_incident="INC-DEMO",
    )


def main() -> int:
    qt = QApplication(sys.argv)
    qt.setApplicationName("Bluewatch: 999 — Demo")
    apply_theme(qt)

    app = Application.bootstrap(region_id="york", allow_download=True)
    if app.gis is None:
        print("GIS failed to load; aborting.", file=sys.stderr)
        return 1

    console = DispatchConsole(app=app)
    console.show()
    map_window = console.windows.ensure_map()
    map_window.raise_()
    map_window.activateWindow()

    car_profile = app.config.load("vehicles/police/response_car.yaml", VehicleProfile)
    pump_profile = app.config.load("vehicles/fire_rescue/rescue_pump.yaml", VehicleProfile)

    car_route = app.gis.calculate_route(ORIGIN, DESTINATION, car_profile, ResponseLevel.EMERGENCY)
    pump_route = app.gis.calculate_route(ORIGIN, DESTINATION, pump_profile, ResponseLevel.EMERGENCY)

    print(
        f"CAR  {car_profile.display_name}: "
        f"{len(car_route.segments)} segs, {car_route.total_distance_m:.0f} m, "
        f"ETA {car_route.total_duration.total_seconds():.0f}s"
    )
    print(
        f"PUMP {pump_profile.display_name}: "
        f"{len(pump_route.segments)} segs, {pump_route.total_distance_m:.0f} m, "
        f"ETA {pump_route.total_duration.total_seconds():.0f}s"
    )

    car_unit = _make_unit(
        unit_id="POL-001", service=Service.POLICE, station="POL-STN-DEMO",
        profile=car_profile, route=car_route,
    )
    pump_unit = _make_unit(
        unit_id="FIRE-001", service=Service.FIRE_RESCUE, station="FIRE-STN-DEMO",
        profile=pump_profile, route=pump_route,
    )
    app.units.register(car_unit)
    app.units.register(pump_unit)

    bridge = map_window.bridge

    def seed() -> None:
        bridge.routesUpdated.emit(_fc([
            _route_feature(car_route, "Response car"),
            _route_feature(pump_route, "Rescue pump"),
        ]))
        shared_start = (
            car_route.segments[0].geometry[0] if car_route.segments else ORIGIN
        )
        shared_end = (
            car_route.segments[-1].geometry[-1] if car_route.segments else DESTINATION
        )
        bridge.stationsUpdated.emit(_fc([
            _point_feature(
                shared_start,
                {"station_id": "SHARED-ORIGIN", "service": "police", "name": "Shared origin"},
            ),
        ]))
        bridge.incidentsUpdated.emit(_fc([
            _point_feature(
                shared_end,
                {"incident_id": "INC-DEMO", "label": "Shared destination"},
            ),
        ]))
        app.simulation.set_speed("4x")
        app.simulation.start()

    def _wait_ready(remaining_ms: int = 10_000) -> None:
        if bridge.ready:
            seed()
            return
        if remaining_ms <= 0:
            seed()
            return
        QTimer.singleShot(200, lambda: _wait_ready(remaining_ms - 200))

    QTimer.singleShot(500, _wait_ready)

    return qt.exec()


if __name__ == "__main__":
    raise SystemExit(main())
