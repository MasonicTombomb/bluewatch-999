# Bluewatch: 999

A UK emergency services dispatch simulator. Play the control room: take calls,
assess incidents, allocate police, fire and ambulance resources, and watch
units move across a real road network.

Bluewatch: 999 is a locally-run desktop application (PyQt6). There is no
server component; map and routing data are downloaded once on first launch
and cached on disk.

See [`Bluewatch_999_Development_Roadmap.md`](Bluewatch_999_Development_Roadmap.md)
for the full technical design, and
[`Bluewatch_999_Development_Plan.md`](Bluewatch_999_Development_Plan.md) for
the executable project plan and progress checklist.

## Status

Early development. Phase 0 (foundation) and Phase 1 (GIS core) are the
near-term focus. The first user-visible milestone is a working GIS dispatch
prototype in York: a unit at a station is assigned an incident, routes
through the real road network, and reports arrival.

## Requirements

- Python 3.12+
- [UV](https://docs.astral.sh/uv/) for environment and dependency management
- An internet connection on first launch (to download OpenStreetMap data for
  the configured region). Subsequent launches are fully offline.

## Install

```bash
git clone https://github.com/<your-fork>/bluewtach-999.git
cd bluewtach-999
uv sync
```

## Run

```bash
uv run bluewtach-999
```

On first launch the application downloads and caches the OSM road network
for the configured region (York by default) into the user data directory.
Later launches read from the cache.

## Develop

```bash
uv run ruff check
uv run mypy src
uv run pytest
```

Headless Qt tests require `pytest-qt`, which is pulled in automatically by
the dev dependencies.

## Project layout

```
src/bluewtach_999/
├── app/         # application services, event bus, config
├── core/        # dataclasses, enums, service protocols, event payloads
├── modules/     # gis, vehicles, stations, dispatch, incidents, calls, simulation, ...
├── ui/          # PyQt6 windows and the MapLibre map assets
data/            # YAML configuration, vehicles, stations, incidents, calls
tests/
docs/
```

## Data and content

Vehicles, stations, incidents, calls, response levels and road-speed
defaults all live under `data/**/*.yaml` and are interpreted at runtime.
See the roadmap document for the full schema and modding notes.

## Contributing

Small, well-scoped contributions are welcome. See [`CONTRIBUTING.md`](CONTRIBUTING.md)
for development setup, style and the licensing note for contributors.

Use the GitHub issue templates to report bugs or request features. For
security issues, see [`SECURITY.md`](SECURITY.md).

## Attribution

Map data © OpenStreetMap contributors (ODbL). See [`NOTICE`](NOTICE).

## License

Source-available under the [PolyForm Noncommercial License 1.0.0](LICENSE).

You are welcome to read, run, modify and share this project for personal,
educational, research and other non-commercial purposes. **Commercial use is
not granted** by this license: the copyright holder reserves all rights to
distribute paid versions of Bluewatch: 999 and to grant separate commercial
licenses on negotiated terms.

Copyright © 2026 Thomas Scott. All rights reserved.

For commercial licensing enquiries, open an issue on this repository.
