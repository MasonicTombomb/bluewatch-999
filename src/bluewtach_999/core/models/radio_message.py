"""Radio-message schema (roadmap §11, Phase 8).

One line of recorded radio traffic. Captures sender, intended
recipient (which may be the whole channel), channel, message type and
the free-text payload. Status transitions attach the incoming /
outgoing statuses so the UI can render them inline.

Call signs are rendered through :func:`callsign_for` so upstream can
switch between the real unit id and a friendly callsign later; for
now the identity function suffices.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field

from ..enums import MessageType, RadioChannel, UnitStatus


class StatusChangePayload(BaseModel):
    """Optional status-transition rider on a STATUS message."""

    previous: UnitStatus
    current: UnitStatus


class RadioMessage(BaseModel):
    """One timestamped line of radio traffic.

    ``from_unit`` is a unit id or a dispatcher identifier
    (``"CONTROL"``). ``to`` is a unit id, dispatcher id, or the
    sentinel ``"ALL"`` for a channel-wide broadcast.
    """

    message_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    channel: RadioChannel
    from_unit: str
    to: str = "ALL"
    message_type: MessageType = MessageType.INFORMATION
    text: str
    status_change: StatusChangePayload | None = None
    incident_id: str | None = None

    @property
    def is_emergency(self) -> bool:
        return self.message_type == MessageType.EMERGENCY

    def display(self) -> str:
        """Short one-line rendering for the radio log."""
        to = f" → {self.to}" if self.to not in ("ALL", "") else ""
        return (
            f"[{self.timestamp:%H:%M:%S}] {self.channel.value} · "
            f"{self.from_unit}{to}: {self.text}"
        )
