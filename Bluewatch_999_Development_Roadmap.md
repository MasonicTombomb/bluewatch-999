# BLUEWATCH: 999

## Development Roadmap & Technical Design Outline

**Project:** Bluewatch: 999\
**Genre:** UK Emergency Services Dispatch Simulation\
**Framework:** Python / PyQt6\
**Core concept:** A detailed, multi-agency emergency services simulation
based around dispatch, management and coordination of emergency
resources across a UK-inspired geographical environment.

------------------------------------------------------------------------

# 1. Project Overview

Bluewatch: 999 will be a UK-themed emergency services dispatch
simulation in which the player operates an emergency control room.

The player will receive emergency calls, assess incidents, allocate
appropriate resources, manage response priorities and monitor units
travelling across a geographical map.

The simulation will incorporate:

-   Police, fire and rescue, and ambulance services.
-   A GIS-based geographical environment.
-   Realistic road networks and vehicle movement.
-   Detailed, procedurally generated and authored emergency calls.
-   Emergency response levels and dispatch protocols.
-   Emergency service stations and resource availability.
-   Vehicle-specific performance and equipment.
-   Multi-agency incidents.
-   Dynamic incident progression.
-   UK-specific terminology, procedures and operational structures.

The intention is to create a deeper simulation than a basic dispatch
game, with particular emphasis on realistic call handling, resource
management, geographical decision-making and the consequences of
dispatch decisions.

## 1.1 Core development principles

### Data-driven configuration

All operational data should be stored externally in YAML files wherever
practical. This includes vehicles, performance, stations, resources,
incidents, calls, response levels, dispatch rules, equipment, personnel,
road-speed assumptions, terminology and game settings.

The Python application should interpret this data rather than contain
individual definitions within the source code.

### Modular architecture

Each major system should be developed as an independent module with a
defined API. Systems should communicate through shared models, service
interfaces and events rather than directly manipulating one another.

### Multi-window application

The application should be built around a central control-room interface
with separate windows for:

-   Main dispatch console.
-   GIS map.
-   Incoming call handling.
-   Incident management.
-   Vehicle and resource management.
-   Station management.
-   Personnel management.
-   Communications and radio.
-   Operational log.
-   Settings and configuration.

### Expandability

The architecture should support new emergency services, geographical
regions, vehicles, incident scenarios, campaign progression,
multiplayer/cooperative dispatch and user-created YAML content.

# 2. Project Structure and Foundation

Establish the application structure before developing individual
simulation systems.

## 2.1 Suggested project structure

``` text
bluewatch/
│
├── main.py
├── app/
│   ├── application.py
│   ├── controller.py
│   ├── event_bus.py
│   ├── config_manager.py
│   └── logging_manager.py
│
├── core/
│   ├── models/
│   ├── services/
│   ├── events/
│   └── enums/
│
├── modules/
│   ├── gis/
│   ├── dispatch/
│   ├── incidents/
│   ├── calls/
│   ├── resources/
│   ├── stations/
│   ├── vehicles/
│   ├── communications/
│   └── simulation/
│
├── ui/
│   ├── main_window.py
│   ├── map_window.py
│   ├── call_window.py
│   ├── incident_window.py
│   ├── resource_window.py
│   ├── station_window.py
│   ├── radio_window.py
│   └── settings_window.py
│
├── data/
│   ├── config/
│   ├── vehicles/
│   ├── stations/
│   ├── incidents/
│   ├── calls/
│   ├── response_levels/
│   ├── equipment/
│   └── regions/
│
├── assets/
└── tests/
```

## 2.2 Shared application services

The application should expose a central collection of services:

``` python
application.gis
application.dispatch
application.incidents
application.calls
application.resources
application.stations
application.vehicles
application.simulation
```

Each service should expose defined methods rather than allowing other
modules to access its internal implementation directly.

Example:

``` python
application.dispatch.assign_unit(
    incident_id="INC-0001",
    unit_id="POL-001"
)
```

The dispatch system would request a route from GIS, update the unit's
status and notify the relevant windows.

# 3. Development Stage 1 --- GIS and Geographical Simulation

## Objective

Create the geographical environment in which incidents occur and
emergency vehicles operate. This should be one of the earliest major
systems because nearly every other gameplay feature depends on it.

## 3.1 Mapping system

Use OpenStreetMap as the initial geographical data source.

  Component               Suggested technology
  ----------------------- -------------------------------
  Road network data       OpenStreetMap
  Routing engine          OSRM, Valhalla or GraphHopper
  GIS processing          OSMnx / NetworkX
  Geographical database   GeoPackage or SQLite
  Coordinate system       WGS84
  Map display             Qt-compatible map rendering

The routing engine should be isolated behind a common interface so it
can be replaced later. Check the licensing and attribution requirements
of map data, tiles and routing services before distribution.

## 3.2 Map interface

The GIS window should display roads, buildings, landmarks, emergency
service stations, active incidents, emergency vehicles, vehicle routes
and unit statuses.

The player should be able to:

-   Zoom and pan.
-   Select individual units and incidents.
-   View station locations.
-   Display routes.
-   Assign units to incidents.
-   View estimated arrival times.

## 3.3 Incident coordinates

Every incident should have a geographical location.

``` yaml
incident_location:
  latitude: 51.5072
  longitude: -0.1276
  postcode: "SW1A 1AA"
  address: "Example Street"
  location_type: "urban_road"
```

Incident locations should be snapped to an appropriate road segment or
accessible destination point where possible.

## 3.4 Vehicle routing

When a unit is assigned to an incident, GIS should:

1.  Retrieve the unit's current location.
2.  Retrieve the incident destination.
3.  Request a route through the road network.
4.  Calculate the estimated journey time.
5.  Generate a sequence of route segments.
6.  Begin vehicle movement.
7.  Update the estimated arrival time as the vehicle progresses.

Example API:

``` python
route = gis.calculate_route(
    origin=unit.location,
    destination=incident.location,
    vehicle_profile=unit.vehicle_profile,
    response_level=unit.response_level
)
```

A route should contain road segments, distances, road classifications,
speed assumptions, estimated travel time and route geometry.

## 3.5 Road speed estimation

OpenStreetMap does not contain complete or consistently verified
speed-limit information for every road. Bluewatch should therefore use a
layered speed-estimation system.

Priority of speed information:

1.  Explicit road speed-limit data, where available.
2.  Road classification.
3.  Urban or rural environment.
4.  Vehicle type.
5.  Response level.
6.  Traffic conditions.
7.  Junctions and road geometry.
8.  Temporary obstructions or incidents.

Example simulation defaults:

``` yaml
road_profiles:
  motorway:
    baseline_speed_kmh: 100
  trunk:
    baseline_speed_kmh: 80
  primary:
    baseline_speed_kmh: 50
  secondary:
    baseline_speed_kmh: 40
  residential:
    baseline_speed_kmh: 30
  service:
    baseline_speed_kmh: 15
```

These are simulation defaults, not statutory speed limits. Actual limits
should take precedence where reliable data exists.

The system should distinguish between legal speed limit, vehicle maximum
speed, normal driving speed, emergency response speed and estimated
achievable speed.

## 3.6 UK speed-limit framework

Typical national speed limits for cars and motorcycles include:

  Road type                               Typical limit
  ------------------------------------- ---------------
  Built-up roads with street lighting            30 mph
  Single carriageway                             60 mph
  Dual carriageway                               70 mph
  Motorway                                       70 mph

The system must also account for 20 mph zones, 40 mph and 50 mph
restrictions, variable speed limits, roadworks, restricted access,
vehicle-specific limits and local road conditions.

The emergency response status should influence achievable speed, but
must not simply remove all speed restrictions. Vehicle response
modelling is a gameplay abstraction and must not be presented as
real-world driving guidance.

## 3.7 Vehicle movement

Vehicles should move along route geometry rather than teleporting
between coordinates.

Each vehicle should have current position, current road segment, current
speed, acceleration, deceleration, maximum speed, turning performance,
dimensions, mass and response profile.

Movement should be calculated through the simulation engine:

``` python
vehicle.update_position(
    elapsed_time=simulation_delta
)
```

Vehicle movement should be independent of the UI refresh rate.

## 3.8 Estimated arrival times

ETA should be calculated from the remaining route:

\[ T = `\sum`{=tex}\_{i=1}\^{n}`\frac{d_i}{v_i}`{=tex} \]

Where `T` is total journey time, `d_i` is the distance of road segment
`i`, and `v_i` is the estimated speed on that segment.

Include additional delays for junctions, traffic, vehicle acceleration,
restricted roads, road closures and difficult access. ETA should update
dynamically during the journey.

## 3.9 GIS API

``` python
gis.get_location()
gis.calculate_route()
gis.get_route_distance()
gis.get_route_eta()
gis.update_vehicle_position()
gis.get_nearest_station()
gis.get_nearest_available_units()
gis.get_accessible_destination()
```

### Stage completion criteria

-   The map displays a geographical area.
-   Units can be placed on the map.
-   Units can be assigned destinations.
-   Routes follow the road network.
-   Vehicles move along routes.
-   ETA calculations are operational.
-   Vehicle movement is independent of UI frame rate.

# 4. Development Stage 2 --- Vehicle and Unit System

## Objective

Create a flexible vehicle system supporting different emergency service
vehicles and their individual operational characteristics.

## 4.1 Unit structure

Every emergency unit should have a unit identifier, service, unit type,
vehicle type, home station, current location, current status, crew,
equipment and operational capabilities.

Example:

``` yaml
unit_id: POL-001
service: police
vehicle_type: response_car
home_station: POL-STN-001
status: available

crew:
  officers: 2

capabilities:
  - general_policing
  - emergency_response

vehicle_profile: police_response_car
```

## 4.2 Vehicle statuses

Suggested statuses:

-   Available.
-   Assigned.
-   Mobilising.
-   En route.
-   On scene.
-   At hospital.
-   Returning.
-   Refuelling.
-   Out of service.
-   Unavailable.

Statuses should be centrally defined and shared by all systems.

## 4.3 Vehicle performance data

All vehicle performance should be defined in YAML.

``` yaml
vehicle_profile: fire_rescue_pump

vehicle:
  manufacturer: generic
  category: heavy_fire_appliance

performance:
  maximum_speed_kmh: 100
  acceleration: 1.8
  deceleration: 4.0
  turning_factor: 0.65

dimensions:
  length_m: 8.5
  width_m: 2.5
  height_m: 3.2

mass:
  tonnes: 14

road_preferences:
  avoid_weight_restricted_roads: true
  avoid_height_restricted_roads: true
```

Values are illustrative and should be replaced with researched or
calibrated values.

## 4.4 Vehicle-specific routing

Support police response cars, police vans, ambulances, rapid response
vehicles, fire rescue pumps, heavy rescue appliances, HazMat units,
water rescue units and aerial ladder platforms.

A heavy fire appliance should not necessarily follow the same route as a
police car. Routing should account for vehicle height, weight, width,
turning radius, road restrictions and maximum achievable speed.

# 5. Development Stage 3 --- Stations and Resource Bases

## Objective

Create emergency service stations that provide units, personnel,
equipment and geographical coverage.

## 5.1 Station types

Support police stations, fire stations, ambulance stations, combined
emergency service facilities and specialist operational bases.

Each station should have a name, station identifier, service, location,
facilities, vehicle bays, available vehicles, personnel, equipment and
operational status.

## 5.2 Station YAML

``` yaml
station_id: FIRE-STN-001
name: Central Fire Station
service: fire_rescue

location:
  latitude: 51.5000
  longitude: -0.1200

facilities:
  vehicle_bays: 6
  crew_rooms: true
  workshop: true

units:
  - unit_id: FIRE-001
    vehicle_type: rescue_pump
  - unit_id: FIRE-002
    vehicle_type: hazmat_unit
  - unit_id: FIRE-003
    vehicle_type: water_rescue_unit
```

## 5.3 Station resource system

Track fire appliances, ambulances, police vehicles, specialist vehicles,
personnel and equipment. Resources may be available, assigned, in use,
damaged, under maintenance or temporarily unavailable.

## 5.4 Vehicle and equipment relationships

A vehicle should have a defined equipment inventory.

``` yaml
vehicle_type: rescue_pump

equipment:
  - item: breathing_apparatus
    quantity: 6
  - item: thermal_imaging_camera
    quantity: 1
  - item: hydraulic_rescue_tools
    quantity: 1
  - item: portable_pump
    quantity: 1
```

Equipment should influence incident capabilities. A rescue pump may
undertake general firefighting and road traffic collision rescue, while
a specialist water rescue unit may be required for certain water-related
incidents.

## 5.5 Station API

``` python
stations.get_station()
stations.get_station_units()
stations.get_available_resources()
stations.get_nearest_station()
stations.allocate_resource()
stations.release_resource()
stations.update_station_status()
```

# 6. Development Stage 4 --- Incident and Call Generation System

## Objective

Develop a detailed emergency call system inspired by realistic emergency
call-taking and incident simulation. Calls should be substantially more
detailed than simple dispatch prompts.

Each call should include initial caller information, caller dialogue,
incident location, incident type, information gathering, additional
questions, incident severity, required resources, response
recommendations, potential developments and resolution conditions.

## 6.1 Calls as YAML files

Every call should be defined externally in YAML.

``` yaml
call_id: FIRE-RTC-001
title: Road Traffic Collision
service: fire_rescue
category: road_traffic_collision
difficulty: intermediate

initial_information:
  caller_type: member_of_public
  location:
    type: road
    description: dual_carriageway
  summary: >
    A caller reports a collision involving two vehicles.
    One vehicle appears to be smoking.

call_dialogue:
  opening:
    caller: >
      There's been a crash just ahead of us.
      One of the cars is smoking.

  questions:
    - id: vehicle_count
      question: "How many vehicles are involved?"
      answers:
        - answer: "Two vehicles."
          information:
            vehicles_involved: 2
        - answer: "There are at least three."
          information:
            vehicles_involved: 3

    - id: casualties
      question: "Is anyone injured or trapped?"
      answers:
        - answer: "Someone is trapped."
          information:
            persons_trapped: true
        - answer: "Everyone appears to be out."
          information:
            persons_trapped: false

    - id: fire
      question: "Can you see any flames or smoke?"
      answers:
        - answer: "There is smoke coming from the engine."
          information:
            fire_risk: possible
        - answer: "There are flames."
          information:
            fire_present: true

dispatch:
  recommended_resources:
    - vehicle_type: rescue_pump
      quantity: 1
    - vehicle_type: ambulance
      quantity: 1
    - vehicle_type: police_response_car
      quantity: 1

incident_progression:
  stages:
    - stage: initial
      duration_seconds: 120
    - stage: escalation
      condition: fire_present
      duration_seconds: 60
    - stage: resolution
      condition: incident_secured
```

## 6.2 Call dialogue engine

The call handling system should support branching dialogue. The player
should gather information rather than simply select a category and
dispatch immediately.

Potential questions include:

-   What has happened?
-   Where are you?
-   How many people are involved?
-   Is anyone injured?
-   Is anyone trapped?
-   Is there a fire?
-   Are weapons involved?
-   Is the incident still ongoing?
-   Are there hazards?
-   Can emergency services safely access the scene?

Questions should be defined by the call YAML.

## 6.3 Caller behaviour

Callers should have individual characteristics: calm, panicked,
confused, intoxicated, aggressive, uncooperative, unable to speak
clearly or unable to provide an accurate location.

Caller behaviour should influence dialogue, information accuracy, time
taken to gather information, incident uncertainty and call-handling
difficulty.

## 6.4 Incident progression

Incidents should continue developing after dispatch. A vehicle fire may
initially be reported as smoke from an engine and later escalate to a
confirmed fire. Trapped occupants may increase resource requirements.

Support escalation, de-escalation, additional casualties, hazard
development, additional resource requests and incident resolution.

## 6.5 Call API

``` python
calls.generate_call()
calls.load_call()
calls.start_call()
calls.get_available_questions()
calls.submit_answer()
calls.get_incident_information()
calls.complete_call()
```

# 7. Development Stage 5 --- Response Levels and Dispatch Priorities

## Objective

Create a configurable UK-inspired response system that determines how
emergency units respond to incidents.

Distinguish between **incident severity**, **dispatch priority** and
**vehicle response mode**. These should not be treated as the same
thing.

## 7.1 Incident priority

Suggested Bluewatch gameplay categories:

  Priority   Description
  ---------- -----------------------------------------------
  P1         Immediate threat to life
  P2         Serious emergency requiring urgent attendance
  P3         Priority incident requiring prompt attendance
  P4         Routine incident
  P5         Scheduled or non-emergency task

These are Bluewatch categories and should be configurable.

## 7.2 Vehicle response levels

### Response 0 --- Routine

-   Normal driving.
-   No emergency warning equipment.
-   Standard road-speed assumptions.
-   Used for routine tasks and non-urgent incidents.

### Response 1 --- Priority

-   Urgent attendance.
-   Emergency warning equipment may be used according to service policy.
-   Increased speed where appropriate.
-   Greater emphasis on reaching the incident promptly.

### Response 2 --- Emergency

-   Emergency response.
-   Blue lights and sirens where appropriate.
-   Higher achievable speeds.
-   Increased risk and responsibility.
-   Greater consideration of junctions and road hazards.

### Response 3 --- Critical

-   Reserved for the most serious incidents.
-   Highest simulated urgency.
-   Increased operational risk.
-   Requires appropriate justification.

These response levels should be configurable by service and must not
imply that all UK emergency services use the same numbered system.

## 7.3 Response speed bands

The response mode should influence achievable speed on each road
segment.

``` yaml
response_profiles:
  routine:
    speed_multiplier: 1.0
    emergency_lights: false
    siren: false

  priority:
    speed_multiplier: 1.15
    emergency_lights: true
    siren: false

  emergency:
    speed_multiplier: 1.35
    emergency_lights: true
    siren: true

  critical:
    speed_multiplier: 1.50
    emergency_lights: true
    siren: true
```

These multipliers are simulation parameters, not recommended real-world
driving speeds.

The final speed should consider road conditions, legal constraints,
vehicle capability and response mode. For example:

``` python
achievable_speed = min(
    road_speed,
    vehicle_speed,
    response_speed
)
```

Additional road and safety factors should then be applied. The
simulation should never assume that emergency response allows a vehicle
to travel at maximum speed on every road.

## 7.4 Dispatch recommendations

Recommend resources based on incident type, priority, location,
available units, capabilities, distance, ETA, station coverage and
specialist requirements.

The player should retain control over dispatch decisions. The system
should provide recommendations rather than automatically dispatching
every incident.

## 7.5 Dispatch API

``` python
dispatch.get_recommended_units()
dispatch.get_incident_priority()
dispatch.assign_unit()
dispatch.cancel_assignment()
dispatch.update_response_level()
dispatch.request_additional_resources()
dispatch.complete_dispatch()
```

# 8. Development Stage 6 --- UK-Specific Service Codes and Keywords

## Objective

Create a service-specific terminology and classification system
reflecting the UK emergency services environment. All keywords and codes
should be stored in YAML.

The system should support ambulance, fire and rescue, and police
terminology.

**Important realism note:** The colour-coded codes below are fictional
Bluewatch classifications. They are not universal NHS, police or
fire-service dispatch codes. Actual terminology and procedures vary by
organisation and region.

## 8.1 Ambulance incident keywords

  Code         Bluewatch meaning
  ------------ ----------------------------------
  AMB YELLOW   Lower-acuity incident
  AMB ORANGE   Urgent incident
  AMB RED      High-acuity emergency
  AMB PURPLE   Critical or exceptional incident

Example:

``` yaml
code_id: AMB_RED
service: ambulance
category: high_acuity
description: >
  A serious medical emergency requiring
  urgent ambulance attendance.
default_response: emergency
recommended_resources:
  - ambulance
```

## 8.2 Fire and rescue keywords

  Code          Bluewatch meaning
  ------------- -----------------------------------------
  FIRE YELLOW   Minor fire or lower-risk incident
  FIRE ORANGE   Significant fire or rescue incident
  FIRE RED      Serious fire or immediate danger
  FIRE PURPLE   Major incident or specialist escalation

Example:

``` yaml
code_id: FIRE_RED
service: fire_rescue
category: serious_fire
recommended_resources:
  - rescue_pump
  - additional_fire_appliance
response_level: emergency
```

## 8.3 Police keywords

  Code         Bluewatch meaning
  ------------ -----------------------------------------
  POL YELLOW   Routine police attendance
  POL ORANGE   Priority police incident
  POL RED      Immediate threat or serious emergency
  POL PURPLE   Major incident or specialist escalation

Example:

``` yaml
code_id: POL_RED
service: police
category: immediate_threat
recommended_resources:
  - police_response_car
response_level: emergency
```

## 8.4 Code flexibility

Support multiple codes per incident, multi-agency incidents, automatic
code recommendations, manual selection, code changes during an incident,
additional resource requirements and service-specific response rules.

# 9. Development Stage 7 --- Response Grades and Service Procedures

## Objective

Implement service-specific response procedures and operational
terminology separately from the colour-coded keyword system.

### Police response grades

Support configurable grades such as immediate response, priority
response, scheduled response and resolution without attendance. Exact
terminology should be configurable to reflect different UK police
forces.

### Ambulance response categories

Support emergency response, urgent response, routine response, telephone
advice, referral to another service and no ambulance required.

The simulation may use NHS-inspired clinical categories, but should not
imply that a single set of dispatch codes applies across all ambulance
trusts.

### Fire and rescue response

Support initial appliance attendance, additional appliance requests,
specialist resource requests, incident command, major incident
escalation, fire investigation, stand-down and return to station.

### Incident command

Major incidents should introduce an incident command system. The player
should be able to establish an incident commander, request additional
resources, assign staging areas, establish operational sectors,
coordinate multiple services and track resource commitment.

# 10. Development Stage 8 --- Personnel and Crew Management

## Objective

Introduce personnel as operational resources rather than treating
vehicles as independent units.

Personnel data should include personnel identifier, rank or role,
service, station, qualifications, experience, availability and current
assignment.

## 10.1 Crew requirements

Vehicles should have minimum crew requirements.

``` yaml
vehicle_type: rescue_pump

crew_requirements:
  minimum:
    firefighters: 4
  preferred:
    firefighters: 5

qualifications:
  required:
    - appliance_operator
```

A vehicle should not become available if its crew requirements are not
satisfied.

## 10.2 Personnel gameplay

Potential systems include shift patterns, crew availability, fatigue,
training, specialist qualifications, leave, overtime and staff
shortages.

# 11. Development Stage 9 --- Communications and Radio System

## Objective

Create a realistic communications environment. The player should receive
and send messages through a radio and control-room interface.

Features should include unit status updates, arrival notifications,
requests for additional resources, requests for information, incident
updates, casualty updates, hospital destination requests, unit
unavailable notifications and radio acknowledgements.

Example:

``` yaml
message_id: RADIO-001
unit_id: FIRE-001
message_type: status_update
message: "Fire appliance on scene."

status_change:
  from: en_route
  to: on_scene
```

## Radio API

``` python
communications.send_message()
communications.receive_message()
communications.get_unit_messages()
communications.update_unit_status()
communications.log_message()
```

# 12. Development Stage 10 --- Simulation Engine

## Objective

Create a central simulation engine controlling time, incidents, vehicles
and operational events independently of the graphical interface.

Responsibilities include simulation time, incident progression, vehicle
movement, unit status changes, call generation, incident escalation,
resource availability, traffic conditions, weather and shift changes.

## 12.1 Simulation clock

Suggested player controls:

-   Pause.
-   Normal speed.
-   2× speed.
-   4× speed.
-   8× speed.

Use a controlled time-step system. Vehicle movement, incident timers and
ETA calculations should remain consistent regardless of UI frame rate.

# 13. Development Stage 11 --- Multi-Window PyQt6 Interface

## Objective

Build the control-room interface using separate operational windows.

### Main dispatch window

Incoming calls, active incidents, unit availability, dispatch
recommendations and operational notifications.

### GIS window

Geographical map, incident markers, unit markers, station locations,
route overlays and unit status.

### Call handling window

Caller information, dialogue, location information, question selection,
incident classification and dispatch recommendations.

### Incident management window

Incident details, assigned resources, incident timeline, current
response level, additional resource requests and incident progression.

### Resource management window

Available units, unit status, vehicle capabilities, personnel and
current assignments.

### Settings window

Simulation speed, response rules, vehicle behaviour, call generation,
traffic, weather, difficulty and geographical region.

## 13.1 Window communication

Windows should not directly manipulate one another. They should
communicate through the application controller and shared event system.

Example:

``` python
event_bus.publish(
    "incident.created",
    incident_id
)
```

The GIS, dispatch and incident windows can then update independently.

# 14. Development Stage 12 --- Traffic, Weather and Road Conditions

## Objective

Introduce environmental conditions that affect emergency response times.

### Traffic

Traffic should influence vehicle speed, junction delays, route
selection, incident access and ETA. Conditions may vary by time of day,
road type, location, weather, special events and existing incidents.

### Weather

Potential conditions include rain, heavy rain, fog, snow, ice and high
winds.

Weather should affect vehicle speed, braking distance, visibility,
incident probability and road accessibility.

### Road closures

Support roadworks, accidents, temporary closures, flooded roads,
restricted access and emergency roadblocks. The routing engine should be
able to avoid affected road segments.

# 15. Development Stage 13 --- UK-Specific Gameplay Systems

## Objective

Make Bluewatch: 999 feel distinctly British rather than like a generic
emergency dispatch simulator.

### 15.1 UK emergency service structure

Support different operational organisations and service types,
including:

-   Metropolitan-style police forces.
-   County police forces.
-   Fire and rescue services.
-   NHS ambulance trusts.
-   Air ambulance services.
-   Coastguard.
-   Mountain rescue.
-   British Transport Police.
-   National Highways traffic officers.

The system should allow different geographical regions to define their
own service structures.

### 15.2 UK locations

Support towns, cities, villages, motorways, dual carriageways, rural
roads, industrial estates, hospitals, airports, ports, railway stations,
coastlines and national parks.

### 15.3 UK terminology

Use British terminology throughout the interface, including control
room, appliance, ambulance station, fire station, police station,
motorway, carriageway, casualty, incident, mobilisation, on scene and
stand down.

### 15.4 Hospital system

Ambulance units should be able to transport patients to hospitals.

Hospitals should have a location, emergency department, capacity,
specialist facilities and current availability.

The ambulance system should consider travel time, hospital suitability,
patient requirements and hospital capacity.

### 15.5 Major incidents

Potential scenarios include multiple vehicle collisions, large fires,
terrorist incidents, flooding, severe weather, industrial accidents,
chemical incidents and mass casualty events.

These incidents should require multi-agency coordination.

# 16. Development Stage 14 --- Incident Content and Scenario Library

## Objective

Build a large library of detailed incidents. Each incident should be
authored as a YAML file and loaded dynamically.

### Police incidents

-   Burglary.
-   Robbery.
-   Assault.
-   Domestic incident.
-   Missing person.
-   Road traffic collision.
-   Suspicious vehicle.
-   Public disorder.
-   Weapons incident.
-   Pursuit.
-   Welfare check.

### Fire and rescue incidents

-   House fire.
-   Commercial fire.
-   Vehicle fire.
-   Road traffic collision.
-   Water rescue.
-   Industrial incident.
-   Hazardous materials incident.
-   Building collapse.
-   Flooding.
-   Animal rescue.

### Ambulance incidents

-   Cardiac arrest.
-   Chest pain.
-   Breathing difficulty.
-   Serious trauma.
-   Road traffic collision.
-   Falls.
-   Stroke.
-   Overdose.
-   Mental health crisis.
-   Paediatric emergency.

## 16.1 Scenario complexity

Each incident should have multiple possible outcomes.

For example, a reported domestic incident may develop into a routine
welfare check, serious assault, weapons incident, medical emergency or
request for additional police units.

The incident should evolve based on the information gathered and the
player's decisions.

# 17. Development Stage 15 --- Save System and Campaign Progression

## Objective

Allow players to save operational progress and develop a persistent
control room.

Save data should preserve simulation time, current incidents, unit
positions, unit status, station resources, personnel, incident history,
player settings and campaign progression.

Potential progression systems include new geographical regions,
additional stations, specialist units, larger operational areas,
increased incident complexity, performance ratings, budget management
and service reputation.

# 18. Development Stage 16 --- Modding and YAML Content Support

## Objective

Allow users to add their own content without modifying the Python source
code.

Users should be able to create new vehicles, stations, incidents, call
scripts, response profiles, equipment and geographical regions.

## 18.1 YAML validation

The application should validate YAML files before loading them.

Validation should check required fields, valid identifiers, correct data
types, vehicle references, station references, incident references,
response-level references and equipment references.

Invalid files should generate readable error messages.

The application should also support content reload so developers can
edit YAML files and reload them without restarting the entire game.

# 19. Development Stage 17 --- Polish, Testing and Release

## Objective

Prepare the simulation for public release.

Testing should include GIS route testing, vehicle movement testing,
incident progression testing, YAML validation, dispatch logic testing,
UI testing, save/load testing and performance testing.

The simulation should remain responsive with hundreds of units, multiple
active incidents, large geographical areas, multiple open windows and
frequent vehicle position updates.

Release preparation should include application packaging, installer,
configuration documentation, user manual, modding documentation,
tutorial and initial scenario library and geographical region.

# 20. Shared API and System Integration

The most important technical decision is to establish a common API
between all systems.

## 20.1 Core services

  Service                 Responsibility
  ----------------------- -----------------------------------
  GISService              Maps, routes, coordinates and ETA
  VehicleService          Vehicle performance and movement
  UnitService             Unit status and availability
  StationService          Stations and resource inventories
  CallService             Call generation and dialogue
  IncidentService         Incident creation and progression
  DispatchService         Resource allocation and response
  CommunicationsService   Radio and operational messages
  SimulationService       Time and simulation updates
  ConfigurationService    YAML loading and validation

## 20.2 Example integrated workflow

When a new emergency call arrives:

1.  CallService loads the call YAML.
2.  CallService begins the dialogue.
3.  The player gathers information.
4.  IncidentService creates an incident.
5.  DispatchService determines recommended resources.
6.  StationService identifies available units.
7.  GISService calculates routes.
8.  VehicleService begins movement.
9.  CommunicationsService receives status updates.
10. IncidentService tracks incident progression.
11. SimulationService updates the incident and vehicles.
12. The UI receives events and updates the relevant windows.

This structure allows each system to be developed independently while
remaining fully integrated.

# 21. Recommended Initial YAML Structure

``` text
data/
│
├── config/
│   ├── general.yaml
│   ├── simulation.yaml
│   ├── gis.yaml
│   └── dispatch.yaml
│
├── vehicles/
│   ├── police/
│   ├── ambulance/
│   └── fire_rescue/
│
├── stations/
│   ├── police/
│   ├── ambulance/
│   └── fire_rescue/
│
├── incidents/
│   ├── police/
│   ├── ambulance/
│   └── fire_rescue/
│
├── calls/
│   ├── police/
│   ├── ambulance/
│   └── fire_rescue/
│
├── response_levels/
│   ├── police.yaml
│   ├── ambulance.yaml
│   └── fire_rescue.yaml
│
├── equipment/
├── personnel/
└── regions/
    └── london/
```

# 22. Suggested Minimum Viable Product

The first playable version should be deliberately limited.

It should include:

-   One geographical region.
-   One police station.
-   One fire station.
-   One ambulance station.
-   A small number of vehicles.
-   A working GIS map.
-   Basic vehicle routing.
-   Dynamic vehicle movement.
-   A simple call-handling interface.
-   YAML-based incidents.
-   A basic dispatch system.
-   Unit status tracking.
-   A working simulation clock.

The first version does not need advanced traffic, personnel management,
major incidents or campaign progression.

The priority should be to make the core dispatch loop work reliably.

# 23. Recommended Development Order

  Stage   System
  ------- --------------------------------------
  0       Project foundation and API
  1       GIS and geographical simulation
  2       Vehicle and unit system
  3       Stations and resources
  4       Incident and call generation
  5       Response levels and dispatch
  6       Service keywords and codes
  7       Response grades and procedures
  8       Personnel and crew management
  9       Communications and radio
  10      Simulation engine
  11      Multi-window PyQt6 interface
  12      Traffic, weather and road conditions
  13      UK-specific gameplay systems
  14      Incident content library
  15      Save system and campaign
  16      Modding and YAML support
  17      Testing and release

The stages should be developed incrementally. Each should produce a
functional system that can be tested before moving to the next.

# 24. Final Development Vision

Bluewatch: 999 should ultimately feel like operating a real emergency
services control room, rather than simply assigning vehicles to
incidents.

The player should be required to gather accurate information, make
decisions under uncertainty, select appropriate response levels, manage
limited resources, understand geographical coverage, coordinate multiple
agencies, monitor incidents as they develop and respond to changing
circumstances.

The combination of a GIS-based dispatch system, detailed YAML-driven
incidents, realistic vehicle performance, station resource management
and UK-specific operational procedures should provide the foundation for
a distinctive and expandable emergency services simulation.

**The first major milestone should be a working GIS dispatch
prototype:** a unit at a station receives a call, is assigned a
destination, follows a route through the road network, moves at a
vehicle- and response-specific speed, and reports its arrival through
the shared API.

Once that system works, the rest of Bluewatch: 999 can be built around
it.
