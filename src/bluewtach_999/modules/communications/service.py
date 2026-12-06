"""CommunicationsService — radio feed (roadmap §11, Phase 8).

Subscribes to ``TOPIC_UNIT_STATUS_CHANGED`` and generates a
status-transition radio line in the unit's voice. Also exposes
``send`` / ``log`` for manual composition from the UI, and
``messages_for_unit`` / ``messages_on_channel`` for filtered views.

Emergency messages publish on ``radio.emergency`` so the UI can
surface a modal alert.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from ...app.event_bus import EventBus
from ...app.logging_manager import get_logger
from ...core.enums import MessageType, RadioChannel, Service, UnitStatus
from ...core.events import (
    TOPIC_RADIO_EMERGENCY,
    TOPIC_RADIO_MESSAGE,
    TOPIC_UNIT_STATUS_CHANGED,
    UnitStatusChanged,
)
from ...core.models import RadioMessage, StatusChangePayload
from ..vehicles.units import UnitError, UnitService

_log = get_logger(__name__)

_PRIMARY_CHANNEL: dict[Service, RadioChannel] = {
    Service.POLICE: RadioChannel.POLICE_PRIMARY,
    Service.FIRE_RESCUE: RadioChannel.FIRE_PRIMARY,
    Service.AMBULANCE: RadioChannel.AMBULANCE_PRIMARY,
}

_STATUS_TEMPLATE: dict[UnitStatus, str] = {
    UnitStatus.ASSIGNED: "{unit} assigned to {incident}.",
    UnitStatus.MOBILISING: "{unit} mobilising to {incident}.",
    UnitStatus.EN_ROUTE: "{unit} en route to {incident}.",
    UnitStatus.ON_SCENE: "{unit} on scene at {incident}.",
    UnitStatus.AT_HOSPITAL: "{unit} at hospital, patient handover.",
    UnitStatus.RETURNING: "{unit} returning to station.",
    UnitStatus.REFUELLING: "{unit} off the run, refuelling.",
    UnitStatus.AVAILABLE: "{unit} showing available.",
    UnitStatus.OUT_OF_SERVICE: "{unit} out of service.",
    UnitStatus.UNAVAILABLE: "{unit} unavailable.",
}


class CommunicationsError(Exception):
    pass


@dataclass
class CommunicationsService:
    event_bus: EventBus
    units: UnitService
    _messages: list[RadioMessage] = field(default_factory=list)
    _counter: itertools.count[int] = field(
        default_factory=lambda: itertools.count(1), init=False
    )

    def __post_init__(self) -> None:
        self.event_bus.subscribe(TOPIC_UNIT_STATUS_CHANGED, self._on_status)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def send(self, message: RadioMessage) -> RadioMessage:
        self._messages.append(message)
        self.event_bus.publish(TOPIC_RADIO_MESSAGE, message)
        if message.is_emergency:
            self.event_bus.publish(TOPIC_RADIO_EMERGENCY, message)
        _log.info(
            "radio_message",
            message_id=message.message_id,
            channel=message.channel.value,
            from_unit=message.from_unit,
            to=message.to,
            type=message.message_type.value,
        )
        return message

    def log(
        self,
        channel: RadioChannel,
        from_unit: str,
        text: str,
        *,
        to: str = "ALL",
        message_type: MessageType = MessageType.INFORMATION,
        incident_id: str | None = None,
    ) -> RadioMessage:
        return self.send(
            RadioMessage(
                message_id=self._next_id(),
                channel=channel,
                from_unit=from_unit,
                to=to,
                message_type=message_type,
                text=text,
                incident_id=incident_id,
            )
        )

    def all(self) -> list[RadioMessage]:
        return list(self._messages)

    def messages_for_unit(self, unit_id: str) -> list[RadioMessage]:
        return [
            m for m in self._messages if m.from_unit == unit_id or m.to == unit_id
        ]

    def messages_on_channel(self, channel: RadioChannel) -> list[RadioMessage]:
        return [m for m in self._messages if m.channel == channel]

    def messages_for_incident(self, incident_id: str) -> list[RadioMessage]:
        return [m for m in self._messages if m.incident_id == incident_id]

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _next_id(self) -> str:
        return f"RAD-{next(self._counter):05d}"

    def _channel_for_unit(self, unit_id: str) -> RadioChannel:
        try:
            unit = self.units.get(unit_id)
        except UnitError:
            return RadioChannel.ALL_UNITS
        return _PRIMARY_CHANNEL.get(unit.service, RadioChannel.ALL_UNITS)

    def _on_status(self, payload: object) -> None:
        if not isinstance(payload, UnitStatusChanged):
            return
        template = _STATUS_TEMPLATE.get(payload.current)
        if template is None:
            return
        try:
            unit = self.units.get(payload.unit_id)
        except UnitError:
            return
        incident = unit.current_incident or "—"
        text = template.format(unit=payload.unit_id, incident=incident)
        channel = self._channel_for_unit(payload.unit_id)
        self.send(
            RadioMessage(
                message_id=self._next_id(),
                channel=channel,
                from_unit=payload.unit_id,
                to="CONTROL",
                message_type=MessageType.STATUS,
                text=text,
                status_change=StatusChangePayload(
                    previous=payload.previous, current=payload.current
                ),
                incident_id=unit.current_incident,
            )
        )
