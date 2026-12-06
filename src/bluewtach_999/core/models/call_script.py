"""Call-taker script schema (Phase 17 polish).

A :class:`CallScript` is a sequence of **steps** the call-taker reads
in order — the real-world dialog ("control, what's the address?",
"is the patient breathing?", …). The operator presses a single
"Ask" button per step; the script runner picks the caller's reply
from the call's :class:`CallScenario` block (or a canned default
when the YAML is silent), applies the caller's behaviour-driven
delay and distortion, and writes the resolved value into the
incident's ``gathered_info`` under ``info_key``.

Scripts are loaded from ``data/call_scripts/{service}.yaml``.

The old :class:`CallQuestion` branch tree stays in the Call schema
for authored custom scenarios, and plays in parallel with the
script — the window exposes any still-pending authored questions
underneath the scripted dialog.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..enums import Service


class CallScriptStep(BaseModel):
    """One scripted question.

    ``resolver`` picks which part of the Call's scenario block the
    answer is pulled from. Known values:

    - ``address``
    - ``patient.name``, ``patient.age``, ``patient.sex``,
      ``patient.chief_complaint``, ``patient.conscious``,
      ``patient.breathing``
    - ``suspect.description``, ``suspect.weapons``,
      ``suspect.direction_of_travel``, ``suspect.number``
    - ``fire.structure_type``, ``fire.persons_reporting``,
      ``fire.fire_visible``, ``fire.size``
    - ``caller_safe`` — a derived safety flag read from the Call's
      tags / behaviour.
    - ``nature`` — pulled from the Call's title.

    Anything the runner does not recognise falls back to the ``info_key``
    being set to the literal string ``"unknown"``.
    """

    step_id: str
    prompt: str
    info_key: str
    resolver: str
    # Optional caller-side rephrasing template (``{value}`` replaced by
    # the resolved value). Example: "She's {value} years old".
    reply_template: str | None = None
    required: bool = True


class CallScript(BaseModel):
    """Service-specific call-taker script."""

    script_id: str
    service: Service
    steps: list[CallScriptStep] = Field(min_length=1)
