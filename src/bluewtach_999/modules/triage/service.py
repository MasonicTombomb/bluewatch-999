"""TriageService — MPDS/AMPDS-style call-keyword matcher (Phase 12).

Load the shipped catalogue once, expose longest-prefix match on
call keywords and a lookup by determinant code. When multiple
determinants match the same text, the highest-acuity (lowest
acuity integer) wins; ties break on longer keyword first.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ...app.config_manager import ConfigManager
from ...app.logging_manager import get_logger
from ...core.models import TriageCatalogue, TriageDeterminant

_log = get_logger(__name__)


class TriageError(Exception):
    pass


@dataclass
class TriageService:
    config: ConfigManager
    _by_code: dict[str, TriageDeterminant] = field(default_factory=dict)
    _catalogue: TriageCatalogue | None = None

    def load(self) -> None:
        catalogues = self.config.load_all("triage/ampds", TriageCatalogue)
        determinants: list[TriageDeterminant] = []
        for cat in catalogues:
            determinants.extend(cat.determinants)
        for d in determinants:
            if d.code in self._by_code:
                raise TriageError(f"Duplicate determinant {d.code!r}")
            self._by_code[d.code] = d
        self._catalogue = TriageCatalogue(determinants=determinants)
        _log.info("triage_catalogue_loaded", count=len(determinants))

    def determinant(self, code: str) -> TriageDeterminant:
        try:
            return self._by_code[code]
        except KeyError as err:
            raise TriageError(f"Unknown determinant {code!r}") from err

    def all(self) -> list[TriageDeterminant]:
        return list(self._by_code.values())

    def match(self, text: str) -> TriageDeterminant | None:
        """Return the best-matching determinant for free text."""
        if not text or self._catalogue is None:
            return None
        hay = text.casefold()
        best: tuple[int, int, TriageDeterminant] | None = None
        for d in self._by_code.values():
            for kw in d.keywords:
                k = kw.casefold()
                if k in hay:
                    candidate = (-d.acuity, len(k), d)
                    if best is None or candidate > (
                        -best[2].acuity,
                        best[1],
                        best[2],
                    ):
                        best = candidate
                    break
        return best[2] if best else None
