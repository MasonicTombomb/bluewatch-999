"""Monochrome SVG icon factory (Phase 10).

Icons live in ``resources/icons/<name>.svg`` as single-path monochrome
strokes using the token ``{{color}}`` as a placeholder. The factory
substitutes the token with the requested hex colour and renders the
SVG to a :class:`QIcon`. Icons are cached per (name, colour).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PyQt6.QtCore import QByteArray, Qt
from PyQt6.QtGui import QIcon, QImage, QPixmap
from PyQt6.QtSvg import QSvgRenderer


def _icons_root() -> Path:
    return Path(__file__).resolve().parent.parent / "resources" / "icons"


@lru_cache(maxsize=256)
def _render(name: str, color: str, size: int) -> QPixmap:
    path = _icons_root() / f"{name}.svg"
    if not path.exists():
        return QPixmap()
    svg = path.read_text(encoding="utf-8").replace("{{color}}", color)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    from PyQt6.QtGui import QPainter

    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    return QPixmap.fromImage(image)


def icon(name: str, color: str, *, size: int = 20) -> QIcon:
    return QIcon(_render(name, color, size))


def clear_cache() -> None:
    _render.cache_clear()
