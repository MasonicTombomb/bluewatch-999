"""Central application facade (roadmap §2.2).

The ``Application`` holds every service the simulation needs and is the single
object the UI talks to. Windows go through ``app.dispatch.*``, ``app.gis.*`` etc
rather than reaching into service internals.

Phase 0 wires the shared infrastructure (event bus, config, logging) and leaves
service attributes as ``None``. Each subsequent phase fills in one service.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .config_manager import ConfigManager
from .event_bus import EventBus
from .logging_manager import configure_logging, get_logger


@dataclass
class Application:
    """Service facade wired at startup.

    Service attributes are typed ``Any`` for now — they will be narrowed to
    the concrete protocols (``GISService``, ``DispatchService``, …) as those
    phases land, without changing the facade's public surface.
    """

    event_bus: EventBus = field(default_factory=EventBus)
    config: ConfigManager = field(default_factory=ConfigManager)

    gis: Any = None
    vehicles: Any = None
    stations: Any = None
    dispatch: Any = None
    incidents: Any = None
    command: Any = None
    calls: Any = None
    call_scripts: Any = None
    communications: Any = None
    simulation: Any = None
    units: Any = None
    progression: Any = None
    service_grades: Any = None
    personnel: Any = None
    shift_clock: Any = None
    rng: Any = None
    scheduler: Any = None
    replay_recorder: Any = None
    ui_settings: Any = None
    theme_manager: Any = None
    edge_modifiers: Any = None
    traffic: Any = None
    weather: Any = None
    hospitals: Any = None
    custody_svc: Any = None
    triage: Any = None
    clinical: Any = None
    destination: Any = None
    coastguard: Any = None
    mountain_rescue: Any = None
    modules_config: Any = None
    on_scene_dwell: Any = None
    pre_alert: Any = None
    attendance: Any = None
    mission_generator: Any = None
    chain_driver: Any = None

    @classmethod
    def bootstrap(cls, *, region_id: str | None = "york", allow_download: bool = True) -> Application:
        """Build the facade and wire whichever services are ready.

        ``region_id=None`` skips GIS initialization (used by tests that don't
        need a loaded graph). ``allow_download=False`` fails fast if the
        region cache is missing, which is the right behaviour for CI.
        """
        configure_logging()
        _log = get_logger(__name__)
        app = cls()
        if region_id is not None:
            try:
                from ..modules.gis.service import GISService

                app.gis = GISService.for_region(
                    region_id, config=app.config, allow_download=allow_download
                )
            except Exception as err:
                _log.warning(
                    "gis_bootstrap_failed", region=region_id, error=str(err)
                )

        from ..modules.dispatch.service import DispatchService
        from ..modules.incidents.service import IncidentService
        from ..modules.simulation.clock import SimulationClock
        from ..modules.simulation.rng import SimulationRng
        from ..modules.simulation.scheduler import Scheduler
        from ..modules.stations.service import StationService
        from ..modules.vehicles.movement import MovementIntegrator
        from ..modules.vehicles.units import UnitService

        app.units = UnitService(event_bus=app.event_bus)
        app.simulation = SimulationClock(event_bus=app.event_bus)
        app.rng = SimulationRng()
        app.scheduler = Scheduler(event_bus=app.event_bus)
        app.simulation.on_tick(
            lambda dt_s, _s=app.scheduler: _s.on_tick(dt_s)
        )

        # Phase 11: traffic + weather + edge modifiers.
        from ..modules.gis.edge_modifiers import EdgeModifierService
        from ..modules.traffic.service import TrafficService
        from ..modules.traffic.weather import WeatherService

        app.edge_modifiers = EdgeModifierService(event_bus=app.event_bus)
        app.traffic = TrafficService(event_bus=app.event_bus, config=app.config)
        app.traffic.load()
        app.weather = WeatherService(event_bus=app.event_bus, config=app.config)
        app.weather.load()
        app.simulation.on_tick(lambda dt_s, _e=app.edge_modifiers: _e.on_tick(dt_s))
        app.simulation.on_tick(lambda dt_s, _t=app.traffic: _t.on_tick(dt_s))

        if app.gis is not None:
            # Attach the modifier layer to the routing engine.
            engine = getattr(app.gis, "routing_engine", None)
            if engine is not None:
                engine.edge_modifiers = app.edge_modifiers
                engine.traffic = app.traffic
                engine.weather = app.weather
        movement = MovementIntegrator(event_bus=app.event_bus, unit_service=app.units)
        app.vehicles = movement
        app.simulation.on_tick(
            lambda dt_s, _m=movement, _u=app.units: _advance_all(_m, _u, dt_s)
        )

        app.stations = StationService(
            config=app.config, event_bus=app.event_bus, unit_service=app.units
        )
        try:
            app.stations.load_all()
        except Exception as err:
            _log.warning("stations_load_failed", error=str(err))

        app.incidents = IncidentService(event_bus=app.event_bus)

        # Phase 12: triage, hospitals, custody, clinical, destination.
        from ..modules.clinical.assessment import ClinicalAssessmentService
        from ..modules.custody.service import CustodyService
        from ..modules.dispatch.destination import DestinationService
        from ..modules.hospitals.service import HospitalService
        from ..modules.triage.service import TriageService

        app.triage = TriageService(config=app.config)
        try:
            app.triage.load()
        except Exception as err:
            _log.warning("triage_load_failed", error=str(err))
        app.hospitals = HospitalService(
            config=app.config, event_bus=app.event_bus
        )
        try:
            app.hospitals.load_all()
        except Exception as err:
            _log.warning("hospitals_load_failed", error=str(err))
        app.custody_svc = CustodyService(
            config=app.config, event_bus=app.event_bus
        )
        try:
            app.custody_svc.load_all()
        except Exception as err:
            _log.warning("custody_load_failed", error=str(err))
        app.clinical = ClinicalAssessmentService(
            event_bus=app.event_bus, incidents=app.incidents
        )
        app.destination = DestinationService(
            config=app.config, hospitals=app.hospitals, custody=app.custody_svc
        )
        try:
            app.destination.load()
        except Exception as err:
            _log.warning("pathways_load_failed", error=str(err))

        # Phase 13: opt-in modules.
        from ..core.models import OptionalModulesConfig
        from ..modules.coastguard.service import CoastguardService
        from ..modules.mountain_rescue.service import MountainRescueService

        try:
            app.modules_config = app.config.load(
                "config/modules.yaml", OptionalModulesConfig
            )
        except Exception as err:
            _log.warning("modules_config_load_failed", error=str(err))
            app.modules_config = OptionalModulesConfig()
        app.coastguard = CoastguardService(
            config=app.config, enabled=app.modules_config.coastguard
        )
        try:
            app.coastguard.load_all()
        except Exception as err:
            _log.warning("coastguard_load_failed", error=str(err))
        app.mountain_rescue = MountainRescueService(
            config=app.config, enabled=app.modules_config.mountain_rescue
        )
        try:
            app.mountain_rescue.load_all()
        except Exception as err:
            _log.warning("mountain_rescue_load_failed", error=str(err))

        from ..modules.personnel.service import PersonnelService
        from ..modules.simulation.shift_clock import ShiftClock

        app.personnel = PersonnelService(
            config=app.config, event_bus=app.event_bus, units=app.units
        )
        try:
            app.personnel.load_all()
        except Exception as err:
            _log.warning("personnel_load_failed", error=str(err))
        app.shift_clock = ShiftClock(personnel=app.personnel, enabled=False)
        app.simulation.on_tick(lambda dt_s, _s=app.shift_clock: _s.on_tick(dt_s))

        from ..modules.communications.service import CommunicationsService
        from ..modules.incidents.command import IncidentCommandService

        app.command = IncidentCommandService(
            event_bus=app.event_bus, incidents=app.incidents, units=app.units
        )
        app.communications = CommunicationsService(
            event_bus=app.event_bus, units=app.units
        )

        # Phase 6: service-grade catalogues (loaded lazily, no fail on miss).
        try:
            from ..core.models import ServiceGradeCatalogue

            app.service_grades = {
                cat.service: cat
                for cat in app.config.load_all(
                    "service_grades", ServiceGradeCatalogue
                )
            }
        except Exception as err:
            _log.warning("service_grades_load_failed", error=str(err))
            app.service_grades = {}

        from ..modules.dispatch.attendance import AttendanceService

        app.attendance = AttendanceService(
            config=app.config, units=app.units, incidents=app.incidents
        )
        try:
            app.attendance.load()
        except Exception as err:
            _log.warning("attendance_cards_load_failed", error=str(err))

        if app.gis is not None:
            app.dispatch = DispatchService(
                event_bus=app.event_bus,
                gis=app.gis,
                units=app.units,
                stations=app.stations,
                incidents=app.incidents,
                command=app.command,
                config=app.config,
                edge_modifiers=app.edge_modifiers,
                hospitals=app.hospitals,
                custody=app.custody_svc,
                destination=app.destination,
                attendance=app.attendance,
            )
            try:
                app.dispatch.load_catalogues()
            except Exception as err:
                _log.warning("dispatch_catalogue_load_failed", error=str(err))

        from ..modules.calls.service import CallService
        from ..modules.incidents.progression import IncidentProgressionDriver

        app.calls = CallService(
            config=app.config,
            event_bus=app.event_bus,
            incidents=app.incidents,
            triage=app.triage,
        )
        try:
            app.calls.load_catalogue()
        except Exception as err:
            _log.warning("calls_load_failed", error=str(err))

        # Phase 17 polish — scripted call-taker intake.
        from ..modules.calls.script_runner import CallScriptRunner

        app.call_scripts = CallScriptRunner(
            config=app.config,
            event_bus=app.event_bus,
            incidents=app.incidents,
            rng=app.rng.spawn("call_scripts"),
        )
        try:
            app.call_scripts.load_catalogue()
        except Exception as err:
            _log.warning("call_scripts_load_failed", error=str(err))

        # Progression driver needs every call's stage list — pull it once
        # from the catalogue (the catalogue is static at runtime).
        call_stages = {c.call_id: c.progression for c in app.calls.all_calls()}
        progression = IncidentProgressionDriver.from_call_catalogue(
            event_bus=app.event_bus,
            incidents=app.incidents,
            calls=call_stages,
        )
        app.simulation.on_tick(progression.on_tick)
        app.progression = progression

        # Phase 12 UI pass: on-scene dwell driver + pre-alert pipeline.
        from ..modules.clinical.on_scene_dwell import OnSceneDwellDriver
        from ..modules.clinical.pre_alert import PreAlertService

        dwell_driver = OnSceneDwellDriver(
            event_bus=app.event_bus,
            incidents=app.incidents,
            units=app.units,
        )
        dwell_driver.register_dwells(
            {c.call_id: c.dwell for c in app.calls.all_calls()}
        )
        app.simulation.on_tick(dwell_driver.on_tick)
        app.on_scene_dwell = dwell_driver

        app.pre_alert = PreAlertService(
            event_bus=app.event_bus,
            incidents=app.incidents,
            units=app.units,
            destination=app.destination,
            hospitals=app.hospitals,
        )

        # Phase 18: mission generator + chain driver.
        from ..modules.scenarios.chains import ChainDriver
        from ..modules.scenarios.generator import MissionGenerator

        app.mission_generator = MissionGenerator(
            event_bus=app.event_bus,
            rng=app.rng.spawn("mission_generator"),
            calls=app.calls,
            config=app.config,
            region_id=region_id or "york",
        )
        try:
            app.mission_generator.load()
        except Exception as err:
            _log.warning("mission_generator_load_failed", error=str(err))
        # Default off: the operator opts in from the Simulation menu so
        # headless tests and demos don't spawn traffic implicitly.
        app.mission_generator.set_enabled(False)

        def _mission_tick(
            dt_s: float,
            _mg: Any = app.mission_generator,
            _sim: Any = app.simulation,
        ) -> None:
            if not _mg.enabled:
                return
            sim_hour = int(_sim.elapsed_sim_s / 3600.0) % 24
            _mg.on_tick(dt_s, sim_hour)

        app.simulation.on_tick(_mission_tick)

        app.chain_driver = ChainDriver(
            event_bus=app.event_bus,
            scheduler=app.scheduler,
            calls=app.calls,
            incidents=app.incidents,
            units=app.units,
            rng=app.rng.spawn("chain_driver"),
            config=app.config,
        )
        try:
            app.chain_driver.load()
        except Exception as err:
            _log.warning("chain_driver_load_failed", error=str(err))
        app.chain_driver.subscribe()

        _log.info("application_bootstrapped", roots=[str(p) for p in app.config.roots])
        return app


def _advance_all(movement: Any, units: Any, dt_s: float) -> None:
    for unit in units.all():
        movement.advance_unit(unit.unit_id, dt_s)
