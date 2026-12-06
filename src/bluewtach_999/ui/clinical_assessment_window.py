"""Clinical assessment window (Phase 12 UI deferral).

Opens from the Incident Detail window. Lets the crew record one ABCDE
+ observations assessment per visit; recording a new assessment fires
``clinical.assessment_recorded`` and updates the patient's pathway
flag, which is what the destination picker (and pre-alert draft) key
off.
"""

from __future__ import annotations

from datetime import UTC, datetime

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..app.application import Application
from ..app.logging_manager import get_logger
from ..core.enums import PathwayFlag
from ..core.models import ClinicalAssessment, Observations
from . import theme

_log = get_logger(__name__)


class ClinicalAssessmentWindow(QMainWindow):
    def __init__(self, app: Application, incident_id: str) -> None:
        super().__init__()
        self.app = app
        self.incident_id = incident_id
        self.setWindowTitle(f"Clinical assessment — {incident_id}")
        self.resize(520, 640)

        root = QWidget(self)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(10)

        title = QLabel(f"Assessment on incident {incident_id}")
        f = QFont()
        f.setPointSize(14)
        f.setWeight(QFont.Weight.Bold)
        title.setFont(f)
        lay.addWidget(title)

        unit_row = QHBoxLayout()
        unit_row.addWidget(QLabel("Assessing unit"))
        self._unit_combo = QComboBox()
        self._populate_units()
        unit_row.addWidget(self._unit_combo, 1)
        lay.addLayout(unit_row)

        abcde_hdr = QLabel("PRIMARY SURVEY (ABCDE)")
        abcde_hdr.setProperty("role", "section-header")
        lay.addWidget(abcde_hdr)
        self._airway = QCheckBox("Airway patent")
        self._breathing = QCheckBox("Breathing adequate")
        self._circulation = QCheckBox("Circulation intact")
        self._disability = QCheckBox("Disability (D) WNL")
        self._exposure = QCheckBox("Exposure complete")
        for cb in (
            self._airway,
            self._breathing,
            self._circulation,
            self._disability,
            self._exposure,
        ):
            cb.setChecked(True)
            lay.addWidget(cb)

        obs_hdr = QLabel("OBSERVATIONS")
        obs_hdr.setProperty("role", "section-header")
        lay.addWidget(obs_hdr)
        obs_form = QFormLayout()
        obs_form.setHorizontalSpacing(16)
        self._rr = self._spin(0, 80, default=16)
        self._spo2 = self._spin(0, 100, default=98)
        self._hr = self._spin(0, 250, default=80)
        self._sbp = self._spin(0, 300, default=120)
        self._gcs = self._spin(3, 15, default=15)
        self._pain = self._spin(0, 10, default=0)
        obs_form.addRow("RR (bpm)", self._rr)
        obs_form.addRow("SpO₂ (%)", self._spo2)
        obs_form.addRow("HR (bpm)", self._hr)
        obs_form.addRow("Systolic BP (mmHg)", self._sbp)
        obs_form.addRow("GCS (3–15)", self._gcs)
        obs_form.addRow("Pain (0–10)", self._pain)
        lay.addLayout(obs_form)

        findings_hdr = QLabel("FINDINGS")
        findings_hdr.setProperty("role", "section-header")
        lay.addWidget(findings_hdr)
        self._presumptive = QLineEdit()
        self._presumptive.setPlaceholderText("Presumptive diagnosis")
        lay.addWidget(self._presumptive)
        self._st_elev = QCheckBox("ST-elevation on 12-lead")
        self._fast_pos = QCheckBox("FAST-positive (stroke)")
        lay.addWidget(self._st_elev)
        lay.addWidget(self._fast_pos)
        self._mechanism = QLineEdit()
        self._mechanism.setPlaceholderText("Mechanism of injury (if any)")
        lay.addWidget(self._mechanism)

        hdr = QLabel("LATEST")
        hdr.setProperty("role", "section-header")
        lay.addWidget(hdr)
        self._latest = QPlainTextEdit()
        self._latest.setReadOnly(True)
        self._latest.setMaximumHeight(100)
        lay.addWidget(self._latest)

        btn_row = QHBoxLayout()
        self._record_btn = QPushButton("Record assessment")
        self._record_btn.clicked.connect(self._record)
        btn_row.addStretch(1)
        btn_row.addWidget(self._record_btn)
        lay.addLayout(btn_row)

        self.setCentralWidget(root)
        self._refresh_latest()

    # ------------------------------------------------------------------

    def _spin(self, lo: int, hi: int, *, default: int) -> QSpinBox:
        s = QSpinBox()
        s.setMinimum(lo)
        s.setMaximum(hi)
        s.setValue(default)
        return s

    def _populate_units(self) -> None:
        self._unit_combo.clear()
        if self.app.incidents is None:
            return
        try:
            incident = self.app.incidents.get(self.incident_id)
        except Exception:
            return
        for uid in incident.assigned_units:
            self._unit_combo.addItem(uid)
        if self._unit_combo.count() == 0:
            self._unit_combo.addItem("—")
            self._unit_combo.setEnabled(False)

    def _record(self) -> None:
        if self.app.clinical is None:
            QMessageBox.warning(self, "Not wired", "ClinicalAssessmentService unavailable.")
            return
        unit_id = self._unit_combo.currentText()
        if not unit_id or unit_id == "—":
            QMessageBox.warning(self, "No unit", "No crew assigned yet.")
            return
        assessment = ClinicalAssessment(
            revision=0,
            recorded_at=datetime.now(UTC),
            by_unit_id=unit_id,
            airway_ok=self._airway.isChecked(),
            breathing_ok=self._breathing.isChecked(),
            circulation_ok=self._circulation.isChecked(),
            disability_ok=self._disability.isChecked(),
            exposure_ok=self._exposure.isChecked(),
            observations=Observations(
                rr=self._rr.value(),
                spo2=self._spo2.value(),
                hr=self._hr.value(),
                sbp=self._sbp.value(),
                gcs=self._gcs.value(),
                pain=self._pain.value(),
            ),
            presumptive=self._presumptive.text().strip(),
            st_elevation=self._st_elev.isChecked(),
            fast_positive=self._fast_pos.isChecked(),
            mechanism_of_injury=self._mechanism.text().strip(),
        )
        try:
            self.app.clinical.record(self.incident_id, assessment)
        except Exception as err:
            _log.warning(
                "assessment_record_failed",
                incident_id=self.incident_id,
                error=str(err),
            )
            QMessageBox.warning(self, "Record failed", str(err))
            return
        self._refresh_latest()

    def _refresh_latest(self) -> None:
        self._latest.clear()
        if self.app.clinical is None:
            return
        latest = self.app.clinical.latest(self.incident_id)
        if latest is None:
            self._latest.setPlaceholderText("No assessments recorded yet.")
            return
        pathway = latest.pathway_flag.value
        colour = (
            theme.STATUS_WARN
            if latest.pathway_flag != PathwayFlag.NONE
            else theme.TEXT_PRIMARY
        )
        self._latest.appendPlainText(
            f"rev {latest.revision} @ {latest.recorded_at:%H:%M:%S} by {latest.by_unit_id}"
        )
        self._latest.appendPlainText(f"pathway: {pathway}")
        obs = latest.observations
        self._latest.appendPlainText(
            f"HR {obs.hr}  RR {obs.rr}  SpO2 {obs.spo2}  SBP {obs.sbp}  GCS {obs.gcs}"
        )
        self._latest.appendPlainText(
            f"presumptive: {latest.presumptive or '—'}"
        )
        self._latest.setStyleSheet(f"color: {colour};")
