"""Pre-alert dialog — ATMIST form for the dispatcher to review / send.

Opens automatically when ``hospital.pre_alert_draft`` lands on the
bus, or on demand from the Incident Detail window. The dispatcher
can edit every field (eventually the radio terminal will drive
this) and Send fires ``hospital.pre_alert_sent``.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from typing import Any

from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
)

from ..app.application import Application
from ..app.logging_manager import get_logger
from ..core.events import TOPIC_PRE_ALERT_DRAFT
from ..core.models import PreAlert
from . import theme
from .qt_bus import qt_deliver

_log = get_logger(__name__)


def _qt_deliver(fn: Callable[[], None]) -> None:
    qt_deliver(fn)


class PreAlertDialog(QDialog):
    def __init__(
        self,
        app: Application,
        draft: PreAlert,
        *,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self.app = app
        self.draft = draft
        self.setWindowTitle(f"Pre-alert — {draft.incident_id}")
        self.resize(480, 480)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(8)

        banner = QLabel(
            f"Pre-alert to <b>{draft.hospital_id or '(no destination yet)'}</b>"
            f" — pathway <b>{draft.pathway_flag.value}</b>"
        )
        banner.setStyleSheet(f"color: {theme.ACCENT}; font-size: 12pt;")
        lay.addWidget(banner)

        notice = QLabel(
            "ATMIST summary — Bluewatch classification, not a real pre-alert "
            "message. Edit before sending; the radio terminal will drive this "
            "in a future phase."
        )
        notice.setWordWrap(True)
        notice.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-style: italic;")
        lay.addWidget(notice)

        form = QFormLayout()
        form.setHorizontalSpacing(16)
        self._age = QLineEdit(str(draft.age) if draft.age is not None else "")
        self._sex = QLineEdit(draft.sex or "")
        self._time_of_onset = QLineEdit(draft.time_of_onset)
        self._mechanism = QLineEdit(draft.mechanism)
        self._injuries = QLineEdit(draft.injuries_or_condition)
        self._signs = QLineEdit(draft.signs_summary)
        self._treatment = QPlainTextEdit(draft.treatment_given)
        self._treatment.setMaximumHeight(90)
        form.addRow("Age", self._age)
        form.addRow("Sex", self._sex)
        form.addRow("Time of onset", self._time_of_onset)
        form.addRow("Mechanism", self._mechanism)
        form.addRow("Injuries / condition", self._injuries)
        form.addRow("Signs (obs summary)", self._signs)
        form.addRow("Treatment given", self._treatment)
        lay.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Send")
        buttons.accepted.connect(self._send)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    # ------------------------------------------------------------------

    def _collect_updates(self) -> dict[str, Any]:
        updates: dict[str, Any] = {}
        age_text = self._age.text().strip()
        if age_text:
            with contextlib.suppress(ValueError):
                updates["age"] = int(age_text)
        else:
            updates["age"] = None
        updates["sex"] = self._sex.text().strip() or None
        updates["time_of_onset"] = self._time_of_onset.text().strip() or "unknown"
        updates["mechanism"] = self._mechanism.text().strip() or "not stated"
        updates["injuries_or_condition"] = self._injuries.text().strip()
        updates["signs_summary"] = self._signs.text().strip()
        updates["treatment_given"] = self._treatment.toPlainText().strip()
        return updates

    def _send(self) -> None:
        if self.app.pre_alert is None:
            self.accept()
            return
        try:
            self.app.pre_alert.send(self.draft.incident_id, self._collect_updates())
        except Exception as err:
            _log.warning(
                "pre_alert_send_failed",
                incident_id=self.draft.incident_id,
                error=str(err),
            )
        self.accept()


# ----------------------------------------------------------------------
# Auto-open hook
# ----------------------------------------------------------------------


class PreAlertAutoOpener:
    """Install once; opens a :class:`PreAlertDialog` on every draft event.

    Kept thin so the Dispatch Console can wire it up without pulling in
    the whole dialog implementation at startup time.
    """

    def __init__(self, app: Application, *, parent: Any = None) -> None:
        self.app = app
        self.parent = parent
        self._dialogs: dict[str, PreAlertDialog] = {}
        app.event_bus.subscribe(
            TOPIC_PRE_ALERT_DRAFT, self._on_draft, deliver=_qt_deliver
        )

    def _on_draft(self, payload: Any) -> None:
        if not isinstance(payload, PreAlert):
            return
        # One dialog per incident. If multiple units become ready to
        # transport and a draft fires for each, we update the open
        # dialog instead of stacking them.
        existing = self._dialogs.get(payload.incident_id)
        if existing is not None:
            try:
                existing.raise_()
                existing.activateWindow()
            except Exception:
                pass
            return
        dialog = PreAlertDialog(self.app, payload, parent=self.parent)
        self._dialogs[payload.incident_id] = dialog
        dialog.finished.connect(
            lambda _result, iid=payload.incident_id: self._dialogs.pop(iid, None)
        )
        dialog.show()
        dialog.raise_()
