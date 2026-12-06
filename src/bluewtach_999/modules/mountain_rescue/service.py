"""MountainRescueService — opt-in MRT registry (Phase 13)."""

from __future__ import annotations

from dataclasses import dataclass, field

from ...app.config_manager import ConfigManager
from ...app.logging_manager import get_logger
from ...core.models import MountainRescueTeam, TerrainTag

_log = get_logger(__name__)


class MountainRescueError(Exception):
    pass


@dataclass
class MountainRescueService:
    config: ConfigManager
    enabled: bool = False
    _teams: dict[str, MountainRescueTeam] = field(default_factory=dict)

    def load_all(self) -> None:
        if not self.enabled:
            return
        for team in self.config.load_all("mountain_rescue", MountainRescueTeam):
            if team.team_id in self._teams:
                raise MountainRescueError(
                    f"Duplicate MRT team {team.team_id!r}"
                )
            self._teams[team.team_id] = team
        _log.info("mountain_rescue_loaded", count=len(self._teams))

    def all(self) -> list[MountainRescueTeam]:
        return list(self._teams.values())

    def get(self, team_id: str) -> MountainRescueTeam:
        try:
            return self._teams[team_id]
        except KeyError as err:
            raise MountainRescueError(f"Unknown MRT team {team_id!r}") from err

    def assets_for_terrain(self, terrain: TerrainTag) -> list[tuple[str, str]]:
        """Return ``(team_id, asset_id)`` pairs that can access the terrain."""
        out: list[tuple[str, str]] = []
        for team in self._teams.values():
            for asset in team.assets:
                if terrain in asset.terrain:
                    out.append((team.team_id, asset.asset_id))
        return out

    @property
    def is_loaded(self) -> bool:
        return bool(self._teams)
