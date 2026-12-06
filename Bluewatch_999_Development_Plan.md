# Bluewatch: 999 — Development Plan

> Companion to `Bluewatch_999_Development_Roadmap.md`. The roadmap is the authoritative design; this document is the executable project plan. Items are ticked off as implementation lands.

## Context

The repository currently contains only `uv init` scaffolding. The authoritative design is `Bluewatch_999_Development_Roadmap.md`, which lays out 17 development stages for a UK emergency-services dispatch simulator built on Python/PyQt6, data-driven via YAML, with a GIS core.

Requirements:

- Starts with **GIS and vehicle modelling** (roadmap Stages 1 and 2).
- Locally run, cross-platform PyQt6 app (not client-server).
- UV for environment and build management.
- Will be pushed to GitHub.

Architectural decisions:

- **Map rendering:** Leaflet in a QWebEngineView (replaced MapLibre GL JS after WebGL instability on macOS; Leaflet is pure HTML/SVG and works in every QtWebEngine config).
- **Routing engine:** OSMnx + NetworkX in-process, hidden behind a `RoutingEngine` protocol so OSRM/Valhalla can slot in later.
- **MVP region:** York (compact, well-mapped, non-London so routing stays comfortable in NetworkX).
- **OSM data lifecycle:** Downloaded and cached on first launch; no large binary blobs committed to the repo.

---

## Guiding principles

- **Data-driven**: vehicles, stations, response profiles, road-speed defaults, incidents and calls all live in `data/**/*.yaml`.
- **Modular + service-oriented**: every subsystem exposes a method API. Cross-module communication goes through services and an `EventBus`.
- **Simulation independent of UI**: fixed-step simulation clock in a worker thread; the UI subscribes to events.
- **Cross-platform first**: no shell-outs, no platform-specific paths. `pathlib` + `platformdirs`.
- **UV-native**: dependencies pinned in `pyproject.toml` and `uv.lock`; developer workflow runs via `uv run ...`.

---

## Target project layout

```
src/bluewtach_999/
├── __init__.py
├── app/
│   ├── application.py
│   ├── controller.py
│   ├── event_bus.py
│   ├── config_manager.py
│   └── logging_manager.py
├── core/
│   ├── models/
│   ├── services/
│   ├── events/
│   └── enums/
├── modules/
│   ├── gis/
│   ├── vehicles/
│   ├── stations/
│   ├── dispatch/
│   ├── incidents/
│   ├── calls/
│   ├── communications/
│   └── simulation/
├── ui/
│   ├── main_window.py
│   ├── map_window.py
│   ├── map_assets/
│   └── …
└── resources/

data/
├── config/
├── vehicles/{police,ambulance,fire_rescue}/
├── stations/{police,ambulance,fire_rescue}/
├── response_levels/
├── incidents/
├── calls/
├── equipment/
└── regions/york/

tests/
docs/
```

---

## Phase 0 — Foundation ✅

Prerequisite for any stage. Runnable PyQt6 skeleton, UV-managed, with CI.

- [x] Expand `pyproject.toml` with runtime deps: `PyQt6`, `PyQt6-WebEngine`, `osmnx`, `networkx`, `shapely`, `pyproj`, `rtree`, `geopandas`, `pyyaml`, `pydantic`, `platformdirs`, `attrs`, `structlog`.
- [x] Add dev deps: `pytest`, `pytest-qt`, `ruff`, `mypy`, `hypothesis`.
- [x] Add `.gitignore` (Python, PyQt caches, `.venv/`, OSM caches).
- [x] Add `LICENSE` and OSM attribution note (`NOTICE`).
- [x] Expand `README.md` with build, run, data-prep instructions.
- [x] Rewrite `src/bluewtach_999/__init__.py` to construct `Application` and launch main window.
- [x] Scaffold `app/{application,controller,event_bus,config_manager,logging_manager}.py`.
- [x] Scaffold `core/{models,services,events,enums}/` with `__init__.py` files.
- [x] Scaffold `modules/{gis,vehicles,stations,dispatch,incidents,calls,communications,simulation}/` with `__init__.py` files.
- [x] Scaffold `ui/main_window.py` with an empty `QMainWindow`.
- [x] Add `EventBus` (synchronous pub/sub; thread-safe queue for cross-thread delivery).
- [x] Add `ConfigManager` loading YAML from `data/` with Pydantic schemas.
- [x] Add `logging_manager.py` using `structlog`.
- [x] Add `.github/workflows/ci.yml` (ubuntu/macos/windows × Python 3.12).
- [x] Add `tests/` package with import + enum + EventBus smoke tests.
- [x] Verify: `uv run bluewtach-999` opens the main window (headless-smoke confirmed); `uv run ruff check`, `uv run mypy src`, `uv run pytest` all pass.

---

## Phase 1 — GIS core (roadmap Stage 1) ✅

**Goal:** load the York region offline, route between two coordinates, render it in a Qt window.

### 1.1 Region data pipeline

- [x] `data/regions/york/region.yaml` with place name, bbox, default view, road-profile overrides.
- [x] `modules/gis/region_loader.py`: OSMnx download of drivable network (with bbox fallback when Nominatim's polygon returns no nodes).
- [x] Cache serialized `networkx.MultiDiGraph` as `graphml` under `platformdirs.user_data_dir("bluewatch-999")/regions/york/`.
- [ ] Build rtree spatial index over edge geometries. _Deferred: brute-force edge scan is fast enough for the York graph (6.7k nodes / 14.5k edges). Will add when a larger region shows up or when per-tick snapping cost dominates a profile._
- [x] Load-from-cache on subsequent launches (measured: 1.79 s cold boot).

### 1.2 Routing engine behind a protocol

- [x] `core/services/routing.py` defines a `RoutingEngine` protocol.
- [x] `modules/gis/routing_networkx.py` implements it with travel-time weighted shortest path.
- [x] Road-speed logic: `maxspeed` tag → `highway` baseline (`data/config/road_profiles.yaml`) → vehicle/response multipliers; MPH and km/h parsed.
- [x] Vehicle-aware edge filtering (height/weight restrictions).
- [x] Return a `Route` dataclass: segments, distance, ETA, junction penalty.

### 1.3 GIS service API

- [x] `GISService.for_region(...)` factory + `get_location` / `calculate_route` / `get_route_distance` / `get_route_eta`. Station / nearest-unit helpers land with Phase 3 (needs the station registry).

### 1.4 Map window

- [x] `ui/map_assets/{index.html,bridge.js,style.json}` with MapLibre GL JS + OSM raster tiles.
- [x] `ui/map_window.py`: `QWebEngineView` + `QWebChannel` bridge.
- [x] `MapBridge` with slots `on_map_ready`, `on_feature_clicked` and signals `vehiclesUpdated`, `routesUpdated`, `incidentsUpdated`, `stationsUpdated`, `viewRequested`.
- [x] EventBus subscriptions push GeoJSON deltas to the bridge.
- [x] OSM attribution baked into `style.json`.

### Phase 1 verification

- [x] Unit tests: `maxspeed` parsing, snapping, route construction, response-level ordering, duration accounting (8 tests passing).
- [x] End-to-end smoke: cold launch loads York from cache (1.79 s), routes York Minster → Railway Station in 21 segments / ~2.1 km / 2:37 at emergency response.

---

## Phase 2 — Vehicle and movement model (roadmap Stages 1.7 + 2) ✅

### 2.1 Vehicle data model

- [x] `core/models/vehicle.py` with `VehicleProfile` (Pydantic).
- [x] `core/models/unit.py` with `Unit` (status, crew, equipment, current `LatLon`, `Route | None`, progress, live `remaining_eta`).
- [x] `data/vehicles/police/response_car.yaml`.
- [x] `data/vehicles/fire_rescue/rescue_pump.yaml`.
- [x] `data/vehicles/ambulance/dca.yaml`.

### 2.2 Vehicle statuses

- [x] `core/enums/unit_status.py` with all roadmap §4.2 statuses.
- [x] `UnitService.set_status` with a validated transition graph + `unit.status_changed` event.

### 2.3 Position integrator

- [x] `modules/vehicles/movement.py`: speed = routing engine's `estimated_speed_mps` per segment (already the min of road/vehicle/response).
- [x] Great-circle arc-length interpolation along segment geometry.
- [x] `on_scene` transition when route is complete — fires exactly once.
- [x] `modules/simulation/clock.py`: fixed 100 ms tick on a worker thread with pause / 1× / 2× / 4× / 8× speeds; registers direct handlers (movement) and publishes a `simulation.tick` topic.

### 2.4 ETA recomputation

- [x] `Unit.remaining_eta` sums remaining segments from progress (tested — monotonically shrinks).
- [x] `MovementIntegrator` publishes `VehiclePosition` events carrying live ETA; map window consumes them to rebuild the vehicles GeoJSON.

### Phase 2 verification

- [x] Unit tests: synthetic 3-segment route, distance-in-10-s, mobilising→en_route→on_scene transitions, position events emitted, remaining-ETA shrinks.
- [x] 15 tests pass; ruff clean; mypy strict clean.

---

## Phase 3 — Stations and minimal dispatch loop (roadmap Stage 3 + partial 5) ✅

**Goal — hit: the roadmap's first major milestone.** A unit at a station is assigned an incident, routes to it, and reports arrival through the shared API.

- [x] Three real York stations authored: `data/stations/police/york_fulford.yaml` (Fulford Rd, 8 units), `data/stations/fire_rescue/york_clifford.yaml` (Clifford St, 5 units), `data/stations/ambulance/york_hazel.yaml` (Hazel Ct, 6 units) — **19 units in total** across the vehicle catalogue.
- [x] `Station` Pydantic schema with location/facilities/units; `Incident` runtime dataclass; `IncidentStatus` enum; typed event payloads (`IncidentCreated`, `IncidentUpdated`, `StationRegistered`, `DispatchAssigned`, `RouteAssigned` with `geometry_coords`).
- [x] `StationService` with `load_all`, `register`, `get_station_units`, `get_available_resources`, `get_nearest_station(point, service)`, `get_nearest_available_units(point, service, n)` — loads YAMLs, instantiates each declared unit in `UnitService` at the station's lat/lon in `AVAILABLE` status, emits `station.registered`.
- [x] `IncidentService` with `create / get / all / set_status / attach_unit` — auto-assigns `INC-NNNN` ids and fires `incident.created` / `incident.updated` events.
- [x] `DispatchService.assign_unit(incident_id, unit_id)`: validates `AVAILABLE`, calls `GISService.calculate_route` with the unit's vehicle profile and the incident's response level, snaps the unit to the route origin, drives the full status chain `AVAILABLE → ASSIGNED → MOBILISING` (movement integrator takes it `→ EN_ROUTE → ON_SCENE`), attaches the unit to the incident, publishes `dispatch.assigned` and `route.assigned`.
- [x] `DispatchService.dispatch_nearest(incident_id, service)` — convenience over `get_recommended_units(…, n=1)` + `assign_unit`.
- [x] Application boot order wires the full chain: GIS → UnitService → SimulationClock → MovementIntegrator → StationService (loads 19 units) → IncidentService → DispatchService.
- [x] Control-room `MainWindow`: left dock = `StationPanel` tree (stations → units with live-colour status column), bottom dock = `OperationalLog` (timestamped feed of station / incident / dispatch / unit events), top toolbar = three colour-coded "Dispatch nearest …" actions. Map-click stages an incident location; a service button turns it into an incident + dispatch call.

### Phase 3 verification (milestone acceptance) ✅

- [x] `tests/test_dispatch_milestone.py`: boot Application, create police incident near Clifford's Tower, `dispatch_nearest`, advance the sim clock, assert the full status transition chain is observed, the vehicle emits ≥5 position events, the final location is within 150 m of the target, and the incident is `RESOURCED`.
- [x] **48 tests passing**, ruff clean, strict mypy clean on 50 source files.
- [x] Manual smoke: `uv run bluewtach-999` opens the control room; station tree shows all 19 units; clicking the map stages a pin; "Dispatch nearest police" routes a Fulford Rd unit to the click; operational log prints the dispatch + status timeline; the route and the moving vehicle render on the Leaflet map.

---

## Phase 4 — Calls and incidents (roadmap §6 + §16) ✅

**Goal:** turn incidents from bare lat/lon markers into rich, YAML-driven
call simulations. The player is no longer a one-click dispatcher — they
take a call, gather information under uncertainty, classify the incident,
and watch it evolve after resources are mobilised.

### 4.1 Tasks

- [x] **42 calls authored** (14 per service) across `data/calls/`.
  Original 12 plus the Phase-18 expansion:
  - **Ambulance** (14): cardiac arrest, chest pain, stroke, fall
    (elderly), RTC motorcycle vs car, overdose, maternity (imminent
    delivery), paediatric seizure, anaphylaxis, mental-health crisis
    on a bridge, asthma attack, diabetic hypo, assault head-injury,
    sepsis (frail elderly).
  - **Fire & rescue** (14): kitchen fire (persons reporting),
    RTC dual carriageway, vehicle fire, water rescue, commercial
    high-street fire, hazmat tanker spill, lift rescue, moorland
    wildfire, chimney fire, flood rescue, barn fire, person at
    height, industrial fire with LPG exposure, fuel-spill RTC.
  - **Police** (14): domestic weapons, missing person, suspicious
    vehicle, welfare check, burglary in progress, pub fight,
    shoplifting, firearms sighting, fatal RTC, drunk & disorderly,
    theft of motor vehicle, s.136 bridge crisis, hate crime,
    failing-to-stop pursuit.
- [x] `core/models/call.py` — Pydantic `Call`, `CallQuestion`,
  `CallAnswer`, `IncidentStage`, `StageEffect`, `CallerProfile`,
  `CallDispatch`.
- [x] `core/enums/caller_behaviour.py` and `core/enums/call_status.py`.
- [x] Extended `Incident` with `call_id`, `stage_id`, `stage_started_at`,
  `gathered_info`, `transcript`, `escalation_history`,
  `additional_resources_required`.
- [x] `modules/calls/service.py` — `CallService` with `load_catalogue`,
  `start_call`, `available_questions`, `submit_answer` (applies caller
  behaviour error rate + priority overrides), `complete_call`,
  `abandon_call`. Emits `call.started`, `call.answered`, `call.completed`.
- [x] `modules/incidents/progression.py` — per-tick driver wired into
  `SimulationClock.on_tick` that advances each incident through its
  authored stages when duration elapses and triggers (subsets of
  `gathered_info`) are satisfied; applies priority / response-level
  overrides and queues additional required resources; emits
  `incident.escalated`.
- [x] `ui/call_window.py` — standalone window: transcript panel,
  available-question buttons grouped per question, live gathered-info
  panel, caller-behaviour badge, "Take next call" / "Classify &
  release" / "Abandon" footer.
- [x] Dispatch Console gained a **Active calls** KPI tile, a "Take
  next call" toolbar action (Ctrl+N), and a Windows menu entry for the
  Call window (Ctrl+4).
- [x] Incident Detail window gained a live **Call transcript** section
  updating on `call.answered` events.
- [x] Operational Log window now surfaces `CALL` (started/completed)
  and `ESCALATE` categories alongside the existing stream.

### 4.2 Verification

- [x] `tests/test_call_catalogue.py` — all 12 YAMLs validate; unique
  ids; each service has at least 3 calls; each call has ≥1 question
  with ≥1 answer and ≥1 recommended vehicle category.
- [x] `tests/test_call_service.py` — catalogue loads expected calls;
  `start_call` creates an incident with opening-line transcript;
  `submit_answer` merges info and fires events; priority overrides
  apply; `available_questions` shrinks after each answer;
  `complete_call` emits event and keeps the incident `OPEN` for dispatch.
- [x] `tests/test_incident_progression.py` — stage holds until duration
  elapsed; advances when duration + trigger both met (with the
  priority upgrade and additional-resource queueing applied); stays
  put when the trigger isn't satisfied.
- [x] **70 tests passing** (up from 48), ruff clean, strict mypy clean
  on 62 source files.
- [x] Manual smoke: `uv run bluewtach-999` → **Take next call** → pick
  a scenario → answer two or three questions (transcript + gathered-info
  panel update live, priority badge changes) → **Classify & release** →
  incident appears in the queue → **Dispatch nearest** → unit routes
  and arrives → let the sim clock advance to see progression stages
  escalate into the Operational Log as `ESCALATE` lines.

---

## Phase 5 — Response levels, priorities and Bluewatch service codes (roadmap §5 + §7 + §8)

**Goal:** make the dispatch decision *data-driven and realistic*. A call
no longer ends with "pick any unit" — it produces a recommended resource
list derived from priority × service code × capability tags, surfaced in
the UI as a "Suggested dispatch" panel.

**Scope**

- **Priority system** — P1–P5 configurable per service, with per-priority
  response-level defaults and target response times. Flagged in-UI as
  Bluewatch gameplay priorities, not statutory codes.
- **Bluewatch colour codes** — `AMB RED`, `FIRE ORANGE`, `POL PURPLE` etc.
  Every colour explicitly labelled fictional ("Bluewatch classification —
  not a real UK dispatch code") both in YAML and on every UI badge.
- **Code catalogue** per service with recommended resources per code and
  per priority band. A call's `recommended_resources` list seeds this but
  the catalogue is the source of truth.
- **Dispatch recommendations.** `DispatchService.recommend(incident)`
  returns a scored list of (unit, estimated_eta, match_quality) tuples
  that the UI renders as a suggestion list with one-click assign.

### 5.1 Tasks

- [x] `data/config/priorities.yaml` — P1–P5 definitions with default
  response levels and target attendance times.
- [x] `data/codes/{police,fire_rescue,ambulance}/*.yaml` — the colour code
  catalogue (yellow/orange/red/purple per service, per roadmap §8).
- [x] `core/models/service_code.py` — Pydantic schemas for codes and
  priority bands.
- [x] `modules/dispatch/recommendations.py` — scoring function:
  capability match × travel-time ETA × crew available. Returns
  `list[DispatchRecommendation]`.
- [x] Extend `DispatchService` with `recommend(incident_id, service?)`
  and a `assign_recommended(incident_id, n=1)` convenience.
- [x] Extend `Incident` with `code: str | None` and `priority: Priority`
  enum (upgrade from free string).
- [x] `ui/suggestion_panel.py` — docked right pane of the Dispatch Console
  showing the top-N recommendations for the currently selected incident,
  each a one-click button.
- [x] Add a colour-code badge next to every incident ID in the queue and
  on the Incident Detail window, with a tooltip stating "Bluewatch
  classification — not a real UK dispatch code".

### 5.2 Verification

- [x] `tests/test_code_catalogue.py` — every code YAML validates and
  references at least one vehicle `category` that exists in the fleet.
- [x] `tests/test_recommendations.py` — on a synthetic three-station
  pool, `score_units()` returns the unit whose capability tag set
  covers the code's requirements with the best ETA; ties broken by
  cheapest annual-running-cost deterministically; crew-gate drops
  uncrewed units.
- [x] **81 tests passing** (up from 70), ruff clean, strict mypy
  clean on 68 source files.
- [ ] Manual smoke: take a call, classify as FIRE RED, confirm the
  suggestion panel ranks the nearest rescue pump + ALP ahead of a
  response car.

---

## Phase 6 — Service grades and incident command (roadmap §9)

**Goal:** add the operational layer real UK services use on top of the
Bluewatch colour codes — per-service response grades, and a formal
incident-command structure for large or protracted jobs.

**Scope**

- **Per-service grades.** Police (Grade 1/2/3/Resolution-Without-
  Attendance), Ambulance (clinical Categories 1–5), Fire (initial / make
  pumps N / make aerials N / major incident). All configurable in YAML
  so forces/trusts can run their own.
- **Incident command (ICS).** Any incident at priority P1 or with the
  `major_incident` flag spawns an `IncidentCommand` object with an
  assigned commander, staging area location, operational sectors, and
  resource commitment ledger.
- **Multi-agency coordination.** A single incident may have independent
  command structures per service (Silver / Bronze / Gold terminology
  configurable), all surfaced in one view.

### 6.1 Tasks

- [x] `data/service_grades/{police,ambulance,fire_rescue}.yaml` with each
  service's own grade definitions, driving behaviour mapping and target
  response times.
- [x] `core/models/service_grade.py` — Pydantic schema; integrates with
  the existing response-level system (a grade *implies* a response
  level but adds extra service-specific semantics).
- [x] `core/models/incident_command.py` — `IncidentCommand`,
  `CommandSector`, `StagingArea`, `ResourceCommitment`.
- [x] `modules/incidents/command.py` — spawn/attach ICS on priority
  threshold (or `major_incident` grade), nominate the first on-scene
  unit as commander (full senior-rank selection waits for Phase 7),
  track resource commitment at the service level.
- [x] Extend `DispatchService` with `declare_major_incident(incident_id)`
  and `request_additional_resources(incident_id, resource_type, qty)`.
- [x] `ui/incident_command_window.py` — opens from an Incident Detail
  "Command" button; shows commander, staging, resource-commitment
  ledger, and a "Request additional resources" form.
- [x] Teach the Operational Log to format command events distinctively
  (`COMMAND` category, boxed).

### 6.2 Verification

- [x] `tests/test_service_grades.py` — every grade YAML validates and
  maps cleanly onto an existing `ResponseLevel`; every service carries
  at least one `major_incident` grade.
- [x] `tests/test_incident_command.py` — declaring major incident spawns
  a command object, a P1 incident auto-declares on first on-scene, the
  first on-scene unit becomes commander, requesting additional
  resources fires `dispatch.additional_requested` and surfaces in the
  ledger.
- [x] **92 tests passing** (up from 81), ruff clean, strict mypy clean
  on 71 source files.
- [ ] Manual smoke: open a P1 call, classify, confirm an incident-
  command window becomes available with the on-scene unit nominated as
  commander.

---

## Phase 7 — Personnel and crew (roadmap §10)

**Goal:** vehicles stop being first-class dispatchable units. From this
phase onward, a unit is only "available" if its *crew* meets the
vehicle's minimum spec — skill-set *and* numbers. Players gain visible
pressure around shift gaps, specialists on leave, and fatigue.

**Scope**

- **Personnel model.** Each person has a rank, a service, a home station,
  qualifications, experience level, a current shift, and a current
  assignment (off / station / unit / incident).
- **Crew requirements as gating constraint.** When `DispatchService`
  evaluates a unit, it checks `unit.crew` against
  `vehicle_profile.crew_requirements.minimum` *and*
  `.qualifications_required`. A unit missing any becomes UNAVAILABLE.
- **Shift patterns** behind a feature flag (`config.simulation.shifts: on`).
  Day/night/4-on-4-off patterns pre-populated in YAML; the simulation
  clock promotes/demotes personnel on shift change.
- **Fatigue** optional: hours-on-duty counter; past a threshold the
  person generates a flag that dispatch surfaces.

### 7.1 Tasks

- [x] `core/enums/rank.py` — rank enums per service (PoliceRank
  PC/PS/PI/PCH/PSU/PCS/PACC, FireRank FF/LFF/CM/WM/SM/GM/AM,
  AmbulanceRank ECSW/TECH/NQP/PM/SPM/APP/OC) with a shared
  `SENIORITY` weight map.
- [x] `core/models/personnel.py` — `Person`, `Qualification`,
  `ShiftPattern`, `Fatigue`, `PersonnelRoster`.
- [x] `data/personnel/{police,fire_rescue,ambulance}/*.yaml` — **85
  personnel across 7 stations**, sized so each housed vehicle class can
  be crewed to its `minimum` from on-duty staff.
- [x] `modules/personnel/service.py` — `PersonnelService` with
  `load_all`, `on_duty(station_id, service)`,
  `assign_to_unit(unit_id, person_ids)`, `release_from_unit(unit_id)`,
  `add_qualification` / `remove_qualification`, `set_on_duty`.
  Rebuilds the unit's `crew` role-count dict whenever assignments
  change so the existing crew-gate works unchanged.
- [x] Extended `Unit` with `effective_status` and
  `unavailability_reason` properties. Taught `DispatchService.recommend`
  and `StationService.get_nearest_available_units` to filter on
  `effective_status` so short-crewed units drop out of the pool.
- [x] `modules/simulation/shift_clock.py` — `ShiftClock` that advances
  fatigue hours every tick and (behind an `enabled` flag) rotates
  personnel on/off duty against their `ShiftPattern`.
- [x] `ui/personnel_window.py` — filterable roster table (service /
  station / duty); double-click toggles on-duty.
- [x] Extended the Resources window detail pane's *Crew* row to name
  the people currently on the unit, their rank and any
  `unavailability_reason` in red.

### 7.2 Verification

- [x] `tests/test_personnel_catalogue.py` — every roster YAML validates
  and every station carries enough on-duty staff to crew at least one
  of each vehicle class it houses.
- [x] `tests/test_crew_gating.py` — units with no `minimum` stay
  available; a short crew flips `effective_status` to `UNAVAILABLE`
  with a readable reason; personnel assignment restores it; sending a
  crew member off-duty flips it again; removing a required
  qualification drops that person's role count.
- [x] **106 tests passing** (up from 92), ruff clean, strict mypy clean
  on 77 source files.
- [ ] Manual smoke: open the Personnel window, send a required-
  qualification holder off-shift, watch the corresponding unit go
  unavailable in the Resources tree.

---

## Phase 8 — Communications and radio (roadmap §11)

**Goal:** add the structured radio traffic layer that a real control room
sees as the primary interface to its units. Today the Operational Log is
a debug stream — Phase 8 produces a formal, categorised radio feed that
*is* the operational record.

**Scope**

- **Message model.** `RadioMessage` with `timestamp`, `from`, `to`,
  `channel`, `message_type` (status / request / information /
  acknowledgement / emergency), `text`, `status_change?`.
- **Automatic radio.** Every unit-status transition produces a radio
  message in the unit's voice ("Yankee 1, en route INC-0014").
- **Manual composition.** Dispatcher types / picks canned phrases, selects
  the target unit (or all-units broadcast on a channel), sends.
- **Channels.** A list of channels per service; units default to their
  service's primary; multi-agency incidents use a shared channel.
- **Priorities.** Emergency ("urgent assistance", "officer down",
  "firefighter in distress") colour-coded and surface a modal alert.

### 8.1 Tasks

- [x] `core/enums/message_type.py`, `core/enums/radio_channel.py`.
- [x] `core/models/radio_message.py` — Pydantic
  `RadioMessage` + `StatusChangePayload`, including a
  `display()` helper and `is_emergency` property.
- [x] `modules/communications/service.py` — `CommunicationsService`
  with `send(message)`, `log(channel, from_unit, text, …)`,
  `all()`, `messages_for_unit`, `messages_on_channel`,
  `messages_for_incident`. Auto-numbers messages `RAD-NNNNN`.
- [x] Subscribes to `TOPIC_UNIT_STATUS_CHANGED` and emits a
  templated radio message per transition
  (e.g. `POL-YRK-01 en route to INC-0014`).
- [x] `ui/radio_window.py` — channel-filterable log, canned-phrase
  buttons, target-unit selector, compose row. Styled TETRA-ish
  (monospaced, high-contrast, emergency rows prefixed `>>>`).
- [x] "Radio" button on each Incident Detail window that opens the
  radio window filtered to that incident's traffic; Ctrl+7 opens
  an un-filtered feed from the Dispatch Console.
- [x] Modal `QMessageBox.critical` alert for emergency-priority
  messages.

### 8.2 Verification

- [x] `tests/test_communications.py` — a status transition produces
  exactly one radio message with the right template; the full
  ASSIGNED → MOBILISING → EN_ROUTE → ON_SCENE lifecycle fires four
  messages in order; a manually-sent emergency message fires
  `radio.emergency`; channel / unit / incident filter views return
  the expected slices.
- [x] **110 tests passing** (up from 106), ruff clean, strict mypy
  clean on 82 source files.
- [ ] Manual smoke: dispatch three units, confirm the radio feed shows
  their status transitions as individual messages; send a manual
  acknowledgement, confirm it appears correctly timestamped.

---

## Phase 9 — Simulation engine hardening (roadmap §12)

**Goal:** turn the current clock into a production-grade simulation
engine: deterministic for tests and replays, scriptable for scheduled
events, prepared for the traffic/weather modifiers coming in Phase 11.

**Scope**

- **Deterministic mode.** A seedable RNG threaded through everywhere
  stochastic (caller behaviour, incident progression jitter, future
  traffic variation). Default seed in config; tests override.
- **Replay recorder.** Capture every event the bus publishes (plus a
  per-tick snapshot at a configurable interval) to a JSONL file in
  `user_data_dir/replays/`. Load a replay back and step through it in
  the UI as a read-only observer.
- **Scheduler.** `ScheduledEvent` model — time-of-day or elapsed-seconds
  triggers that fire bus events (e.g. `incident.generated` from a
  campaign script in Phase 13, shift changes from Phase 7).
- **Tick instrumentation.** Per-tick metrics (events emitted, handlers
  run, wall-clock vs sim-clock drift) exposed as a `/__diag__` Qt
  dialog for debugging.
- **Time controls** expanded: pause / resume / speed / step-one-tick /
  seek-replay-to-time. Keyboard shortcuts in the Dispatch Console.

### 9.1 Tasks

- [x] `modules/simulation/rng.py` — `SimulationRng` facade over
  `random.Random(seed)`: `random/uniform/randint/choice/choices/gauss/roll`,
  monotonic `call_count`, `snapshot()` / `restore()` round-trip, and
  `spawn(label)` deriving a stable child seed via SHA-256 so every
  subsystem can take an independent stream off the parent seed.
  Wired as `app.rng` at bootstrap.
- [x] `modules/simulation/replay.py` — `ReplayRecorder` subscribing to
  a configurable topic allow-list (default: every effect topic on the
  bus) and writing one JSONL line per event with canonical payload
  serialisation (Pydantic → `model_dump(mode="json")`, dataclass →
  `asdict`, enum → `.value`, datetime → ISO, unknown → `repr`); each
  line carries `seq`, `t` (round-6 sim-seconds), `topic`, `payload`.
  `ReplayPlayer` loads the JSONL and exposes `step_once` /
  `step_to(sim_s)` / `step_all` on its own `EventBus` — replay is
  read-only, kept off the live bus.
- [x] `modules/simulation/scheduler.py` — `Scheduler` with a time-ordered
  min-heap, deterministic tie-breaks (insertion order), `schedule(topic,
  payload, in_s=…/at_sim_s=…, repeat_every_s=…, tag=…)`, `cancel`,
  `pending`, `reset`, `bind_to_clock(register)`. Driven by sim-seconds
  the caller passes in (no wall clock).
- [x] Extended `SimulationClock` with `step_once()` (one default-interval
  tick, honours the current speed multiplier), `seek_to(sim_s)` that
  advances to an absolute sim-time in one synthetic tick (rejects
  backward seeks), and a `metrics` property returning a `TickMetrics`
  snapshot — tick count, elapsed sim-s, last sim-dt, last wall-ms,
  wall/sim ratio, Σ handler runs, and 100-sample rolling means.
- [x] `ui/diagnostics_dialog.py` — Ctrl+Shift+D live dialog reading the
  metrics snapshot 10×/s plus scheduler pending-event count and RNG
  call total.
- [x] Dispatch Console keyboard map: `Space` pause/resume (restores
  the prior speed), `1..5` set speed (paused/1×/2×/4×/8×), `.` step
  one tick, `Ctrl+Shift+D` diagnostics.
- [x] File menu: `Start replay recording…` picks a JSONL path and
  wires a `ReplayRecorder` to the live bus; `Stop replay recording`
  closes the handle; `Open replay…` launches `ui/replay_viewer.py` —
  a read-only viewer with Step / Seek-to-t / Play-pause / Rewind.

### 9.2 Verification

- [x] `tests/test_determinism.py` — two scenarios driven by the same
  seed produce byte-identical JSONL under `ReplayRecorder` + the
  scheduler + an RNG-built payload (choice / randint / gauss);
  different seeds diverge; `snapshot`/`restore` round-trips the
  stream; `spawn("traffic")` is label-stable and label-unique.
- [x] `tests/test_replay.py` — `canonical_payload` handles
  enum/dataclass/LatLon; recorder-then-player round-trips three
  canonical events in order; `step_to(sim_s)` fires exactly the
  events at or before the cutoff; recorder honours the topic
  allow-list.
- [x] `tests/test_scheduler.py` — event at `+60s` fires on tick 600
  (dt = 0.1 s, cumulative = 60.0 s) and never before; repeating
  events fire on cadence; `cancel` prevents firing; scheduling in
  the past raises; schedules missing both `at_sim_s` and `in_s`
  raise; same-trigger events fire in insertion order.
- [x] **124 tests passing** (up from 110), ruff clean, strict mypy
  clean on 87 source files.
- [ ] Manual smoke: start the app, press `space` to pause, `.` to step
  single ticks, watch the Diagnostics dialog. Open a saved replay and
  seek to the point a unit went on-scene.

---

## Phase 10 — Multi-window UI polish (roadmap §13)

**Goal:** turn the current fixed Dispatch Console + sibling-window
scaffold into a user-configurable, theme-aware control-room UI that
people can tailor to their workflow and workstation. Nothing new
*functionally* — this is the finish-work pass where muscle memory,
typography, accessibility and persisted layout take over from the
default Qt look.

**Scope**

- **Persisted docking layout.** `QMainWindow.saveState` /
  `restoreState` wired through `QSettings` under
  `platformdirs.user_config_dir("bluewatch-999")/ui.ini`. Each window
  remembers its geometry, which docks are shown, and the splitter
  positions.
- **Per-window toolbars.** Every sibling window gets a small Qt
  toolbar at the top: common actions (pin, close, focus incident,
  open related window) accessible without going via the menu bar.
- **Theme engine.** `ui/theme.py` becomes data-driven: themes live in
  `data/config/themes/<name>.yaml` (dark-grid default, light-grid,
  high-contrast, monochrome). A `View → Theme` menu switches at
  runtime; the choice persists via `QSettings`.
- **Accessibility pass.** Real tab order on every window, keyboard
  shortcuts for every dispatch action, screen-reader-friendly
  `accessibleName` / `accessibleDescription` on status and priority
  widgets, text scaling via `View → Zoom`.
- **Icon set.** Replace the emoji / plain-text buttons on the
  toolbars with a monochrome SVG icon set under `resources/icons/`,
  tinted per theme.
- **Workspace presets.** A `Workspace` menu with "Default", "Big
  map", "Call-heavy" and user-saved presets, each saving and
  restoring the complete layout state as one atomic operation.

### 10.1 Tasks

- [x] `app/ui_settings.py` — namespaced `QSettings` wrapper with
  typed accessors: `save_layout`/`load_layout`,
  `save_geometry`/`load_geometry`, `set_theme`/`theme`,
  `set_zoom`/`zoom`, `save_open_windows`/`open_windows`, plus a
  workspace preset store (JSON files under
  `platformdirs.user_config_dir("bluewatch-999")/workspaces/`:
  `save_workspace`, `load_workspace`, `list_workspaces`,
  `delete_workspace`). Corrupt stored values degrade to the default.
- [x] `DispatchConsole` restores geometry + state from `UiSettings`
  in `__init__` (with a stable `setObjectName("DispatchConsole")`)
  and persists both from `closeEvent`.
- [x] Re-wrote `ui/theme.py` around a `Theme` Pydantic model and a
  `ThemeManager` that loads the YAML, rebuilds the Qt stylesheet via
  `build_stylesheet(theme, zoom=…)`, refreshes the legacy flat
  colour constants + `SERVICE_COLOURS`/`STATUS_COLOURS` lookup dicts,
  and publishes `theme.changed` on the event bus. Baked-in dark
  fallback keeps imports safe when the YAML catalogue is missing.
- [x] `data/config/themes/{dark,light,high_contrast,monochrome}.yaml`
  authored — each a full palette (surface / text / accent / status /
  priority / service). `high_contrast` runs at 13pt.
- [x] `ui/window_toolbar.py` — shared `WindowToolbar` with pin-on-top
  (toggles `Qt.WindowStaysOnTopHint` and reshows) and focus (raise +
  activateWindow). Caller-supplied actions get tinted icons too.
- [x] `resources/icons/*.svg` — pin, close, focus, pause, play, step,
  radio, command, personnel, map, incident, station, call. Each SVG
  uses a `{{color}}` token that `ui/icons.py`'s `IconFactory`
  substitutes at render time; a (name, colour, size) LRU cache keeps
  retints cheap.
- [x] `View → Theme` submenu lists every shipped theme and calls
  `ThemeManager.set_theme`. `View → Zoom In/Out/Reset` on
  `Ctrl+=` / `Ctrl+-` / `Ctrl+0` scales the font ramp via the theme
  manager, persists through `UiSettings`.
- [x] `Workspace → Save As…` / `Reset layout` / `Apply <name>` —
  workspaces persist theme id, zoom, base64-encoded geometry + state
  in the user-config workspace store.
- [x] Dispatch Console sets `accessibleName` ("Bluewatch Dispatch
  Console") and `objectName` so layout persistence is stable.

### 10.2 Verification

- [x] `tests/test_ui_settings.py` — namespaced `UiSettings` fixture
  round-trips layout bytes, geometry, theme id, zoom, open-window
  list, and workspace JSON; corrupt layout / zoom values fall back
  to the default; workspace delete works.
- [x] `tests/test_theme_catalogue.py` — every shipped theme YAML
  parametrised-loads; every palette key is a `#rgb[a]` hex;
  `dark/light/high_contrast/monochrome` all present;
  `Theme.priority_for` / `service_for` / `status_for` lookups work;
  `build_stylesheet` embeds the palette and respects
  `base_font_size_pt`.
- [x] `tests/test_accessibility_names.py` — every required SVG icon
  ships; every SVG carries the `{{color}}` token; `ThemeManager`
  refreshes module-level colour constants and lookup helpers on
  switch; a missing theme id falls back to the baked-in dark theme.
- [x] **141 tests passing** (up from 124), ruff clean, strict mypy
  clean on 92 source files.
- [x] Cross-thread UI delivery fix: added `ui/qt_bus.py` with a
  main-thread `QObject` deliverer. Every `_qt_deliver` thunk now
  routes callables through `qt_bus.qt_deliver`, which emits a
  Qt signal from any thread and relies on Qt's auto-queued
  connection to run on the GUI thread. The previous
  `QTimer.singleShot(0, fn)` approach dropped every event
  published from the simulation worker thread — the visible
  symptom was units stuck at `mobilising` because
  `MOBILISING → EN_ROUTE → ON_SCENE` transitions fire on that
  thread.
- [x] Event-bus + sim-clock resilience: one raising subscriber no
  longer blocks the rest of the fanout; one raising direct tick
  handler no longer blocks the remaining handlers nor the
  `simulation.tick` publish; the sim worker thread survives bad
  ticks. Covered by `tests/test_event_bus_resilience.py` and
  `tests/test_qt_bus_cross_thread.py` (cross-thread delivery
  marshals onto the main thread; headless fallback runs
  directly).
- [x] **147 tests passing** (up from 141), ruff clean, strict mypy
  clean on 92 source files.
- [ ] Manual smoke: resize windows, close the app, restart — exact
  same layout; switch to high-contrast mode, every status badge
  still legible; Ctrl+= twice, every panel scales cleanly.

---

## Phase 11 — Traffic, weather and closures (roadmap §14)

**Goal:** make the road network live. Edge speeds vary with
time-of-day traffic, weather affects braking distance and visibility,
and dispatch has to work around temporary road closures and planned
diversions. Phase 9's scheduler is the trigger; Phase 11 is the
effects layer.

**Scope**

- **Edge modifiers.** Every routing edge gets a dynamic
  `speed_multiplier` and `blocked` flag. The default is 1.0 and
  False; the simulation layers one or more `EdgeModifier` objects on
  top each tick and the routing engine consults the effective
  values. Modifiers are composable and carry an `expires_at`.
- **Traffic model.** A coarse tile-grid (or Voronoi over junctions)
  generates a time-of-day congestion multiplier per edge, driven by
  a diurnal profile in `data/config/traffic.yaml`. Rush-hour
  arterials slow to 0.4× their free-flow speed; residential streets
  barely change.
- **Weather model.** `data/config/weather.yaml` defines regimes
  (clear, drizzle, heavy_rain, snow, fog). Regimes alter vehicle
  deceleration, visibility (future lighting effects) and routing
  preferences (avoid flood-prone edges). A `WeatherService` steps
  regimes under scheduler control.
- **Live closures.** `DispatchService.close_road(edge_id, until=…)`
  and `reopen_road(edge_id)` publish closure events; the routing
  engine refuses edges flagged blocked and re-routes active units
  whose current route crosses one.
- **Scenario triggers.** Scheduled events (Phase 9) can push a
  weather regime change, a closure, or a traffic spike at runtime
  — the hooks every campaign will want.

### 11.1 Tasks

- [x] `core/models/edge_modifier.py` — `EdgeModifier`
  (speed_multiplier, blocked, expires_at, reason, source, payload)
  with `edge_key_str` / `edge_key_from_str` helpers.
- [x] `modules/gis/edge_modifiers.py` — `EdgeModifierService` with
  `add` / `remove` / `active_for` / `effective_speed_multiplier` /
  `is_blocked` / `on_tick`. Composes multiple modifiers (speed
  multiplies, blocked is OR), expires at the tick that crosses
  `expires_at_sim_s`, publishes `road.modifier_added/removed/expired/
  closed/opened`.
- [x] Taught `routing_networkx` to multiply each edge's achievable
  speed by `effective_speed_multiplier`, skip blocked edges, and
  apply the traffic + weather multipliers at weight-computation
  time. Same multipliers flow into the segment's
  `estimated_speed_mps` so the ETA shrinks correctly.
- [x] `modules/traffic/service.py` — `TrafficService` with a
  data-driven diurnal profile (`data/config/traffic.yaml`). Samples
  the current sim-hour on every `on_tick` and publishes
  `traffic.hour_changed`. Rush-hour arterials drop to 40% of
  free-flow.
- [x] `modules/traffic/weather.py` — `WeatherService` loads
  `data/config/weather.yaml`; `set_regime` publishes
  `weather.changed`; speed + deceleration multipliers surface
  through the routing engine.
- [x] `DispatchService.close_road(edge_key, until_sim_s, reason)` /
  `reopen_road(modifier_id)` plus a `_reroute_units_crossing` hook
  that recomputes any unit whose current route touches the
  newly-blocked edge.
- [ ] `ui/map_assets/bridge.js` — render active closures as red
  polylines and weather regime as a corner badge. (Deferred;
  surfaces in a later UI polish pass alongside the traffic
  debug panel.)
- [ ] `ui/traffic_window.py` — debug panel with current weather
  regime, active closures and slow-down histogram. (Deferred.)

### 11.2 Verification

- [x] `tests/test_edge_modifiers.py` — add/lookup, multiplier
  composition, blocked-OR semantics, expiry at the exact tick,
  `road.opened` fires on removal of a blocking modifier.
- [x] `tests/test_traffic_profile.py` — shipped catalogue loads,
  08:00 motorway + 17:00 primary both drop < 0.6, 03:00 free-flow
  stays 1.0, `TrafficService` samples the correct hour from
  sim-time and only publishes `traffic.hour_changed` on hour
  boundaries; weather catalogue loads and `set_regime` mutates the
  speed / deceleration multipliers.
- [x] `tests/test_closure_reroute.py` — closing an edge on a live
  route reroutes the unit so the blocked edge is gone from the
  new segment list; `reopen_road` clears the modifier and the
  unit arrives normally.
- [x] **179 tests passing** (up from 147), ruff clean, strict mypy
  clean on 113 source files.
- [ ] Manual smoke: open the map, close the main arterial, dispatch
  across town, watch the route hop onto side streets live.

---

## Phase 12 — Clinical pathways, hospital destinations and custody

**Goal:** turn an ambulance call from "arrive on scene, incident
done" into the real UK clinical pathway — call triage into an
MPDS-style determinant, response category drops out, crew on-scene
assessment updates the presenting condition against a JRCALC-style
model, the specialist-pathway rules pick a destination (nearest ED
by default, fixed specialist destinations for major trauma, STEMI
and stroke), and a pre-alert goes out before the ambulance arrives.
The same phase models custody facilities for police the same way:
charging suites, cells, forensic bays.

Every clinical label here is a **Bluewatch classification — not real
UK clinical or custody code.** Names reference MPDS/AMPDS and
JRCALC for shape only.

**Scope**

- **Triage determinants.** Call keyword → MPDS-style determinant
  code (e.g. `10-D-1` cardiac arrest, `6-C-2` chest pain, `28-C-1`
  stroke, `17-B-3` falls — numbers are gameplay). Each determinant
  carries the response category (C1..C5 from Phase 6), the
  recommended vehicle categories, and the *provisional* condition
  tag the crew will carry on-scene.
- **On-scene assessment.** The crew (via the Incident Detail
  window) records a `ClinicalAssessment`: primary survey (ABCDE),
  observations (RR, SpO₂, HR, BP, GCS, pain, temp), presumptive
  diagnosis, pathway flag. The assessment supersedes the
  provisional condition from triage and drives destination
  selection.
- **Specialist pathways.** First-class YAML rule set keyed on
  condition: `major_trauma`, `STEMI`, `stroke`, `obstetric`,
  `paediatric_major`, `burns`, `mental_health`, `falls_frail`.
  Each rule declares a `destination_type` (nearest_ED,
  nearest_MTC, nearest_PCI, nearest_HASU, nearest_maternity,
  nearest_paeds_ED, nearest_MH_place_of_safety) plus
  must-have facility tags and a time window
  (e.g. `golden_hour_min: 60`).
- **Hospitals + facilities + capacity.** `Hospital` is a
  first-class YAML entity with location, catchment, a list of
  `HospitalFacility` records (ED, major-trauma centre bay, HASU
  stroke unit, cath lab / PCI, ITU, maternity, paediatric ED,
  burns, mental-health 136 suite). Each facility carries a
  capacity, current occupancy, mean turnaround minutes and a
  queue length. Occupancy ticks live as ambulances arrive and
  discharge; a facility at capacity reports a divert flag.
- **Pre-alert dialog.** Fired from the Incident Detail window
  once an assessment with a pathway flag exists. Walks the
  dispatcher through an ATMIST-style form (Age/sex, Time of
  onset/incident, Mechanism, Injuries/condition, Signs/obs,
  Treatment given) and emits `hospital.pre_alert` that the
  destination hospital receives — the UI badges the hospital
  panel accordingly.
- **Transport status chain.** `MovementIntegrator` gains a
  post-ON_SCENE flow: `on_scene → treating → packaged →
  en_route_hospital → AT_HOSPITAL → handover_complete →
  AVAILABLE`. The crew dialog drives the transitions; a cold
  campaign auto-transitions on configurable timers.
- **Custody facilities (police).** `CustodyFacility` modelled
  the same way: cells, charge suites, forensic examination
  bays, DP-ready interview rooms, each with capacity and
  turnaround. Police destination rules key on
  `arrest_reason`: `custody_standard`, `custody_vulnerable`
  (mental-health 136 suite), `custody_juvenile` (age-tagged
  cells), `custody_charge_direct`. `DispatchService.book_into_custody`
  routes the arresting unit to the nearest suitable suite with
  capacity.
- **Destination picker (shared).** One `DestinationService`
  with `select(patient_or_detainee, from_location)` that:
  1. Looks up the pathway (clinical or custody).
  2. Filters facilities by must-have tags.
  3. Drops any facility at capacity or on divert.
  4. Ranks the survivors by travel time via the routing engine,
     with a configurable penalty for facilities past 80%
     occupancy.
  5. Falls back to "nearest ED" / "nearest custody suite" when
     no specialist option survives, logging the fallback on the
     operational log.

**Non-goals for this phase**

- No helicopter HEMS routing — specialist pathway can note
  "HEMS recommended" but air assets land with later work.
- No hospital-staff model. Capacity is a bare integer counter;
  staffing lives in Phase 7's shadow and isn't modelled here.
- No inter-hospital transfer. One hop only.

### 12.1 Tasks

- [x] `core/enums/clinical.py` — `PathwayFlag` (major_trauma,
  STEMI, stroke, obstetric, paediatric_major, burns,
  mental_health, falls_frail, none), `FacilityType` (ED, MTC,
  HASU, PCI, ITU, maternity, paeds_ED, burns_unit, MH_136,
  custody_cell, custody_charge, forensic_bay) and `ArrestReason`.
- [x] `core/models/triage.py` — `TriageDeterminant` +
  `TriageCatalogue` with duplicate-code validation.
- [x] `core/models/clinical.py` — `Observations`,
  `ClinicalAssessment` (revisions, ABCDE flags, obs, pathway),
  `Patient`, `PreAlert`.
- [x] `core/models/pathway.py` — `SpecialistPathway` +
  `PathwayCatalogue` with per-flag destination facility type +
  fallback + optional golden-hour window.
- [x] `core/models/hospital.py` — `Hospital`, `HospitalFacility`
  (capacity, occupancy, mean turnaround, divert flag,
  utilisation/available properties), `HospitalLocation`.
- [x] `core/models/custody.py` — `CustodyFacility`,
  `CustodySuite` (accepts_reasons, accepts_juvenile), `Detainee`.
- [x] `data/triage/ampds/determinants.yaml` — 10 determinants
  (cardiac arrest, STEMI, stroke, major trauma/RTC, falls,
  maternity, mental health, burns, paediatric respiratory,
  breathing problems).
- [x] `data/pathways/clinical.yaml` — 8 pathways with
  destination facility, fallback and golden windows.
- [x] `data/hospitals/york/*.yaml` — York Hospital (ED, HASU,
  maternity, paeds ED, ITU); Leeds General Infirmary (ED, MTC,
  PCI, paeds ED, burns, ITU); James Cook (ED, MTC, PCI, HASU,
  maternity, ITU); Scarborough District (ED, HASU, maternity).
- [x] `data/custody/york/*.yaml` — Fulford Rd custody (cells,
  charge, 136 suite, forensic bay); Harrogate custody (cells,
  charge).
- [x] `modules/triage/service.py` — `TriageService` with
  `load`, `all`, `determinant(code)`, `match(text)` (acuity +
  longest-keyword preference).
- [x] `modules/hospitals/service.py` — `HospitalService.load_all`,
  `register`, `facilities_of(type)`, `admit`, `discharge`,
  `set_divert`. Publishes `hospital.admitted`,
  `hospital.discharged`, `hospital.divert`. Auto-flips divert on
  capacity hit.
- [x] `modules/custody/service.py` — `CustodyService.load_all`,
  `book(facility_id, reason, juvenile=…)` with fallback-to-cell,
  `release`. Publishes `custody.booked`, `custody.released`.
- [x] `modules/clinical/assessment.py` —
  `ClinicalAssessmentService.record` appends a new revision to
  the incident, runs `infer_pathway` (GCS ≤ 8 / airway / mechanism
  → major trauma; ST-elevation → STEMI; FAST+ → stroke) and
  mirrors the pathway flag onto the patient. Publishes
  `clinical.assessment_recorded`.
- [x] `modules/dispatch/destination.py` — `DestinationService`
  with `rank_hospitals` / `select_hospital` honouring the
  pathway's required facility + capacity + divert + occupancy
  busy-penalty, with fallback option tagged in the reason.
  Mirror `rank_custody` / `select_custody` keyed on arrest
  reason with fallback-to-cell.
- [x] Extended `Incident` with `patient`, `clinical_assessments`
  (list — append-only), `pre_alert`, `destination_hospital_id`,
  `destination_custody_id`, `arrest_reason`.
- [x] Extended `UnitStatus` with `TREATING`, `PACKAGED`,
  `EN_ROUTE_HOSPITAL`, `HANDOVER`, `TRANSPORTING_CUSTODY`,
  `AT_CUSTODY`, `BOOKED_OUT`, plus transitions in
  `UnitService._ALLOWED`.
- [x] `DispatchService.transport_to_hospital(unit_id)` picks the
  destination, routes there, walks the full
  `on_scene → treating → packaged → en_route_hospital →
  at_hospital → handover → available` chain, calls
  `HospitalService.admit`; `book_into_custody(unit_id)` mirrors
  for police.
- [x] `CallService.start_call` — ambulance calls now match the
  call's title + opening-line + summary + tags against the triage
  catalogue and seed `incident.patient` with the determinant's
  provisional condition + pathway flag + acuity; the triage code is
  stored on `incident.gathered_info["triage_code"]`. Police / fire
  calls are left untouched.
- [x] `ui/clinical_assessment_window.py` — ABCDE checkboxes + obs
  spinboxes (RR / SpO₂ / HR / SBP / GCS / pain) + presumptive /
  ST-elev / FAST / mechanism of injury. Records through
  `ClinicalAssessmentService.record`, re-renders the "latest"
  summary; opens from an "Assess" button on Incident Detail.
- [x] `ui/hospital_panel.py` — read-only table of every hospital's
  facilities with occupancy / utilisation / divert flag, refreshed
  live on `hospital.admitted` / `hospital.discharged` /
  `hospital.divert` (Windows → Hospitals / Ctrl+8).
- [x] `ui/custody_panel.py` — read-only table of every custody
  facility's suites with occupancy / capacity, refreshed live on
  `custody.booked` / `custody.released` (Windows → Custody /
  Ctrl+9).
- [ ] `ui/destination_dialog.py`, `PRE-ALERT` / `HOSPITAL` /
  `CUSTODY` Operational Log categories, pre-alert pipeline already
  lands through `ui/pre_alert_dialog.py`. _Destination dialog is
  polish — `DispatchService.transport_to_hospital` picks the
  destination automatically; a chooser surface comes later._

### 12.2 Verification

- [x] `tests/test_triage_catalogue.py` — shipped catalogue
  loads with unique codes; matcher returns the longest keyword
  on tied acuity; cardiac-arrest beats generic "arrest";
  keyword-less text returns `None`; pathway round-trips.
- [x] `tests/test_clinical_assessment.py` — GCS ≤ 8 → major
  trauma; ST-elevation → STEMI; FAST+ → stroke; mechanism
  tokens (fall from height, entrapment) → major trauma;
  assessments append-only, revisions monotonic, patient's
  pathway flag mirrors the latest revision.
- [x] `tests/test_destination_picker.py` — stroke routes to the
  HASU over a nearer non-HASU ED; major trauma bypasses local
  ED for an MTC; STEMI routes to PCI; LGI MTC full forces
  fallback to James Cook MTC; both MTCs full falls back to
  nearest ED with a `fallback ed` reason; custody vulnerable
  → 136 suite; custody standard → cell.
- [x] `tests/test_hospital_occupancy.py` — admit / discharge
  tick occupancy and fire events; hitting capacity flips the
  divert flag; discharging below capacity clears it; custody
  book fires `custody.booked`.
- [x] `tests/test_transport_status_chain.py` —
  `transport_to_hospital` walks STEMI from on-scene through
  the full chain, finishes AVAILABLE, bumps LGI's PCI
  occupancy by one; `book_into_custody` routes the arresting
  unit to Fulford Rd and clears to AVAILABLE.
- [x] `tests/test_call_triage_seed.py` — cardiac arrest, stroke
  and a police call confirm the hook seeds the patient only for
  ambulance calls and only when a determinant matches.
- [x] **179 tests passing** (up from 147), ruff clean, strict
  mypy clean on 113 source files.
- [ ] **Manual smoke:** take a stroke call → provisional
  condition `stroke` from triage → dispatch → crew arrives →
  "Assess on scene" sets FAST-positive → destination picker
  nominates York Hospital's HASU → "Send pre-alert" posts the
  ATMIST → unit routes to York Hospital → occupancy ticks up.
- [ ] **Manual smoke (custody):** officer dispatched to a
  violent-offender call → on-scene arrest flag →
  `book_into_custody` → routed to Fulford Rd custody with a
  cell open.

---

## Phase 13 — UK-specific gameplay (roadmap §15)

**Goal:** fold in the remaining UK realism not covered by Phase 12:
the optional UK services (coastguard and mountain rescue) as
pluggable modules, and a repository-wide UK-terminology audit.

**Scope**

- **Coastguard module.** Opt-in under `config.modules.coastguard`:
  HM Coastguard stations, their vehicle classes (land rover,
  rescue boat, helicopter), a coastal incident catalogue. For
  York it's a no-op (no coastline) but the module compiles and
  loads.
- **Mountain rescue module.** Same pattern: opt-in team registry,
  wilderness / fell-area incidents, `terrain` tag on vehicles.
- **UK terminology audit.** `docs/style/uk_terms.md` convention
  list, and a test that greps the user-facing codebase for
  American-English giveaways (`gas station`, `trunk`, `9-1-1`,
  `ambulance driver`, `fire truck`, etc.) and fails on any hit
  outside allowlisted code comments.

### 13.1 Tasks

- [x] `core/models/coastguard.py` — `CoastguardStation`,
  `CoastguardAsset`, `CoastguardAssetType`,
  `CoastguardLocation`.
- [x] `core/models/mountain_rescue.py` — `MountainRescueTeam`,
  `MountainRescueAsset` with a `terrain: list[TerrainTag]`,
  `TerrainTag` enum (road/track/fell/moor/mountain/water/cave).
- [x] `core/models/modules_config.py` — `OptionalModulesConfig`
  schema with per-module booleans; loaded from
  `data/config/modules.yaml` (both default-off).
- [x] `modules/coastguard/service.py` — `CoastguardService` with
  `enabled` flag, `load_all`, `all`, `get`, `is_loaded`.
  Loading is a no-op when the flag is off.
- [x] `modules/mountain_rescue/service.py` — same shape plus
  `assets_for_terrain(tag)` to filter assets by passable
  surface.
- [x] `data/coastguard/whitby/*.yaml` — Whitby CRT (land rover +
  cliff rescue unit).
- [x] `data/mountain_rescue/dales/*.yaml` — Upper Wharfedale FRA
  (land rover, stretcher party, sarloc drone, each with its
  own terrain tags).
- [x] Application bootstrap reads `OptionalModulesConfig`, wires
  both services with the matching `enabled` flag, and loads
  without failing when disabled.
- [x] `docs/style/uk_terms.md` — preferred UK vocabulary table,
  disallowed-tokens list and allowlisted paths.

### 13.2 Verification

- [x] `tests/test_optional_modules.py` — `modules.yaml` loads
  with both flags off; services load nothing when disabled;
  with `enabled=True`, coastguard loads Whitby, MRT loads Upper
  Wharfedale and terrain filtering picks up fell-capable
  assets; neither load breaks when run outside the full
  Application context.
- [x] `tests/test_uk_terminology_audit.py` — parametrised scan
  of `src/`, `data/` and `docs/` for every disallowed token;
  word-boundary + case-insensitive match; allowlist skips the
  style doc and the audit test itself.
- [x] **193 tests passing** (up from 179), ruff clean, strict
  mypy clean on 120 source files.
- [ ] Manual smoke: enable coastguard, open a Whitby-area
  incident, confirm the module's stations surface.

---

## Phase 14 — Save / load + campaign (roadmap §17)

**Goal:** make the simulation persistent. Save a running session to
disk, load it back, pick up where you left off. On top of that,
drop the campaign layer — scripted scenarios you can run from the
scheduler.

**Scope**

- **Save state.** A SQLite file under
  `platformdirs.user_data_dir("bluewatch-999")/saves/<name>.bluewatch`
  capturing: sim clock state, RNG seed + stream position, every
  unit (status, location, crew, route progress), every incident
  (full fields), every command object, scheduled events still
  pending, replay recorder cursor.
- **Load state.** `Application.resume(path)` rebuilds services
  from SQLite and rewires the event bus. The map, resources and
  log windows paint themselves from the restored state.
- **Autosave.** Configurable interval (default 2 min sim-time).
  Keeps the last N autosaves per session.
- **Campaign scripts.** `data/campaigns/<name>.yaml` declares a
  sequence of `ScheduledEvent` definitions plus a success /
  failure condition. The `CampaignService` watches outcomes and
  emits `campaign.won` / `campaign.lost`.
- **Starter campaigns.** Three authored:
  - "Standard watch" — a mixed-service shift over 60 sim-minutes.
  - "Multi-vehicle RTC" — an escalating fire-service incident on
    the A1237 that stress-tests make-pumps-N escalation.
  - "Winter stress" — a snow regime + two closures + a flurry of
    ambulance C1 calls.

### 14.1 Tasks

- [ ] `modules/persistence/schema.sql` — SQLite schema for sim
  clock, units, incidents, command, scheduled events, replay
  cursor, campaign progress.
- [ ] `modules/persistence/save_service.py` —
  `SaveService.save(path)` / `load(path)`; uses Pydantic for
  round-tripping where possible, bytes for routes.
- [ ] `Application.resume(path)` and a `File → Open save…` menu.
- [ ] `modules/persistence/autosave.py` — timer-driven autosave
  with a rotating `last-N` ring.
- [ ] `core/models/campaign.py` — `Campaign`, `CampaignStep`,
  `WinCondition`, `LossCondition`.
- [ ] `modules/campaign/service.py` — `CampaignService.start`,
  evaluates conditions on every sim tick and relevant event.
- [ ] `data/campaigns/{standard_watch,multi_vehicle_rtc,winter_stress}.yaml`.
- [ ] `ui/campaign_window.py` — pick a campaign, show progress,
  reveal win/loss state.

### 14.2 Verification

- [ ] `tests/test_save_round_trip.py` — save a running sim, reopen
  the file, assert every public field on every unit + incident +
  command object is byte-identical.
- [ ] `tests/test_autosave.py` — autosave fires at the configured
  cadence; ring buffer holds exactly N files.
- [ ] `tests/test_campaign_catalogue.py` — every shipped campaign
  YAML loads.
- [ ] `tests/test_campaign_lifecycle.py` — a scripted campaign
  reaches its win condition under its own scheduled events.
- [ ] Manual smoke: run the Standard Watch campaign for five
  minutes, quit, reopen the save, confirm units and incidents
  resume mid-flight.

---

## Phase 15 — Modding and YAML validation (roadmap §18)

**Goal:** make Bluewatch moddable. A clear external YAML surface,
a validator people can run on their own data, a plug-in loader so
third-party modules can register vehicles, codes and even services,
and docs for every schema.

**Scope**

- **`bluewtach-999 validate` CLI.** Walks a mod folder or the
  shipped data root, validates every YAML against its Pydantic
  schema, cross-checks references (vehicle categories exist, code
  catalogues reference real categories, stations reference real
  vehicles, personnel reference real stations) and prints a human
  summary + a machine JSON report.
- **User content root.** `ConfigManager` already merges shipped
  and user roots. Phase 14 documents the precedence rules and
  surfaces a `Content → Open user folder` menu action.
- **Plug-in loader.** A mod drops a `mod.yaml` manifest into
  `user_content_dir("bluewatch-999")/mods/<name>/` declaring its
  name, version, data paths and (optional) Python entry point.
  `ModLoader` imports the entry point in a sandboxed subpath.
- **Schema docs.** A generated `docs/schemas/` tree, one page per
  schema, built from the Pydantic models via `schema_json()`.
- **Compatibility badge.** Each mod declares a Bluewatch version
  range; the loader refuses out-of-range mods with a clear
  message.

### 15.1 Tasks

- [ ] `cli/validate.py` — `bluewtach-999 validate [path]` with
  flags `--json`, `--strict`, `--only <subdir>`.
- [ ] `core/models/mod.py` — `ModManifest` (Pydantic).
- [ ] `modules/mods/loader.py` — scan, validate, import, hand
  each mod's contribution to the right service at bootstrap.
- [ ] Cross-reference checks in `cli/validate.py`: every station
  unit references a shipped or modded vehicle profile; every
  personnel home_station references a station; every code
  references a vehicle category.
- [ ] Generated `docs/schemas/` tree + a tiny
  `scripts/gen_schema_docs.py` that rebuilds it on demand.
- [ ] `docs/modding.md` — tutorial: author a new fire station mod
  end-to-end.
- [ ] `Content` menu with `Open user folder`, `Reload data`,
  `Validate data…` (runs the CLI on the user folder and shows a
  dialog with results).

### 15.2 Verification

- [ ] `tests/test_validate_cli.py` — running the CLI on the
  shipped data exits 0; running it on a hand-authored broken
  fixture exits non-zero with the right error message.
- [ ] `tests/test_mod_loader.py` — loading a fixture mod registers
  its vehicles and stations; a mod with an out-of-range version
  is refused.
- [ ] `tests/test_schema_doc_generation.py` — the generator
  produces a doc page per Pydantic model with no stale references.
- [ ] Manual smoke: drop a sample mod into the user folder, open
  the app, confirm its station shows in the Resources tree.

---

## Phase 16 — Packaging + documentation (roadmap §16 / §18)

**Goal:** turn the project into something a non-developer can
install. One-click installers per OS, a signed macOS app, and the
full user + modder documentation shipped alongside.

**Scope**

- **Briefcase packaging.** `pyproject.toml` grows a `[tool.briefcase]`
  block. Three targets: macOS `.app` (and `.dmg`), Windows `.msi`,
  Linux AppImage. Each embeds the Python runtime, all deps, and the
  shipped `data/` tree.
- **Code signing.** macOS notarisation and Windows Authenticode —
  with env-driven keys so CI can produce signed artefacts without
  secrets in the repo.
- **Icons + metadata.** App icon, menu-bar icon, file-type
  association for `.bluewatch` save files, OS-level metadata.
- **User guide.** `docs/user/` — install, first-run, dispatcher
  tutorial, campaign walkthrough, troubleshooting.
- **Modder guide.** `docs/modding/` — schema reference, worked
  example of a new service, plug-in API.
- **Release workflow.** `.github/workflows/release.yml` builds +
  signs + uploads artefacts on a tag push.

### 16.1 Tasks

- [ ] Briefcase config + a `docs/build/release.md` runbook.
- [ ] Icon set at every required OS size, generated from a single
  SVG master.
- [ ] `.bluewatch` file-type registration in the installers.
- [ ] `docs/user/` guide (install, dispatcher tutorial, campaign
  walkthrough, troubleshooting).
- [ ] `docs/modding/` guide (tutorial + schema reference + API).
- [ ] `.github/workflows/release.yml` — build macos/windows/linux
  artefacts on tag push, sign, upload to the GitHub release.
- [ ] A `--help` + `--version` surface on the entry point that
  matches the installer's metadata.

### 16.2 Verification

- [ ] CI release workflow produces signed artefacts on a tagged
  commit in a scratch repo copy.
- [ ] Manual smoke on each OS: double-click the installer, launch
  the app, open the Standard Watch campaign, confirm GIS data
  caches to the user folder and the map renders without
  developer tooling present.
- [ ] A `pip install bluewtach-999` still works for developers who
  want the source distribution.

---

## Gap analysis vs sim-dispatch + UK flavour

Bluewatch already covers the core dispatch loop: GIS, vehicles,
stations, calls, codes, priorities, service grades, ICS, personnel
+ crew gating, radio, deterministic sim + replay, UI polish,
traffic/weather, clinical pathways + destination picker, dwell
timers, pre-alert, custody, hospital/custody facility + capacity.
The main parity gaps vs sim-dispatch (the German 999 simulator)
and the UK-specific flavour still to add:

- **Attendance cards (AAO)** — per-code predetermined attendance
  plans ("fire persons reporting → 2 pumps + 1 aerial + 1 rescue")
  with a one-click dispatch applying the whole plan.
- **Vehicle equipment + mission requirements** — vehicles carry
  tagged equipment (chainsaw, breaching tool, hydraulic kit); some
  calls refuse to clear until the right kit is on scene.
- **Mission generation + chains** — a scenario engine that seeds
  calls at realistic frequency, triggers follow-on incidents (a
  house fire spawns an ambulance call), chains them by location
  and time of day.
- **Casualty + MCI play** — multi-casualty events with START/MIMMS
  triage sieve + sort, casualty counts, patient deterioration ticks
  and mission-fail timers.
- **Patient deterioration + non-conveyance** — vitals tick down on
  critical patients while on scene; non-conveyance path for low
  acuity.
- **Air assets** — Yorkshire Air Ambulance / HEMS tasking,
  NPAS helicopter for police.
- **UK specialist operational units** — HART, USAR, SORT, BASICS
  immediate-care doctor rendezvous, mental-health response
  vehicles, roads policing TPAC + stinger, dog section, BTP for
  rail incidents.
- **Non-emergency call pathways** — 111 (medical) + 101 (police)
  with their own queueing, non-conveyance and patient transport
  service (PTS) scheduling.
- **Economy + base progression** — monthly budget, buying
  vehicles/stations/equipment, upgrading bays and training rooms,
  personnel schools.
- **Dispatch-room UX** — alarm chimes, a dedicated mission queue
  sidebar with priority ordering and audible cues, after-action
  reports, a guided tutorial scenario.

These feed the new Phases 17–22 below; small augmentations to the
existing phases are called out inline.

---

## Phase 17 — Attendance cards + equipment requirements (parity with AAO)

**Goal:** turn the dispatch recommendation into a one-click
pre-determined attendance plan the dispatcher confirms, and refuse
to clear a mission until the right kit is on scene. Mirrors the
sim-dispatch AAO + equipment-requirement system with UK naming
(predetermined attendance, PDA).

**Scope**

- **Attendance card schema.** `data/attendance_cards/{police,fire,
  ambulance}/*.yaml` keyed on the Bluewatch service code + grade.
  Each card lists required vehicle categories (with counts),
  preferred extras, acceptable substitutions and whether an officer
  response is mandatory. The existing `ServiceCode.resources_by_priority`
  is the seed — attendance cards layer a richer rule set on top
  (e.g. "if dwelling fire in a listed terrace, add a DBPC and
  a water carrier").
- **One-click PDA dispatch.** `DispatchService.apply_attendance_card
  (incident_id)` fires every assignment in one call and surfaces a
  live "card progress" view: assigned / mobilising / en route /
  on-scene counters per required slot.
- **Vehicle equipment catalogue.** `data/equipment/<item>.yaml` for
  shared items (chainsaw, hydraulic rescue kit, thermal camera,
  AED, defib monitor, suction unit, stinger, battering ram). Each
  vehicle's `equipment` field already carries free-text — now
  typed.
- **Mission requirement clearing.** `Incident.required_equipment`
  is a list of equipment ids. The incident resolves only when every
  required item is represented on the on-scene assigned units.
  Partial resolves display "awaiting <item>".
- **Dispatcher UI.** Attendance-card panel on the Dispatch Console
  with the live card progress; a red flag next to any missing
  equipment on an active incident.

### 17.1 Tasks

- [x] `core/models/attendance_card.py` — `AttendanceCard`,
  `AttendanceCardSlot`, `AttendanceCardCatalogue` (vehicle category +
  count + substitutions + required_equipment list +
  mandatory flag).
- [x] `core/models/equipment.py` — `EquipmentCatalogueItem` +
  `EquipmentCatalogue` with duplicate-id validation.
- [x] `data/equipment/catalogue.yaml` — 27 UK-realistic items
  (hydraulic rescue tools, SCBA, thermal imager, AED, 12-lead
  defib, i-gel, taser, stinger, battering ram, PAVA, BWV,
  ballistic shield, chainsaw, mountain rope, water rescue sled,
  foam branch, dry-powder extinguisher, gas-tight suit, etc).
- [x] `data/attendance_cards/{police,fire_rescue,ambulance}/*.yaml` —
  8 PDAs covering FIRE RED/ORANGE/YELLOW, AMB RED/ORANGE, POL
  PURPLE/RED/ORANGE.
- [x] `modules/dispatch/attendance.py` — `AttendanceService` that
  loads catalogues and evaluates live `AttendanceProgress`
  (per-slot assigned / on-scene counts + missing equipment list).
- [x] `DispatchService.apply_attendance_card(incident_id, card_id?)`
  — looks up by (service, code, priority), fills mandatory slots
  first then optional, logs partials, and pools the card's
  equipment requirements onto the incident; `attendance_progress`
  returns the live slot snapshot.
- [x] `IncidentService.set_required_equipment` +
  `set_attendance_card` wired from the attendance card at dispatch
  time.
- [x] `Incident` extended with `attendance_card_id` and
  `required_equipment` fields.
- [x] `ui/attendance_panel.py` — docked right pane on the Dispatch
  Console, shows the attached card, a one-click "Apply PDA" button
  (disabled once applied), per-slot on-scene / assigned progress
  bars and a live awaiting-equipment line in `STATUS_WARN` /
  satisfied line in `STATUS_OK`. Subscribes to incident / unit /
  dispatch events for live refresh.
- [x] Incident Detail gained an "Apply PDA" button and a "MISSING
  EQUIPMENT" section wired to `attendance_progress`; the button
  flips to "PDA applied" when a card is already attached.

### 17.2 Verification

- [x] `tests/test_attendance_catalogue.py` — every shipped card
  references a real vehicle category + every `required_equipment`
  id resolves through the equipment catalogue; card ids are
  globally unique.
- [x] `tests/test_attendance_application.py` — applying FIRE RED
  P1 assigns all 6 slots in one call (3 WrL + ALP + rescue +
  command); FIRE ORANGE P2 with only two WrLs fills the mandatory
  slots and reports the optional hazmat slot unfilled;
  substitutions pick the motorcycle_response_unit when the
  rapid_response_vehicle slot has no takers.
- [x] `tests/test_mission_clearing.py` — an incident with
  `required_equipment=[hydraulic_cutter, ...]` reports
  `clear=False` until a cutter-carrying unit arrives on scene;
  `missing_equipment` names the exact items still needed.
- [x] `tests/test_attendance_panel.py` — Qt smoke test: the panel's
  Apply-PDA button is enabled when a matching card exists and
  flips to "PDA applied" / disabled after `apply_attendance_card`.
- [x] **209 tests passing** (up from 199), ruff clean, strict mypy
  clean on 127 source files.
- [ ] Manual smoke: "FIRE RED" dwelling fire → Apply PDA → 3 pumps
  + aerial + rescue tender assigned in one click; refusing a
  cutters-carrying vehicle holds the incident open.

---

## Phase 18 — Mission generator, chains and campaigns at scale

**Goal:** replace hand-launched demo incidents with a running
mission stream. Emergencies appear at realistic rate for the time
of day, chain into follow-on incidents and respect the running
campaign script.

**Scope**

- **Call-frequency model.** `data/config/call_frequencies.yaml`
  per-service, per-hour. The generator fires scheduled events
  through the existing Phase 9 scheduler; frequencies are a mean
  with Poisson jitter driven by the SimulationRng.
- **Location seeding.** A weighted pool of plausible locations per
  call type (RTC → arterials, mental health → city centre,
  residential fire → residential polygons). Pools live in
  `data/incident_hotspots/<region>.yaml` as GeoJSON-ish points +
  weights.
- **Mission chains.** `ChainRule` schemas declare "when incident
  X stage Y fires with condition Z, create incident W at
  (offset_m, offset_bearing_deg) after N seconds". A dwelling fire
  with "persons reporting" spawns an ambulance call at the same
  location; a major-trauma MVA spawns a police road-closure
  incident on the same edge.
- **Campaign scripts expanded.** Phase 14 ships save/load +
  campaigns; this phase gives the authoring language the chain
  and generator hooks a campaign writer needs.

### 18.1 Tasks

- [x] `core/models/call_frequency.py` — `ServiceFrequency` (24-slot
  mean-rate list) + `CallFrequencyCatalogue` with duplicate-service
  validation and `rate_at(hour)` helper.
- [x] `data/config/call_frequencies.yaml` — 24-hour mean-rate
  profiles per service (police evening bump, ambulance peak-day,
  fire mid-afternoon rise) with per-service `mean_calls_per_day`.
- [x] `core/models/incident_hotspot.py` + `data/incident_hotspots/
  york.yaml` — weighted pool of 12 York locations (city centre,
  Micklegate nightlife, railway station, arterials, residential
  estates, hospital catchment, campus), per-hotspot
  `service_affinity` filter.
- [x] `modules/scenarios/generator.py` — `MissionGenerator` with
  `load`, `on_tick(dt_s, sim_hour)`, enable/disable, Knuth
  small-lambda Poisson sampler, weighted hotspot pick + uniform
  call-id pick (sorted for determinism), publishes
  `incident.generated` (`TOPIC_INCIDENT_GENERATED`) with a
  `GeneratedIncident` payload and calls `CallService.start_call`
  so the normal triage + incident-progression pipeline fires.
- [x] `core/models/chain_rule.py` + `data/chains/standard.yaml` —
  `ChainRule` (trigger / target_call_id / offset / probability),
  `ChainTrigger` (one-of `on_stage_id` | `on_unit_status` plus
  `require_source_tags` + `require_gathered_info`), `ChainOffset`
  (delay_s / offset_m / offset_bearing_deg), `ChainCatalogue`
  with duplicate-id validation. 3 shipped rules: dwelling-fire +
  persons-reporting → ambulance, water-rescue + persons-reporting
  → ambulance, RTC dual-carriageway → police road-closure on fire
  on-scene.
- [x] `modules/scenarios/chains.py` — `ChainDriver` subscribes to
  `incident.escalated` + `unit.status_changed` + its own
  `chain.spawn_requested` topic; matches rules on
  stage / unit status + tags + gathered_info; rolls the
  probability through the shared RNG; schedules the spawn via
  `Scheduler.schedule(..., in_s=delay_s)` or fires immediately;
  spawns at the great-circle offset from the source location; a
  (rule_id, source_incident_id) pair fires at most once.
- [x] `ui/mission_queue.py` — `MissionQueueWindow` wraps the
  existing `IncidentQueue`, shows a live "N open" counter and a
  warn-coloured flash for 4 s when a new incident lands;
  reachable from Windows → Mission queue / Ctrl+M.
- [x] Application bootstrap wires both services: generator takes
  its own `app.rng.spawn("mission_generator")` stream and is
  registered with `simulation.on_tick`; chain driver takes
  `app.rng.spawn("chain_driver")` and subscribes to the bus.
  Generator defaults to **off** — the operator opts in from the
  new `Simulation → Mission generator` toggle so headless tests
  and demos don't spawn traffic implicitly.

### 18.2 Verification

- [x] `tests/test_mission_generator.py` — catalogues load; same
  seed produces byte-identical timelines (location, call id,
  service) over 60 sim-minutes at hour 17; different seeds
  diverge; disabling the generator spawns nothing; deep-night
  hour 04 still deterministic.
- [x] `tests/test_mission_chain.py` — the great-circle offset
  helper moves 100 m due east; a dwelling fire with
  `persons_reporting` + `initial` escalation schedules the
  follow-on ambulance call at the 180 s delay (fires in the
  tick window, not before); a rule fires at most once per
  source incident; an elderly-fall ambulance call doesn't
  match any shipped chain.
- [x] `tests/test_mission_queue.py` — the window's counter reads
  "0 open" on launch and updates to include the new incident on
  `incident.created`.
- [x] **221 tests passing** (up from 212), ruff clean, strict
  mypy clean on 137 source files.
- [ ] Manual smoke: start the Standard Watch campaign, run at 4×
  for a sim-hour, confirm a mix of police/fire/ambulance calls
  appears without manual intervention.

---

## Phase 19 — Multi-casualty + triage + patient deterioration

**Goal:** turn a single-patient incident into a multi-casualty
scene with triage categories, and let vitals tick down on critical
patients so timing actually matters.

**Scope**

- **Casualty model.** An incident gains `casualties:
  list[Casualty]`. Each casualty carries `Patient` fields, a
  triage category (P1/P2/P3/dead/expectant) and a vitals-decay
  ticker.
- **MIMMS/START triage sieve + sort.** Crew-driven sieve on
  arrival (tag P1/P2/P3); on-scene sort as further assessments
  land (upgrades/downgrades). Sieve + sort stages are their own
  dwell windows (per-casualty, not per-unit).
- **Deterioration ticker.** Every sim tick, each untreated P1
  casualty's GCS drops and HR climbs by a configured rate;
  reaching zero GCS marks the casualty "expectant". Treatment by
  an on-scene paramedic resets the ticker.
- **MCI declaration.** When casualty count passes a threshold,
  `DispatchService.declare_major_incident` is auto-triggered and a
  casualty-clearing station is created at a user-picked location.
- **Triage tags in UI.** Casualty table on Incident Detail with
  coloured triage tags and vitals snapshot; a P1 row flashes if
  no paramedic is on scene.

### 19.1 Tasks

- [ ] `core/enums/triage_category.py` — `P1`, `P2`, `P3`, `DEAD`,
  `EXPECTANT`.
- [ ] `core/models/casualty.py` — `Casualty` dataclass with
  `Patient` fields, triage category, deterioration state.
- [ ] `modules/clinical/mci.py` — `MCIDriver` (deterioration tick,
  sieve/sort, MCI auto-declare).
- [ ] Extend `Incident` with `casualties: list[Casualty]` and
  `casualty_clearing_station: LatLon | None`.
- [ ] `modules/clinical/triage_sieve.py` — sieve/sort rules
  (airway, breathing, circulation, walks).
- [ ] `ui/casualty_panel.py` — table on Incident Detail with
  coloured triage tags + per-casualty deterioration bars.
- [ ] `ui/casualty_sieve_dialog.py` — rapid-fire sieve picker so a
  crew can tag ten casualties in a minute.

### 19.2 Verification

- [ ] `tests/test_triage_sieve.py` — a casualty with airway
  obstruction + GCS 6 tags P1; walking wounded tags P3; apnoeic
  with no pulse tags DEAD.
- [ ] `tests/test_deterioration.py` — an untreated P1 reaches
  EXPECTANT inside the configured window; starting treatment
  resets the ticker.
- [ ] `tests/test_mci_declaration.py` — adding the configured
  number of P1s fires `incident.command_declared` and marks the
  incident `major_incident`.
- [ ] Manual smoke: open the Multi-Vehicle RTC campaign, work the
  casualty panel through sieve + sort, confirm an untouched P1
  deteriorates to EXPECTANT when ignored.

---

## Phase 20 — UK specialist services + air assets

**Goal:** fill in the UK-specific operational units sim-dispatch
glosses over: HEMS / Yorkshire Air Ambulance, HART, USAR, BASICS
immediate-care doctor rendezvous, mental-health response, roads
policing, British Transport Police, and dog section as a tasking
peer rather than a vehicle add-on.

**Scope**

- **HEMS (Yorkshire Air Ambulance).** Rotary-wing asset with
  landing-site logic (nearest open field within range). Flight
  time dominates — ignores road network.
- **NPAS helicopter.** Police air support with an orbit/search
  mode.
- **HART.** Already in the vehicle catalogue; this phase wires it
  to the hazmat/water/CBRN pathways and adds the two-person team
  tasking.
- **USAR.** Urban Search & Rescue — technical rescue incidents
  (collapse, confined space, line rescue).
- **BASICS doctor.** Immediate-care volunteer scheme. Rendezvous
  with the on-scene paramedic; adds advanced interventions
  (RSI, surgical airway, pre-hospital emergency anaesthesia).
- **Mental-health response vehicle (MHRV).** Joint police +
  mental-health nurse crew for s.136 / welfare / crisis calls.
- **Roads policing / TPAC.** Specialist traffic unit with stinger
  deployment and TPAC ("tactical pursuit and containment") moves
  modelled as a mission type.
- **Dog section.** First-class tasking peer with search profile
  (crowds, drugs, explosive).
- **British Transport Police.** Rail-incident pathway (trespass,
  cable theft, signal failure) with BTP as primary.

### 20.1 Tasks

- [ ] `core/models/air_asset.py` — `AirAsset` (speed, range,
  landing requirements, dispatcher category).
- [ ] `data/air_assets/yaa.yaml`, `data/air_assets/npas_15.yaml`.
- [ ] `modules/gis/air_routing.py` — great-circle flight-time
  routing that bypasses the road graph.
- [ ] `data/stations/basics/york.yaml` — BASICS Yorkshire
  volunteers (home-based units with drive-to-scene profiles).
- [ ] `data/stations/hart/north_east.yaml`,
  `data/stations/usar/north_east.yaml`.
- [ ] `data/vehicles/police/mhrv.yaml`, `data/vehicles/police/rpu.yaml`,
  `data/vehicles/police/dog_section.yaml` (dedicated tasking peer).
- [ ] `data/stations/btp/york_rail.yaml` + BTP incident types
  (trespass, line-side fatality, cable theft).
- [ ] `DispatchService.task_hems(incident_id)`,
  `.task_npas(incident_id)` with flight-time ETA shown in the
  UI.
- [ ] Update attendance cards to call HEMS on major trauma + NPAS
  on firearms / missing-person.

### 20.2 Verification

- [ ] `tests/test_air_routing.py` — HEMS flight time ~ 2 min for
  10 km, bypasses the road graph.
- [ ] `tests/test_basics_rendezvous.py` — a BASICS doctor
  requested to a major-trauma incident arrives alongside the DCA
  and their interventions flip the incident's
  `requires_pre_hospital_anaesthesia` flag on.
- [ ] `tests/test_mhrv_pathway.py` — a s.136 call auto-picks the
  MHRV when available.
- [ ] `tests/test_btp_pathway.py` — a rail-incident call picks
  BTP as the primary dispatchable service.
- [ ] Manual smoke: a Make-Pumps-6 fire with an entrapment →
  Apply PDA → HEMS tasked + YAA ETA shown + BASICS doctor
  dispatched via road.

---

## Phase 21 — 101 / 111 / PTS non-emergency pathways

**Goal:** fill in the half of UK dispatch that isn't 999 — the
101 (non-emergency police), 111 (non-emergency medical) and PTS
(patient transport service) routes. Each has its own queue, SLA
and routing rule.

**Scope**

- **111 pathway.** Clinician triage with hear-and-treat, send-an-
  ambulance, or self-care outcomes. Directs some calls into the
  main C1–C5 queue; others close without conveyance.
- **101 pathway.** Non-emergency police report that may convert
  to a Grade 2/3 incident later, or close as RWA (resolution
  without attendance).
- **PTS (patient transport service).** Scheduled non-emergency
  transfers between care sites. Routes are planned a shift ahead
  rather than reactive. Capacity is a per-shift pool of PTS
  vehicles.
- **Non-conveyance path.** `ClinicalAssessmentService` gains a
  non-conveyance flag; the unit stays on scene for
  `aftercare_dwell_s`, then goes AVAILABLE.
- **Separate alarm chime per channel.** 999 vs 111 vs 101 sound
  distinct at the dispatch console.

### 21.1 Tasks

- [ ] `core/enums/call_channel.py` — `CH_999`, `CH_111`, `CH_101`,
  `CH_PTS`.
- [ ] Extend `Call` with `channel: CallChannel` (default 999).
- [ ] `data/calls/111/*.yaml`, `data/calls/101/*.yaml`,
  `data/calls/pts/*.yaml` — 3 of each at launch.
- [ ] `modules/calls/queue.py` — per-channel queue + SLA tracking;
  publishes `call.queue_sla_breach`.
- [ ] `modules/dispatch/pts_scheduler.py` — pre-shift transfer
  plan + pool.
- [ ] `ui/channel_tabs.py` — Dispatch Console gains tabbed call
  queues (999 | 111 | 101 | PTS).
- [ ] Non-conveyance on `ClinicalAssessment` flips the unit to a
  short dwell window before AVAILABLE.

### 21.2 Verification

- [ ] `tests/test_channel_routing.py` — 111 call with
  "shortness of breath" + low acuity → closes `HEAR_AND_TREAT`;
  high acuity routes to the 999 C2 queue.
- [ ] `tests/test_pts_scheduler.py` — PTS pool fulfils the shift
  plan within capacity; overflows raise
  `pts.capacity_exceeded`.
- [ ] `tests/test_sla_breach.py` — a 101 call left unassigned
  past its SLA fires `call.queue_sla_breach`.
- [ ] Manual smoke: open the console, cycle through the 999 /
  111 / 101 / PTS tabs; dispatch each kind to the right pool.

---

## Phase 22 — Alarm-room UX + after-action report + tutorial

**Goal:** the control-room feel sim-dispatch is loved for —
audible alarms, a dedicated live mission queue, an after-action
report once an incident closes, and a guided tutorial scenario
that teaches the whole dispatch loop end-to-end.

**Scope**

- **Mission queue sidebar.** Permanently docked, priority-sorted,
  flashing new incidents for N seconds. Click to focus Incident
  Detail. Right-click for Apply PDA.
- **Audible alarms.** Short WAV cues for 999 vs 111 vs 101 vs PTS
  (user-mutable). Different chime for HEMS task, firearms
  activation, MCI declare.
- **After-action report.** When an incident resolves, a Markdown
  report is written to
  `user_data_dir/bluewatch-999/reports/<id>.md`: call summary,
  response times, resource commitment, clinical outcomes,
  deterioration events. Dispatch console shows a "Report" button.
- **Live KPI overlay.** Mean response time, calls per hour,
  on-scene P1s, open C1s, HEMS activations in the last hour.
- **Tutorial scenario.** "York Night Shift" — 20 min scripted
  campaign that walks the operator through the dispatch loop with
  pointer overlays: take a call → classify → dispatch → assess
  on scene → send pre-alert → transport → close. Validates every
  Phase 1–17 subsystem.

### 22.1 Tasks

- [ ] `ui/mission_queue_sidebar.py` — docked sidebar permanent in
  the Dispatch Console; priority sort; flash on new incidents.
- [ ] `resources/audio/*.wav` — chimes for each channel +
  emergency.
- [ ] `ui/audio_player.py` — thin wrapper around `QSoundEffect`
  with per-channel mute.
- [ ] `modules/reporting/after_action.py` — subscribe to
  `incident.updated` for `RESOLVED`; render a Markdown report
  template.
- [ ] `ui/kpi_overlay.py` — docked top bar with the live KPIs
  running off the sim clock + event bus.
- [ ] `data/tutorials/york_night_shift.yaml` + a `TutorialDriver`
  that advances the overlays via scheduler events.
- [ ] `ui/tutorial_overlay.py` — translucent pointer / step text;
  Esc exits.

### 22.2 Verification

- [ ] `tests/test_after_action_report.py` — resolving an incident
  writes a Markdown report with the expected sections.
- [ ] `tests/test_tutorial_steps.py` — the tutorial fires its
  steps in order on a seeded run.
- [ ] Manual smoke: launch tutorial, follow prompts, finish with
  the report dialog open and every KPI non-zero.

---

## Augmentations to existing phases (already-planned work)

Small items that fit inside earlier phases rather than deserving
their own:

- **Phase 8 (radio).** Expand the canned-phrase catalogue with UK
  dispatch terminology (Yankee codes, 10-codes avoided, plain
  English per ACPO guidance). Add a "all-channels broadcast"
  button for MCI declarations.
- **Phase 9 (sim engine).** Extend the scheduler API with the
  chain primitives Phase 18 needs: `after_event(topic, offset_s,
  payload_fn)`.
- **Phase 11 (traffic + weather).** Add a weather-triggered call
  generator rule: `SNOW → + 50 % RTC frequency`, `FOG → + 20 %
  pedestrian RTC frequency`. Feeds Phase 18's generator.
- **Phase 12 (clinical).** Add patient deterioration tick on
  on-scene dwell (foreshadowing Phase 19). Non-conveyance flag on
  `ClinicalAssessment`.
- **Phase 15 (modding).** `bluewtach-999 validate` picks up the
  new catalogues (attendance_cards, equipment, chains,
  frequencies, hotspots, air_assets, channels).

---

## End-to-end verification plan (through Phase 3)

Run after each phase; all must pass before moving on.

1. `uv sync && uv run ruff check && uv run mypy src && uv run pytest` green on all three OSes in CI.
2. `uv run bluewtach-999` opens the main + map windows; York road network renders.
3. `tests/test_dispatch_milestone.py` passes: full dispatch → arrival loop headlessly.
4. Manual smoke test checklist in `docs/qa/phase-3-smoke.md`.
