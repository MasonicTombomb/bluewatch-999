from __future__ import annotations

from enum import StrEnum


class MessageType(StrEnum):
    """Radio-message categories (roadmap §11.2).

    ``EMERGENCY`` priority covers urgent-assistance, officer-down,
    firefighter-in-distress and MAYDAY style traffic — the UI surfaces
    a modal alert for these.
    """

    STATUS = "status"
    REQUEST = "request"
    INFORMATION = "information"
    ACKNOWLEDGEMENT = "acknowledgement"
    EMERGENCY = "emergency"
