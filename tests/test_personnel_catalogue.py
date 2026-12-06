"""Phase 7 personnel-catalogue validation.

Every roster YAML must load. Every station that houses vehicles must
have, in its on-duty roster, enough staff with the right ``crew_role``
tags to crew at least ONE of each vehicle class the station holds.
"""

from __future__ import annotations

from collections import Counter

import pytest

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.core.enums import Service
from bluewtach_999.core.models import PersonnelRoster, Station, VehicleProfile


def _vehicle_profiles() -> dict[str, VehicleProfile]:
    cfg = ConfigManager()
    return {v.vehicle_profile: v for v in cfg.load_all("vehicles", VehicleProfile)}


def _rosters_by_station() -> dict[str, PersonnelRoster]:
    cfg = ConfigManager()
    return {r.station_id: r for r in cfg.load_all("personnel", PersonnelRoster)}


def _stations() -> list[Station]:
    cfg = ConfigManager()
    return cfg.load_all("stations", Station)


@pytest.mark.parametrize(
    "roster",
    _rosters_by_station().values(),
    ids=lambda r: r.station_id,
)
def test_personnel_yaml_loads(roster: PersonnelRoster) -> None:
    assert roster.service in Service
    assert roster.personnel
    for p in roster.personnel:
        assert p.person_id
        assert p.crew_role
        assert p.rank


def test_every_station_can_crew_one_of_each_vehicle_class() -> None:
    profiles = _vehicle_profiles()
    rosters = _rosters_by_station()
    stations = _stations()
    for station in stations:
        roster = rosters.get(station.station_id)
        assert roster is not None, (
            f"Station {station.station_id} has no personnel roster"
        )
        on_duty_roles: Counter[str] = Counter(
            p.crew_role for p in roster.personnel if p.on_duty
        )
        for unit_spec in station.units:
            profile = profiles[unit_spec.vehicle_profile]
            minimum = profile.crew_requirements.minimum
            if not minimum:
                continue
            for role, needed in minimum.items():
                assert on_duty_roles.get(role, 0) >= needed, (
                    f"Station {station.station_id} short on {role!r} for "
                    f"vehicle class {profile.vehicle_profile!r}: "
                    f"needs {needed}, has {on_duty_roles.get(role, 0)}"
                )
