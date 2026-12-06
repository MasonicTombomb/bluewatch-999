"""Operational log — a tail of recent simulation events.

Subscribes to the key event-bus topics and renders them as timestamped
lines in a read-only text widget. Thread-safe: events published from the
simulation worker thread are delivered on the Qt main thread via a
`QTimer.singleShot(0, ...)` thunk.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from PyQt6.QtWidgets import QPlainTextEdit

from ..app.application import Application
from ..core.events import (
    TOPIC_CALL_COMPLETED,
    TOPIC_CALL_STARTED,
    TOPIC_DISPATCH_ADDITIONAL_REQUESTED,
    TOPIC_DISPATCH_ASSIGNED,
    TOPIC_INCIDENT_COMMAND_DECLARED,
    TOPIC_INCIDENT_COMMANDER_ASSIGNED,
    TOPIC_INCIDENT_CREATED,
    TOPIC_INCIDENT_ESCALATED,
    TOPIC_INCIDENT_READY_FOR_TRANSPORT,
    TOPIC_INCIDENT_UPDATED,
    TOPIC_PRE_ALERT_DRAFT,
    TOPIC_PRE_ALERT_SENT,
    TOPIC_STATION_REGISTERED,
    TOPIC_UNIT_STATUS_CHANGED,
    CallCompleted,
    CallStarted,
    DispatchAdditionalRequested,
    DispatchAssigned,
    IncidentCommandDeclared,
    IncidentCommanderAssigned,
    IncidentCreated,
    IncidentEscalated,
    IncidentUpdated,
    StationRegistered,
    UnitStatusChanged,
)
from ..core.models import PreAlert

MAX_LINES = 500


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


class OperationalLog(QPlainTextEdit):
    def __init__(self, app: Application) -> None:
        super().__init__()
        self.setReadOnly(True)
        self.setMaximumBlockCount(MAX_LINES)
        self.setPlaceholderText("Operational log — no events yet.")
        self.setStyleSheet(
            "QPlainTextEdit {"
            "  background: #0e1116; color: #d6e0ea;"
            "  font-family: 'SF Mono', 'Menlo', monospace; font-size: 11px;"
            "}"
        )

        bus = app.event_bus
        bus.subscribe(TOPIC_STATION_REGISTERED, self._on_station, deliver=_qt_deliver)
        bus.subscribe(TOPIC_INCIDENT_CREATED, self._on_incident_created, deliver=_qt_deliver)
        bus.subscribe(TOPIC_INCIDENT_UPDATED, self._on_incident_updated, deliver=_qt_deliver)
        bus.subscribe(TOPIC_INCIDENT_ESCALATED, self._on_escalated, deliver=_qt_deliver)
        bus.subscribe(TOPIC_DISPATCH_ASSIGNED, self._on_dispatch, deliver=_qt_deliver)
        bus.subscribe(TOPIC_UNIT_STATUS_CHANGED, self._on_status, deliver=_qt_deliver)
        bus.subscribe(TOPIC_CALL_STARTED, self._on_call_started, deliver=_qt_deliver)
        bus.subscribe(TOPIC_CALL_COMPLETED, self._on_call_completed, deliver=_qt_deliver)
        bus.subscribe(
            TOPIC_INCIDENT_COMMAND_DECLARED, self._on_command_declared, deliver=_qt_deliver
        )
        bus.subscribe(
            TOPIC_INCIDENT_COMMANDER_ASSIGNED, self._on_commander, deliver=_qt_deliver
        )
        bus.subscribe(
            TOPIC_DISPATCH_ADDITIONAL_REQUESTED, self._on_additional, deliver=_qt_deliver
        )
        bus.subscribe(
            TOPIC_INCIDENT_READY_FOR_TRANSPORT, self._on_ready_for_transport, deliver=_qt_deliver
        )
        bus.subscribe(TOPIC_PRE_ALERT_DRAFT, self._on_pre_alert_draft, deliver=_qt_deliver)
        bus.subscribe(TOPIC_PRE_ALERT_SENT, self._on_pre_alert_sent, deliver=_qt_deliver)

    def _append(self, kind: str, body: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.appendPlainText(f"[{ts}] {kind:8s} {body}")

    def _on_station(self, payload: Any) -> None:
        if isinstance(payload, StationRegistered):
            self._append("STATION", f"{payload.station_id} ({payload.service.value}) — {payload.name}")

    def _on_incident_created(self, payload: Any) -> None:
        if isinstance(payload, IncidentCreated):
            self._append(
                "INCIDENT",
                f"{payload.incident_id} created — {payload.service.value} "
                f"[{payload.priority}] {payload.title}",
            )

    def _on_incident_updated(self, payload: Any) -> None:
        if isinstance(payload, IncidentUpdated):
            self._append("INCIDENT", f"{payload.incident_id} → {payload.status.value}")

    def _on_dispatch(self, payload: Any) -> None:
        if isinstance(payload, DispatchAssigned):
            self._append("DISPATCH", f"{payload.unit_id} → {payload.incident_id}")

    def _on_status(self, payload: Any) -> None:
        if isinstance(payload, UnitStatusChanged):
            self._append(
                "UNIT",
                f"{payload.unit_id}: {payload.previous.value} → {payload.current.value}",
            )

    def _on_call_started(self, payload: Any) -> None:
        if isinstance(payload, CallStarted):
            self._append(
                "CALL",
                f"{payload.incident_id} — {payload.call_id} ({payload.service.value})",
            )

    def _on_call_completed(self, payload: Any) -> None:
        if isinstance(payload, CallCompleted):
            self._append(
                "CALL",
                f"{payload.incident_id} classified → {payload.classified_priority}, released to dispatch",
            )

    def _on_escalated(self, payload: Any) -> None:
        if isinstance(payload, IncidentEscalated):
            extra = f" ({payload.note})" if payload.note else ""
            self._append(
                "ESCALATE",
                f"{payload.incident_id} → {payload.stage_id}, priority {payload.new_priority}{extra}",
            )

    # ------------------------------------------------------------------
    # Phase 6: incident command. COMMAND lines are boxed so they stand
    # out in the operational tail.
    # ------------------------------------------------------------------

    def _append_boxed(self, kind: str, body: str) -> None:
        line = f"{kind:8s} {body}"
        edge = "┄" * max(8, len(line))
        ts = datetime.now().strftime("%H:%M:%S")
        self.appendPlainText(f"[{ts}] {edge}")
        self.appendPlainText(f"[{ts}] {line}")
        self.appendPlainText(f"[{ts}] {edge}")

    def _on_command_declared(self, payload: Any) -> None:
        if isinstance(payload, IncidentCommandDeclared):
            grade = f" [{payload.grade_id}]" if payload.grade_id else ""
            self._append_boxed(
                "COMMAND",
                f"{payload.incident_id} ICS declared{grade} — {payload.command_id}"
                f" ({payload.service.value}, reason: {payload.reason})",
            )

    def _on_commander(self, payload: Any) -> None:
        if isinstance(payload, IncidentCommanderAssigned):
            self._append(
                "COMMAND",
                f"{payload.incident_id} commander → {payload.commander_unit_id}"
                f" ({payload.command_id})",
            )

    def _on_additional(self, payload: Any) -> None:
        if isinstance(payload, DispatchAdditionalRequested):
            by = f" by {payload.requested_by_unit_id}" if payload.requested_by_unit_id else ""
            note = f" — {payload.note}" if payload.note else ""
            self._append(
                "COMMAND",
                f"{payload.incident_id} +{payload.quantity}× {payload.resource_type}{by}{note}",
            )

    def _on_ready_for_transport(self, payload: Any) -> None:
        if isinstance(payload, dict):
            self._append(
                "DWELL",
                f"{payload.get('incident_id', '?')} packaging complete — "
                f"{payload.get('unit_id', '?')} ready for transport.",
            )

    def _on_pre_alert_draft(self, payload: Any) -> None:
        if isinstance(payload, PreAlert):
            self._append(
                "PRE-ALERT",
                f"{payload.incident_id} draft → {payload.hospital_id or '(none)'}"
                f" ({payload.pathway_flag.value}).",
            )

    def _on_pre_alert_sent(self, payload: Any) -> None:
        if isinstance(payload, PreAlert):
            self._append_boxed(
                "PRE-ALERT",
                f"{payload.incident_id} SENT → {payload.hospital_id or '(none)'}"
                f" ({payload.pathway_flag.value}): {payload.injuries_or_condition}",
            )
