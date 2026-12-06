"""Radio window (Phase 8).

Channel-filterable radio log, canned-phrase buttons and a target-unit
selector. Styled like a modern TETRA terminal: narrow, monospaced,
high contrast. Emergency messages pop a modal alert.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application
from ..core.enums import MessageType, RadioChannel
from ..core.events import TOPIC_RADIO_EMERGENCY, TOPIC_RADIO_MESSAGE
from . import theme

_CANNED = [
    ("Show me assigned", MessageType.STATUS),
    ("Re-attend", MessageType.REQUEST),
    ("Scene update", MessageType.INFORMATION),
    ("Acknowledged", MessageType.ACKNOWLEDGEMENT),
    ("URGENT ASSISTANCE", MessageType.EMERGENCY),
]


def _qt_deliver(fn: Callable[[], None]) -> None:
    from .qt_bus import qt_deliver as _dispatch

    _dispatch(fn)


class RadioWindow(QMainWindow):
    def __init__(self, app: Application, incident_id: str | None = None) -> None:
        super().__init__()
        self.app = app
        self.incident_id = incident_id
        self.setWindowTitle("Radio")
        self.resize(560, 620)

        root = QWidget(self)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(8)

        filt_row = QHBoxLayout()
        filt_row.addWidget(QLabel("Channel"))
        self._channel_filter = QComboBox()
        self._channel_filter.addItem("(all)")
        for ch in RadioChannel:
            self._channel_filter.addItem(ch.value)
        self._channel_filter.currentIndexChanged.connect(self._refresh)
        filt_row.addWidget(self._channel_filter, 1)
        lay.addLayout(filt_row)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setFont(_mono())
        self._log.setStyleSheet(
            "QPlainTextEdit {"
            f"  background: {theme.BG_PANEL}; color: {theme.TEXT_PRIMARY};"
            "  font-size: 11px; padding: 6px;"
            "}"
        )
        self._log.setMaximumBlockCount(1000)
        lay.addWidget(self._log, 1)

        compose_hdr = QLabel("COMPOSE")
        compose_hdr.setProperty("role", "section-header")
        lay.addWidget(compose_hdr)

        row = QHBoxLayout()
        row.setSpacing(6)
        self._target_input = QLineEdit()
        self._target_input.setPlaceholderText("Target unit id (or ALL)")
        self._type_combo = QComboBox()
        for mt in MessageType:
            self._type_combo.addItem(mt.value)
        self._text_input = QLineEdit()
        self._text_input.setPlaceholderText("Message text")
        self._send_btn = QPushButton("Send")
        self._send_btn.clicked.connect(self._on_send)
        row.addWidget(self._target_input, 1)
        row.addWidget(self._type_combo)
        row.addWidget(self._text_input, 2)
        row.addWidget(self._send_btn)
        lay.addLayout(row)

        canned_row = QHBoxLayout()
        canned_row.setSpacing(4)
        for label, mt in _CANNED:
            b = QPushButton(label)
            if mt == MessageType.EMERGENCY:
                b.setStyleSheet(
                    f"background-color: {theme.PRIORITY_P1}; color: #ffffff;"
                    " font-weight: 700;"
                )
            b.clicked.connect(
                lambda _c, text=label, msg_type=mt: self._send_canned(text, msg_type)
            )
            canned_row.addWidget(b)
        lay.addLayout(canned_row)

        self.setCentralWidget(root)

        app.event_bus.subscribe(
            TOPIC_RADIO_MESSAGE, self._on_message, deliver=_qt_deliver
        )
        app.event_bus.subscribe(
            TOPIC_RADIO_EMERGENCY, self._on_emergency, deliver=_qt_deliver
        )
        self._refresh()

    # ------------------------------------------------------------------

    def _refresh(self) -> None:
        if self.app.communications is None:
            return
        self._log.clear()
        selected = self._channel_filter.currentText()
        messages = self.app.communications.all()
        if self.incident_id is not None:
            messages = [m for m in messages if m.incident_id == self.incident_id]
        for m in messages:
            if selected != "(all)" and m.channel.value != selected:
                continue
            self._append(m)

    def _append(self, m: Any) -> None:
        line = m.display()
        if m.is_emergency:
            self._log.appendPlainText(f">>> {line}")
        else:
            self._log.appendPlainText(line)

    def _on_message(self, payload: Any) -> None:
        selected = self._channel_filter.currentText()
        if selected != "(all)" and payload.channel.value != selected:
            return
        if self.incident_id is not None and payload.incident_id != self.incident_id:
            return
        self._append(payload)

    def _on_emergency(self, payload: Any) -> None:
        QMessageBox.critical(
            self,
            "EMERGENCY",
            f"{payload.from_unit}: {payload.text}",
        )

    def _on_send(self) -> None:
        if self.app.communications is None:
            return
        target = self._target_input.text().strip() or "ALL"
        text = self._text_input.text().strip()
        if not text:
            return
        try:
            mt = MessageType(self._type_combo.currentText())
        except ValueError:
            mt = MessageType.INFORMATION
        selected = self._channel_filter.currentText()
        channel = RadioChannel(selected) if selected != "(all)" else RadioChannel.MULTI_AGENCY
        self.app.communications.log(
            channel=channel,
            from_unit="CONTROL",
            text=text,
            to=target,
            message_type=mt,
            incident_id=self.incident_id,
        )
        self._text_input.clear()

    def _send_canned(self, text: str, mt: MessageType) -> None:
        if self.app.communications is None:
            return
        selected = self._channel_filter.currentText()
        channel = RadioChannel(selected) if selected != "(all)" else RadioChannel.MULTI_AGENCY
        self.app.communications.log(
            channel=channel,
            from_unit="CONTROL",
            text=text,
            to=self._target_input.text().strip() or "ALL",
            message_type=mt,
            incident_id=self.incident_id,
        )


def _mono() -> QFont:
    f = QFont("SF Mono")
    f.setStyleHint(QFont.StyleHint.Monospace)
    return f


# Silence lint for unused Qt import.
_ = Qt
