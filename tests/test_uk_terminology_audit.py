"""Phase 13 UK terminology audit.

Grep ``src/``, ``data/`` and ``docs/`` for the disallowed US-isms
listed in ``docs/style/uk_terms.md``. The audit is case-insensitive
and word-bounded (``\\b…\\b``), so hits like ``gas_stations`` or
``911_alt`` still match. Files inside the allowlist are skipped by
design — the style doc and the audit test itself name the tokens.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCAN_DIRS = ("src", "data", "docs")

DISALLOWED = (
    r"9-1-1",
    r"ambulance driver",
    r"fire truck",
    r"gas station",
    r"night stick",
    r"nightstick",
    r"cops",
    r"precinct",
)

# Paths relative to REPO_ROOT that are allowed to mention the tokens.
ALLOWLIST = {
    Path("docs/style/uk_terms.md"),
    Path("tests/test_uk_terminology_audit.py"),
}

EXTENSIONS = {".py", ".md", ".yaml", ".yml", ".html", ".js"}


def _candidate_files() -> list[Path]:
    out: list[Path] = []
    for sub in SCAN_DIRS:
        base = REPO_ROOT / sub
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if not p.is_file():
                continue
            if p.suffix not in EXTENSIONS:
                continue
            rel = p.relative_to(REPO_ROOT)
            if rel in ALLOWLIST:
                continue
            out.append(p)
    return out


@pytest.mark.parametrize(
    "token", DISALLOWED, ids=lambda t: t.replace(" ", "_")
)
def test_no_disallowed_us_terminology(token: str) -> None:
    pattern = re.compile(rf"\b{token}\b", flags=re.IGNORECASE)
    offenders: list[str] = []
    for path in _candidate_files():
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if pattern.search(text):
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert not offenders, (
        f"Token {token!r} found in: {offenders}. Rephrase to UK English "
        f"or add the file to ALLOWLIST with a reason."
    )
