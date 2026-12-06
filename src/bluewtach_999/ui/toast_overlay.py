"""Transient non-blocking toast overlay — Phase 17 polish.

Pops a short banner at the bottom-right of the parent window when a
high-priority event lands (new P1 incident, major-incident declaration).
The toast animates in, holds for a few seconds, and fades itself out
without stealing focus.

Usage::

    overlay = ToastOverlay(parent)
    overlay.show_message("New P1 — Cardiac arrest · AMB-23", colour="#e65050")
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QTimer,
)
from PyQt6.QtGui import QColor, QFont, QPalette
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QWidget,
)

from ..app.application import Application
from ..core.enums import Priority
from ..core.events import (
    TOPIC_INCIDENT_CREATED,
    TOPIC_INCIDENT_ESCALATED,
    IncidentCreated,
)
from . import theme


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


class _Toast(QFrame):
    def __init__(self, parent: QWidget, text: str, accent: str) -> None:
        super().__init__(parent)
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(theme.BG_PANEL))
        self.setPalette(pal)
        self.setStyleSheet(
            f"background-color: {theme.BG_PANEL};"
            f" border-left: 4px solid {accent};"
            " border-radius: 4px;"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 16, 8)
        lay.setSpacing(10)

        accent_lbl = QLabel("●")
        accent_lbl.setStyleSheet(f"color: {accent};")
        lay.addWidget(accent_lbl)

        msg = QLabel(text)
        font = QFont()
        font.setWeight(QFont.Weight.Bold)
        msg.setFont(font)
        msg.setStyleSheet(f"color: {theme.TEXT_PRIMARY};")
        msg.setWordWrap(False)
        lay.addWidget(msg)

        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(0.0)
        self.setGraphicsEffect(self._effect)

    def fade_in(self) -> QPropertyAnimation:
        anim = QPropertyAnimation(self._effect, b"opacity", self)
        anim.setDuration(180)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.start()
        return anim

    def fade_out(self, on_done: Callable[[], None]) -> None:
        anim = QPropertyAnimation(self._effect, b"opacity", self)
        anim.setDuration(260)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.Type.InCubic)
        anim.finished.connect(on_done)
        anim.start()
        self._out_anim = anim  # keep a ref


class ToastOverlay:
    """Attached to the Dispatch Console; stacks toasts bottom-right."""

    def __init__(
        self,
        parent: QWidget,
        app: Application,
        *,
        bottom_margin: int = 44,
    ) -> None:
        self.parent = parent
        self.app = app
        self._bottom_margin = bottom_margin
        self._toasts: list[_Toast] = []

        bus = app.event_bus
        bus.subscribe(
            TOPIC_INCIDENT_CREATED, self._on_incident_created, deliver=_qt_deliver
        )
        bus.subscribe(
            TOPIC_INCIDENT_ESCALATED,
            self._on_escalated,
            deliver=_qt_deliver,
        )

    # ------------------------------------------------------------------

    def show_message(
        self, text: str, *, accent: str = theme.STATUS_WARN, hold_ms: int = 4200
    ) -> None:
        toast = _Toast(self.parent, text, accent)
        toast.adjustSize()
        self._position(toast)
        toast.show()
        self._toasts.append(toast)
        toast.fade_in()
        QTimer.singleShot(hold_ms, lambda t=toast: self._dismiss(t))

    # ------------------------------------------------------------------

    def _on_incident_created(self, payload: Any) -> None:
        if not isinstance(payload, IncidentCreated):
            return
        if payload.priority != Priority.P1.value:
            return
        accent = theme.priority_colour(payload.priority)
        self.show_message(
            f"{payload.priority} · {payload.service.value.upper()} · "
            f"{payload.title}",
            accent=accent,
        )

    def _on_escalated(self, payload: Any) -> None:
        inc_id = getattr(payload, "incident_id", None) or "unknown"
        new_pri = getattr(payload, "new_priority", None)
        label = f"Escalated · {inc_id}"
        if new_pri is not None:
            label += f" → {new_pri}"
        self.show_message(
            label,
            accent=theme.STATUS_WARN,
            hold_ms=6000,
        )

    # ------------------------------------------------------------------

    def _position(self, toast: _Toast) -> None:
        pr = self.parent.rect()
        x = pr.right() - toast.width() - 20
        y = pr.bottom() - self._bottom_margin - toast.height()
        # Stack any live toasts above the new one.
        for existing in self._toasts:
            if existing is toast:
                continue
            y -= existing.height() + 6
        toast.move(x, y)

    def _dismiss(self, toast: _Toast) -> None:
        if toast not in self._toasts:
            return

        def _remove() -> None:
            if toast in self._toasts:
                self._toasts.remove(toast)
            toast.hide()
            toast.deleteLater()
            self._restack()

        toast.fade_out(_remove)

    def _restack(self) -> None:
        for t in self._toasts:
            self._position(t)
