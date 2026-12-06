"""Phase 12 triage catalogue + matcher tests."""

from __future__ import annotations

from bluewtach_999.app.config_manager import ConfigManager
from bluewtach_999.core.enums import PathwayFlag
from bluewtach_999.core.models import TriageCatalogue
from bluewtach_999.modules.triage.service import TriageService


def test_shipped_catalogue_loads() -> None:
    cfg = ConfigManager()
    catalogues = cfg.load_all("triage/ampds", TriageCatalogue)
    determinants = [d for c in catalogues for d in c.determinants]
    codes = {d.code for d in determinants}
    assert len(codes) == len(determinants), "duplicate determinant codes"
    assert len(determinants) >= 10


def test_match_longest_keyword_wins_on_tied_acuity() -> None:
    cfg = ConfigManager()
    svc = TriageService(config=cfg)
    svc.load()
    d = svc.match("female labour contractions")
    assert d is not None
    assert d.code == "24-B-2"


def test_higher_acuity_wins_ambiguous_keywords() -> None:
    cfg = ConfigManager()
    svc = TriageService(config=cfg)
    svc.load()
    # "chest pain" is in C-1 STEMI (acuity 2) and shares keywords with
    # cardiac arrest (acuity 1). The cardiac arrest determinant has
    # the more specific keywords list; test acuity preference.
    d = svc.match("cardiac arrest, CPR in progress")
    assert d is not None
    assert d.code == "10-D-1"
    assert d.acuity == 1


def test_match_returns_none_on_no_hit() -> None:
    cfg = ConfigManager()
    svc = TriageService(config=cfg)
    svc.load()
    assert svc.match("unrelated noise") is None


def test_pathway_mapping_round_trips() -> None:
    cfg = ConfigManager()
    svc = TriageService(config=cfg)
    svc.load()
    d = svc.match("left-sided weakness and facial droop")
    assert d is not None
    assert d.provisional_pathway == PathwayFlag.STROKE
