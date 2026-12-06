from __future__ import annotations

from enum import StrEnum


class CallerBehaviour(StrEnum):
    """Tags that influence call dialogue dynamics (roadmap §6.3).

    The simulation uses these to scale answer delay and to randomise
    information accuracy. They're author-chosen in the call YAML; the UI
    surfaces them as a plain-English label so the player sees "panicked"
    rather than a hidden parameter.
    """

    CALM = "calm"
    PANICKED = "panicked"
    CONFUSED = "confused"
    INTOXICATED = "intoxicated"
    AGGRESSIVE = "aggressive"
    NON_NATIVE_SPEAKER = "non_native_speaker"
