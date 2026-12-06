"""YAML configuration loader with Pydantic-backed schema validation.

The runtime is data-driven: vehicles, stations, response profiles and so on
all live in ``data/**/*.yaml``. Each data category has a Pydantic model (see
:mod:`bluewtach_999.core.models`); the config manager loads a file, validates
it against the requested model, and raises a readable error if invalid.

The manager knows two roots: the shipped data directory (packaged with the
app) and an optional user content directory (for mods). The user directory
shadows the shipped one so players can override entries without editing the
distribution.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import TypeVar

import yaml
from platformdirs import user_data_dir
from pydantic import BaseModel, ValidationError

from .logging_manager import get_logger

_log = get_logger(__name__)
_APP_NAME = "bluewatch-999"

T = TypeVar("T", bound=BaseModel)


class ConfigError(Exception):
    """Raised when a YAML file fails to load or validate."""


def project_data_dir() -> Path:
    """Return the shipped ``data/`` directory bundled with the source tree.

    Resolved relative to this file so it works whether run from source or from
    an installed package layout.
    """
    return Path(__file__).resolve().parents[3] / "data"


def user_content_dir() -> Path:
    directory = Path(user_data_dir(_APP_NAME)) / "content"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


class ConfigManager:
    """Load and validate YAML content from the data roots."""

    def __init__(self, roots: Iterable[Path] | None = None) -> None:
        if roots is None:
            roots = (user_content_dir(), project_data_dir())
        self.roots: tuple[Path, ...] = tuple(roots)

    def resolve(self, relative: str | Path) -> Path:
        """Find ``relative`` by searching roots in order. User roots win."""
        rel = Path(relative)
        for root in self.roots:
            candidate = root / rel
            if candidate.exists():
                return candidate
        raise ConfigError(f"No data file matches {rel} under {list(map(str, self.roots))}")

    def load_raw(self, relative: str | Path) -> object:
        path = self.resolve(relative)
        try:
            with path.open("r", encoding="utf-8") as fh:
                return yaml.safe_load(fh)
        except yaml.YAMLError as err:
            raise ConfigError(f"YAML error in {path}: {err}") from err

    def load(self, relative: str | Path, model: type[T]) -> T:
        data = self.load_raw(relative)
        if not isinstance(data, dict):
            raise ConfigError(f"{relative} must contain a mapping at the top level")
        try:
            return model.model_validate(data)
        except ValidationError as err:
            raise ConfigError(f"Validation failed for {relative}:\n{err}") from err

    def load_all(self, subdir: str | Path, model: type[T]) -> list[T]:
        """Load every ``*.yaml``/``*.yml`` file under ``subdir`` across roots.

        Files in user roots override shipped files with the same relative path.
        """
        seen: dict[Path, Path] = {}
        for root in self.roots:
            base = root / subdir
            if not base.exists():
                continue
            for path in sorted(base.rglob("*.yml")) + sorted(base.rglob("*.yaml")):
                rel = path.relative_to(root)
                seen.setdefault(rel, path)

        results: list[T] = []
        for rel, path in seen.items():
            try:
                with path.open("r", encoding="utf-8") as fh:
                    raw = yaml.safe_load(fh)
            except yaml.YAMLError as err:
                raise ConfigError(f"YAML error in {path}: {err}") from err
            if not isinstance(raw, dict):
                raise ConfigError(f"{path} must contain a mapping at the top level")
            try:
                results.append(model.model_validate(raw))
            except ValidationError as err:
                raise ConfigError(f"Validation failed for {rel}:\n{err}") from err
            _log.debug("loaded_config", path=str(path))
        return results
