"""Sim-dispatcher-style PDA review dialog (Phase 17 polish).

The one-click "Apply PDA" button on the Dispatch Console just fills
every slot with the nearest matching unit. The dispatcher doesn't get
to see which units are about to roll before they commit. This dialog
mimics the sim-dispatch ("Rettungsleitstelle 112") vehicle picker:

- One row per card slot (category + required count + mandatory flag).
- Per slot, a combo box per required seat pre-populated with the
  nearest matching available unit, but with every other eligible
  unit ranked below so the operator can swap it for any of them.
- A "clear" button per row for slots the operator doesn't want to
  send after all (useful on optional / non-mandatory slots).
- An "extras" strip at the bottom to add any available service unit
  the operator wants on top of the PDA (e.g. an officer car on a
  developed fire).
- Dispatch button commits every pick in one batch via
  :meth:`DispatchService.assign_units`; Cancel sends nothing.
"""

from __future__ import annotations

import math
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application
from ..app.logging_manager import get_logger
from ..core.models import LatLon, Unit
from ..core.models.attendance_card import AttendanceCard
from . import theme

_log = get_logger(__name__)
_EARTH_RADIUS_M = 6_371_000.0


def _great_circle_m(a: LatLon, b: LatLon) -> float:
    phi1 = math.radians(a.lat)
    phi2 = math.radians(b.lat)
    dphi = math.radians(b.lat - a.lat)
    dlam = math.radians(b.lon - a.lon)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * _EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def _fmt_eta(dist_m: float, speed_mps: float = 13.0) -> str:
    seconds = int(dist_m / max(speed_mps, 1.0))
    m, s = divmod(seconds, 60)
    return f"{m}:{s:02d}"


class _SlotRow(QWidget):
    """One editable row for a card slot (category × count)."""

    def __init__(
        self,
        *,
        category: str,
        count: int,
        mandatory: bool,
        candidates: list[Unit],
        incident_location: LatLon,
    ) -> None:
        super().__init__()
        self._category = category
        self._mandatory = mandatory
        self._candidates = candidates
        self._incident_location = incident_location

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)

        hdr = QLabel(
            f"{category.replace('_', ' ')} × {count}"
            + ("" if mandatory else "  (optional)")
        )
        hf = QFont()
        hf.setWeight(QFont.Weight.Bold)
        hdr.setFont(hf)
        lay.addWidget(hdr)

        self._combos: list[QComboBox] = []
        for seat in range(count):
            row = QHBoxLayout()
            row.addWidget(QLabel(f"#{seat + 1}"))
            combo = QComboBox()
            combo.addItem("— no unit —", userData=None)
            for unit in candidates:
                dist = _great_circle_m(unit.location, incident_location)
                combo.addItem(
                    f"{unit.unit_id}  ·  "
                    f"{unit.vehicle_profile.category.replace('_', ' ')}  ·  "
                    f"ETA ~{_fmt_eta(dist)}",
                    userData=unit.unit_id,
                )
            # Pre-pick a distinct candidate per seat (closest first).
            if seat < len(candidates):
                combo.setCurrentIndex(seat + 1)
            self._combos.append(combo)
            row.addWidget(combo, 1)
            lay.addLayout(row)

        clear_btn = QPushButton("Clear this slot")
        clear_btn.setToolTip("Dispatch nothing for this slot.")
        clear_btn.clicked.connect(self._clear)
        lay.addWidget(clear_btn, alignment=Qt.AlignmentFlag.AlignLeft)

    def _clear(self) -> None:
        for combo in self._combos:
            combo.setCurrentIndex(0)

    def selected_unit_ids(self) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for combo in self._combos:
            uid = combo.currentData()
            if uid and uid not in seen:
                out.append(uid)
                seen.add(uid)
        return out


class AttendanceDispatchDialog(QDialog):
    """Review and commit a predetermined attendance plan."""

    def __init__(
        self,
        app: Application,
        *,
        incident_id: str,
        card: AttendanceCard,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self.app = app
        self.incident_id = incident_id
        self.card = card
        self.setWindowTitle(f"Dispatch review — {card.display_name or card.card_id}")
        self.resize(560, 640)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        title = QLabel(f"{card.display_name or card.card_id}")
        tf = QFont()
        tf.setPointSize(13)
        tf.setWeight(QFont.Weight.Bold)
        title.setFont(tf)
        root.addWidget(title)

        subtitle = QLabel(
            f"Incident {incident_id} · {card.service.value.upper()} · "
            f"{card.priority}"
        )
        subtitle.setStyleSheet(f"color: {theme.TEXT_SUBTLE};")
        root.addWidget(subtitle)

        hint = QLabel(
            "Review each slot — swap or clear units as needed. Mandatory "
            "slots are shown in bold. The Extras section lets you add any "
            "available unit on top of the plan before dispatching."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {theme.TEXT_MUTED};")
        root.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        host = QWidget()
        host_lay = QVBoxLayout(host)
        host_lay.setContentsMargins(0, 0, 0, 0)
        host_lay.setSpacing(6)

        self._rows: list[_SlotRow] = []
        incident = app.incidents.get(incident_id)
        used: set[str] = set()
        for slot in card.slots:
            accepted = [slot.category, *slot.substitutions]
            # Exclude units already selected into previous slots so the
            # dialog's default picks don't collide.
            candidates = (
                app.dispatch.candidates_for_slot(
                    incident_id, accepted, excluded=used, limit=12
                )
                if app.dispatch is not None
                else []
            )
            row = _SlotRow(
                category=slot.category,
                count=slot.count,
                mandatory=slot.mandatory,
                candidates=candidates,
                incident_location=incident.location,
            )
            self._rows.append(row)
            host_lay.addWidget(row)
            for uid in row.selected_unit_ids():
                used.add(uid)

        # Extras section — any available service unit.
        extras_hdr = QLabel("EXTRAS")
        extras_hdr.setProperty("role", "section-header")
        host_lay.addWidget(extras_hdr)

        self._extras: list[QComboBox] = []
        extras_candidates = (
            app.dispatch.candidates_for_slot(
                incident_id,
                sorted(
                    {
                        u.vehicle_profile.category
                        for u in app.units.all()
                        if u.service == incident.service
                    }
                ),
                excluded=used,
                limit=20,
            )
            if app.dispatch is not None
            else []
        )
        for _ in range(2):
            combo = QComboBox()
            combo.addItem("— no extra —", userData=None)
            for unit in extras_candidates:
                dist = _great_circle_m(unit.location, incident.location)
                combo.addItem(
                    f"{unit.unit_id}  ·  "
                    f"{unit.vehicle_profile.category.replace('_', ' ')}  ·  "
                    f"ETA ~{_fmt_eta(dist)}",
                    userData=unit.unit_id,
                )
            self._extras.append(combo)
            host_lay.addWidget(combo)

        host_lay.addStretch(1)
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

        self._summary = QLabel("")
        self._summary.setStyleSheet(f"color: {theme.TEXT_SUBTLE};")
        root.addWidget(self._summary)
        self._refresh_summary()
        for row in self._rows:
            for combo in row._combos:
                combo.currentIndexChanged.connect(self._refresh_summary)
        for combo in self._extras:
            combo.currentIndexChanged.connect(self._refresh_summary)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Ok
        )
        ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText("Dispatch")
        buttons.accepted.connect(self._dispatch)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    # ------------------------------------------------------------------

    def selected_unit_ids(self) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for row in self._rows:
            for uid in row.selected_unit_ids():
                if uid not in seen:
                    out.append(uid)
                    seen.add(uid)
        for combo in self._extras:
            uid = combo.currentData()
            if uid and uid not in seen:
                out.append(uid)
                seen.add(uid)
        return out

    def _refresh_summary(self) -> None:
        count = len(self.selected_unit_ids())
        mand = sum(
            1 for r in self._rows if r._mandatory and r.selected_unit_ids()
        )
        total_mand = sum(1 for r in self._rows if r._mandatory)
        self._summary.setText(
            f"{count} unit(s) selected  ·  {mand}/{total_mand} mandatory "
            "slots filled"
        )

    def _dispatch(self) -> None:
        ids = self.selected_unit_ids()
        if not ids:
            self.reject()
            return
        if self.app.dispatch is None:
            self.reject()
            return
        # Mark the card as applied so attendance_progress can score
        # against the chosen slot assignments.
        try:
            self.app.incidents.set_attendance_card(
                self.incident_id, self.card.card_id
            )
            eq = sorted(self.card.equipment_ids())
            if eq:
                self.app.incidents.set_required_equipment(self.incident_id, eq)
            self.app.dispatch.assign_units(self.incident_id, ids)
        except Exception as err:
            _log.warning(
                "attendance_dispatch_failed",
                incident_id=self.incident_id,
                error=str(err),
            )
        self.accept()
