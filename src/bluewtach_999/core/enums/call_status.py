from __future__ import annotations

from enum import StrEnum


class CallStatus(StrEnum):
    """Lifecycle of a call-taker's interaction with a caller."""

    ACTIVE = "active"
    COMPLETED = "completed"
    ABANDONED = "abandoned"
