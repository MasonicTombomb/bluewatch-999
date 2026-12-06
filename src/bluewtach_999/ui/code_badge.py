"""Bluewatch colour-code badge.

A small coloured chip with the code text (e.g. ``FIRE RED``). Clicking
or hovering shows the mandatory disclaimer: this is a Bluewatch
classification, not a real UK dispatch code.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QLabel

from ..core.models import ServiceCode

_COLOUR_HEX: dict[str, str] = {
    "red": "#e65050",
    "orange": "#f08a3e",
    "yellow": "#e5c82c",
    "green": "#4EA12F",
    "purple": "#9b59d4",
    "blue": "#3bb4ff",
}


def _text_on(colour: str) -> str:
    # Yellow/green read better with dark text; red/purple/orange with white.
    return "#101316" if colour in {"yellow", "green"} else "#ffffff"


def make_code_badge(code: ServiceCode) -> QLabel:
    """Build a styled QLabel badge for ``code``.

    The badge uses :attr:`ServiceCode.colour` for the background and
    carries the ``disclaimer`` text as its tooltip.
    """
    label = QLabel(code.code)
    bg = _COLOUR_HEX.get(code.colour, "#3b3f4a")
    fg = _text_on(code.colour)
    label.setStyleSheet(
        f"background-color: {bg}; color: {fg};"
        " padding: 2px 6px; border-radius: 3px;"
        " font-weight: 700; letter-spacing: 0.05em;"
    )
    font = QFont()
    font.setPointSize(9)
    font.setBold(True)
    label.setFont(font)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setToolTip(code.disclaimer)
    return label
