from __future__ import annotations

"""Acquisition conditions panel.

Captures the IEC TS 62446-3 §6.2 acquisition checklist:

* Irradiance readings logged every ~30 minutes during the flight
  window (table on the left, line chart on the right with a dashed
  ``>= 600 W/m^2`` IEC threshold marker).
* Ambient air temperature at takeoff and landing.
* Wind average + gust m/s.
* Reflected apparent temperature (°C) used for radiometric
  calibration.

The chart is a matplotlib figure embedded via FigureCanvasQTAgg.
matplotlib is already pinned in requirements.txt for the report
generator, so no new dependency.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

from datetime import datetime, timedelta, timezone

from terranova_operator.screens.intake_panels._base import (
    IntakePanelBase,
    make_card,
    make_section_header,
)
from terranova_operator.services.intake_draft import (
    DEFAULT_EMISSIVITY_PV_GLASS,
    EMISSIVITY_VALID_MAX,
    EMISSIVITY_VALID_MIN,
    IntakeDraft,
    IrradianceReading,
)
from terranova_operator.theme import BLUE, CARD, CARD_BORDER, NAVY, TEXT, WARNING
from tnv.ground_truth import (
    METHOD_CONTACT,
    METHOD_IR_THERMOMETER,
    METHODS as GROUND_TRUTH_METHODS,
    SURFACES as GROUND_TRUTH_SURFACES,
    SURFACE_BACKSHEET,
    SURFACE_FRONT_GLASS,
)


IEC_IRRADIANCE_THRESHOLD_W_PER_M2 = 600
CALIBRATION_STALE_AFTER_DAYS = 365 * 2

#: Sentinel userData on the "(none)" picker row. Distinct from any
#: real aircraft serial (which can't be blank by load_profiles'
#: contract — profiles missing serial are skipped at load time).
from tnv.rtk_setup import CORRECTION_SOURCES as RTK_CORRECTION_SOURCES

_AIRCRAFT_PICKER_NONE_DATA = ""

#: Row-0 data for the base-station picker. Same sentinel shape as the aircraft
#: picker so an operator with no catalog entries sees a panel that still works.
_BASESTATION_PICKER_NONE_DATA = ""

#: Row-0 data for the correction-source combo. "" means NOT RECORDED, and
#: `tnv.rtk_setup.RtkSetup.is_traceable` treats it as untraceable — the default
#: must fail closed, because most flights will never touch this panel.
_RTK_SOURCE_NONE_DATA = ""

#: Shown under the height field, permanently. Not a validation warning — a
#: standing statement, because the field is a PREFILL whether or not a value is
#: present, and a hint that vanishes once a number is typed disappears exactly
#: when a reader is most likely to mistake it for a measurement.
_RTK_HEIGHT_HINT = (
    "Measured at the tripod for THIS setup. The catalog value is only a "
    "starting point — tick the box to confirm the number as it stands."
)

#: The five [acquisition] fields that PR γ's autofill writes. The
#: other three calibration-card fields (rh_percent, pressure_hpa,
#: reflected_temp_c) are site-meteorological per the G7 scoping
#: memo Q3 resolution and stay hand-edited per-flight.
#: Spin value meaning "sun elevation not captured". Below the physical range so it
#: can never collide with a real reading, and rendered as empty text — 0° is a REAL
#: elevation (horizon), so the 0.0 sentinel the other fields use would be a lie here.
SUN_ELEVATION_UNSET = -1.0

#: Same shape for the reference reading, and for the same reason: 0 °C is a real
#: temperature, so "not taken" needs a value outside the physical range rather
#: than a falsy one. -300 is below absolute zero and cannot be a measurement.
GROUND_TRUTH_TEMP_UNSET = -300.0

_AIRCRAFT_AUTOFILL_FIELDS = (
    "emissivity",
    "sensor_calibration_id",
    "calibration_date_utc",
    "nuc_last_done_utc",
    "distance_to_target_m",
)


class _IrradianceChart(FigureCanvas):
    """Inline line chart of irradiance vs flight time with the IEC
    threshold drawn as a dashed horizontal line."""

    def __init__(self, parent=None) -> None:
        figure = Figure(figsize=(4.5, 2.4), facecolor=CARD)
        super().__init__(figure)
        self.setObjectName("irradianceChart")
        self.setParent(parent)
        self._ax = figure.add_subplot(111)
        self._configure_axes()

    def _configure_axes(self) -> None:
        self._ax.set_facecolor(CARD)
        for spine in self._ax.spines.values():
            spine.set_color(CARD_BORDER)
        self._ax.tick_params(colors=TEXT, labelsize=8)
        self._ax.set_xlabel("Time (UTC)", color=TEXT, fontsize=8)
        self._ax.set_ylabel("Irradiance (W/m²)", color=TEXT, fontsize=8)
        self._ax.grid(True, linestyle=":", linewidth=0.6, color=CARD_BORDER, alpha=0.8)

    def redraw(self, readings: list[IrradianceReading]) -> None:
        self._ax.clear()
        self._configure_axes()

        sorted_readings = sorted(readings, key=lambda r: r.time)
        times = [r.time for r in sorted_readings]
        values = [r.w_per_m2 for r in sorted_readings]

        if values:
            self._ax.plot(times, values, color=BLUE, linewidth=1.8, marker="o", markersize=5)
            self._ax.set_ylim(
                bottom=0, top=max(IEC_IRRADIANCE_THRESHOLD_W_PER_M2, max(values) * 1.15)
            )
        else:
            self._ax.set_ylim(bottom=0, top=IEC_IRRADIANCE_THRESHOLD_W_PER_M2 * 1.5)

        self._ax.axhline(
            IEC_IRRADIANCE_THRESHOLD_W_PER_M2,
            color=WARNING,
            linestyle="--",
            linewidth=1.2,
        )
        self._ax.text(
            0.01,
            IEC_IRRADIANCE_THRESHOLD_W_PER_M2 + 15,
            f"IEC TS 62446-3 ≥ {IEC_IRRADIANCE_THRESHOLD_W_PER_M2} W/m²",
            color=WARNING,
            fontsize=7,
            transform=self._ax.get_yaxis_transform(),
        )

        self.figure.tight_layout()
        self.draw_idle()


class AcquisitionPanel(IntakePanelBase):
    section_title = "Acquisition conditions"

    def __init__(self, parent=None) -> None:
        self._sun_from_frames = False
        super().__init__(parent)
        self._suspend_signals = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(make_section_header(self.section_title, self))

        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]

        # Irradiance section (table + chart side by side)
        irr_header_row = QHBoxLayout()
        irr_label = QLabel("Irradiance readings (logged every ~30 min)", card)
        irr_label.setObjectName("fieldLabel")
        irr_header_row.addWidget(irr_label)
        irr_header_row.addStretch(1)
        self._add_reading_btn = QPushButton("Add reading", card)
        self._add_reading_btn.setObjectName("intakeIrrAddButton")
        self._add_reading_btn.setProperty("secondary", True)
        self._add_reading_btn.clicked.connect(self._add_reading)
        self._remove_reading_btn = QPushButton("Remove selected", card)
        self._remove_reading_btn.setObjectName("intakeIrrRemoveButton")
        self._remove_reading_btn.setProperty("secondary", True)
        self._remove_reading_btn.clicked.connect(self._remove_selected_reading)
        irr_header_row.addWidget(self._add_reading_btn)
        irr_header_row.addWidget(self._remove_reading_btn)
        card_layout.addLayout(irr_header_row)

        table_chart_row = QHBoxLayout()

        self._table = QTableWidget(0, 2, card)
        self._table.setObjectName("intakeIrradianceTable")
        self._table.setHorizontalHeaderLabels(["Time (UTC)", "W/m²"])
        self._table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self._table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self._table.verticalHeader().setVisible(False)
        self._table.itemChanged.connect(self._on_item_changed)
        self._table.setMinimumWidth(260)
        self._table.setMaximumWidth(360)
        table_chart_row.addWidget(self._table)

        self._chart = _IrradianceChart(card)
        self._chart.setMinimumWidth(420)
        self._chart.setMinimumHeight(200)
        table_chart_row.addWidget(self._chart, stretch=1)

        card_layout.addLayout(table_chart_row)

        # Other acquisition fields
        sub_form = QFormLayout()
        sub_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        sub_form.setHorizontalSpacing(12)
        sub_form.setVerticalSpacing(10)

        self._ambient_takeoff = self._make_temp_spin(card, "intakeAmbientTakeoffSpin")
        self._ambient_landing = self._make_temp_spin(card, "intakeAmbientLandingSpin")
        self._wind_avg = self._make_wind_spin(card, "intakeWindAvgSpin")
        self._wind_gust = self._make_wind_spin(card, "intakeWindGustSpin")
        self._reflected_temp = self._make_temp_spin(card, "intakeReflectedSpin", lo=-50.0, hi=80.0)
        # Sun elevation. IEC §6.2 floors it at 30°, and the gate fails CLOSED when it
        # is absent — so a GUI-created site could not clear the gate at all until this
        # field existed (#514 built the derivation; only the CLI wizard used it).
        #
        # ⚠️ The spin must be able to mean "not captured". 0° is a REAL sun elevation
        # (horizon), so the usual 0.0-sentinel would be a false measurement. -1 is below
        # the physical range and renders as an empty box via setSpecialValueText.
        self._sun_elevation = QDoubleSpinBox(card)
        self._sun_elevation.setObjectName("intakeSunElevationSpin")
        self._sun_elevation.setRange(SUN_ELEVATION_UNSET, 90.0)
        self._sun_elevation.setDecimals(1)
        self._sun_elevation.setSuffix(" °")
        self._sun_elevation.setSpecialValueText("not captured")
        # 🔴 A QDoubleSpinBox STARTS AT 0.0, NOT AT ITS MINIMUM. Without this
        # line an untouched form reported sun_elevation_deg = 0.0 rather than
        # None, `setSpecialValueText` never showed (it renders only AT the
        # minimum), and site.toml recorded a horizon sun for every GUI-created
        # flight nobody typed an angle into. The IEC gate floors at 30 deg, so
        # the run failed with "sun elevation 0.0 deg < minimum 30 deg" — a
        # measurement that was never taken, reported as one that was taken and
        # was bad, sending the operator to look at the sky instead of the form.
        # The optional-None design in IntakeDraft was correct; the widget was
        # simply never initialised to the sentinel it depends on.
        self._sun_elevation.setValue(SUN_ELEVATION_UNSET)
        self._sun_elevation.valueChanged.connect(self._on_sun_edited)
        self._sun_derive_btn = QPushButton("Derive from frames", card)
        self._sun_derive_btn.setObjectName("intakeSunDeriveButton")
        self._sun_derive_btn.setToolTip(
            "Compute sun elevation from the frames' own GPS + UTCAtExposure. "
            "Records the flight MINIMUM, because the IEC criterion is a floor."
        )
        self._sun_derive_btn.clicked.connect(self._derive_sun_elevation)
        self._sun_note = QLabel("", card)
        self._sun_note.setObjectName("intakeSunElevationNote")
        self._sun_note.setWordWrap(True)
        # ----- Reflected temperature provenance -----
        # The CLI wizard has always OFFERED ambient as the reflected default
        # and RECORDED that it was accepted. The GUI offered the field with no
        # way to say where the number came from, so a GUI-created site printed
        # a bare value that reads as a measurement of the sky.
        self._reflected_from_ambient = False
        self._reflected_use_ambient_btn = QPushButton("Same as ambient", card)
        self._reflected_use_ambient_btn.setObjectName(
            "intakeReflectedUseAmbientButton")
        self._reflected_use_ambient_btn.setToolTip(
            "Copy the takeoff ambient temperature and record that the sky was "
            "NOT measured. IEC does not require reflected temperature to be "
            "measured every flight, but the report has to say which it was.")
        self._reflected_use_ambient_btn.clicked.connect(
            self._on_use_ambient_for_reflected)
        self._reflected_note = QLabel("", card)
        self._reflected_note.setObjectName("intakeReflectedNote")
        self._reflected_note.setWordWrap(True)
        self._reflected_temp.valueChanged.connect(self._on_reflected_edited)
        # ----- Independent temperature reference -----
        # OPTIONAL and not required by IEC, so it is unset by default and an
        # untouched flight records nothing. It matters because the repo has no
        # independent absolute-temperature reference of any kind, which is the
        # stated reason the rjpeg extractor sits at `-candidate`.
        self._ground_truth_temp = QDoubleSpinBox(card)
        self._ground_truth_temp.setObjectName("intakeGroundTruthTempSpin")
        self._ground_truth_temp.setRange(GROUND_TRUTH_TEMP_UNSET, 200.0)
        self._ground_truth_temp.setDecimals(1)
        self._ground_truth_temp.setSuffix(" °C")
        self._ground_truth_temp.setSpecialValueText("not taken")
        self._ground_truth_temp.setValue(GROUND_TRUTH_TEMP_UNSET)   # see above
        self._ground_truth_temp.valueChanged.connect(self._on_ground_truth_edited)

        self._ground_truth_method = QComboBox(card)
        self._ground_truth_method.setObjectName("intakeGroundTruthMethodCombo")
        self._ground_truth_method.addItem("(method not recorded)", userData="")
        for value, label in GROUND_TRUTH_METHODS:
            self._ground_truth_method.addItem(label, userData=value)
        self._ground_truth_method.currentIndexChanged.connect(
            self._on_ground_truth_edited)

        # WHICH SURFACE. A contact probe on the backsheet is the standard way to
        # measure T_mod and reads far cooler than the front glass the camera
        # images — 13.3 K apart on 2026-08-12, from one probe on one module.
        # Without this the two are indistinguishable in the record.
        self._ground_truth_surface = QComboBox(card)
        self._ground_truth_surface.setObjectName("intakeGroundTruthSurfaceCombo")
        self._ground_truth_surface.addItem("(surface not recorded)", userData="")
        for value, label in GROUND_TRUTH_SURFACES:
            self._ground_truth_surface.addItem(label, userData=value)
        self._ground_truth_surface.currentIndexChanged.connect(
            self._on_ground_truth_edited)

        self._ground_truth_target = QLineEdit(card)
        self._ground_truth_target.setObjectName("intakeGroundTruthTargetEdit")
        self._ground_truth_target.setPlaceholderText("Module — e.g. row 12, module 8")
        self._ground_truth_target.textChanged.connect(self._field_changed)

        self._ground_truth_time = QLineEdit(card)
        self._ground_truth_time.setObjectName("intakeGroundTruthTimeEdit")
        self._ground_truth_time.setPlaceholderText("HH:MM")
        self._ground_truth_time.textChanged.connect(self._field_changed)

        self._ground_truth_instrument = QLineEdit(card)
        self._ground_truth_instrument.setObjectName("intakeGroundTruthInstrumentEdit")
        self._ground_truth_instrument.setPlaceholderText("Instrument make/model")
        self._ground_truth_instrument.textChanged.connect(self._field_changed)

        self._ground_truth_note = QLabel("", card)
        self._ground_truth_note.setObjectName("intakeGroundTruthNote")
        self._ground_truth_note.setWordWrap(True)

        self._notes_edit = QLineEdit(card)
        self._notes_edit.setObjectName("intakeAcquisitionNotesEdit")
        self._notes_edit.setPlaceholderText("Cloud cover, soiling notes, etc.")
        self._notes_edit.textChanged.connect(self._field_changed)

        sub_form.addRow("Ambient (takeoff)", self._ambient_takeoff)
        sub_form.addRow("Ambient (landing)", self._ambient_landing)
        sub_form.addRow("Wind avg", self._wind_avg)
        sub_form.addRow("Wind gust", self._wind_gust)
        _refl_row = QHBoxLayout()
        _refl_row.addWidget(self._reflected_temp)
        _refl_row.addWidget(self._reflected_use_ambient_btn)
        _refl_row.addStretch(1)
        sub_form.addRow("Reflected temp", _refl_row)
        sub_form.addRow("", self._reflected_note)
        _sun_row = QHBoxLayout()
        _sun_row.addWidget(self._sun_elevation)
        _sun_row.addWidget(self._sun_derive_btn)
        _sun_row.addStretch(1)
        sub_form.addRow("Sun elevation", _sun_row)
        sub_form.addRow("", self._sun_note)
        _gt_row = QHBoxLayout()
        _gt_row.addWidget(self._ground_truth_temp)
        _gt_row.addWidget(self._ground_truth_method)
        _gt_row.addWidget(self._ground_truth_surface)
        _gt_row.addStretch(1)
        sub_form.addRow("Reference reading", _gt_row)
        _gt_row2 = QHBoxLayout()
        _gt_row2.addWidget(self._ground_truth_target, stretch=2)
        _gt_row2.addWidget(self._ground_truth_time, stretch=1)
        _gt_row2.addWidget(self._ground_truth_instrument, stretch=2)
        sub_form.addRow("", _gt_row2)
        sub_form.addRow("", self._ground_truth_note)
        sub_form.addRow("Notes", self._notes_edit)
        card_layout.addLayout(sub_form)

        layout.addWidget(card)

        # Calibration card — camera + atmospheric inputs that the
        # radiometric stack needs for non-trivial diagnoses (PID,
        # cell-crack ΔT, atmospheric transmission). PR α captures
        # only; detect-side wiring lands in PR β.
        cal_card = make_card(self)
        cal_card_layout: QVBoxLayout = cal_card.layout()  # type: ignore[assignment]

        cal_header = QLabel("Calibration (camera + atmosphere)", cal_card)
        cal_header.setObjectName("fieldLabel")
        cal_card_layout.addWidget(cal_header)

        cal_form = QFormLayout()
        cal_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        cal_form.setHorizontalSpacing(12)
        cal_form.setVerticalSpacing(10)

        # Aircraft profile picker — PR γ of the G7 arc. Defaults to
        # the last-used aircraft so an operator flying the same drone
        # all day doesn't re-pick per inspection. "(none)" is row 0
        # so a fresh install / operator with no profiles defined sees
        # the panel work exactly as it did pre-PR-γ.
        self._aircraft_picker = QComboBox(cal_card)
        self._aircraft_picker.setObjectName("intakeAircraftPicker")
        self._aircraft_picker.addItem(
            "(none — hand-edit fields below)",
            _AIRCRAFT_PICKER_NONE_DATA,
        )
        # Populate active profiles + default-to-last-used immediately
        # so the picker is operator-ready by the time populate_from_draft
        # fires. Both calls are best-effort; failures fall through to
        # "(none)" so the panel never crashes on bad cache state.
        self._populate_aircraft_picker()
        self._aircraft_picker.currentIndexChanged.connect(
            self._on_aircraft_picker_changed,
        )
        cal_form.addRow("Aircraft profile", self._aircraft_picker)

        self._emissivity_spin = QDoubleSpinBox(cal_card)
        self._emissivity_spin.setObjectName("intakeEmissivitySpin")
        self._emissivity_spin.setRange(EMISSIVITY_VALID_MIN, EMISSIVITY_VALID_MAX)
        self._emissivity_spin.setSingleStep(0.01)
        self._emissivity_spin.setDecimals(2)
        self._emissivity_spin.setValue(DEFAULT_EMISSIVITY_PV_GLASS)
        self._emissivity_spin.valueChanged.connect(self._field_changed)

        self._rh_spin = QDoubleSpinBox(cal_card)
        self._rh_spin.setObjectName("intakeRhSpin")
        self._rh_spin.setRange(0.0, 100.0)
        self._rh_spin.setDecimals(0)
        self._rh_spin.setSuffix(" %")
        self._rh_spin.valueChanged.connect(self._field_changed)

        self._pressure_spin = QDoubleSpinBox(cal_card)
        self._pressure_spin.setObjectName("intakePressureSpin")
        self._pressure_spin.setRange(0.0, 1100.0)
        self._pressure_spin.setDecimals(0)
        self._pressure_spin.setSuffix(" hPa")
        self._pressure_spin.valueChanged.connect(self._field_changed)

        self._distance_spin = QDoubleSpinBox(cal_card)
        self._distance_spin.setObjectName("intakeDistanceSpin")
        self._distance_spin.setRange(0.0, 500.0)
        self._distance_spin.setDecimals(1)
        self._distance_spin.setSuffix(" m")
        self._distance_spin.valueChanged.connect(self._field_changed)

        self._sensor_cal_id_edit = QLineEdit(cal_card)
        self._sensor_cal_id_edit.setObjectName("intakeSensorCalIdEdit")
        self._sensor_cal_id_edit.setPlaceholderText("FLIR-ITC-2024-1138")
        self._sensor_cal_id_edit.textChanged.connect(self._field_changed)

        self._cal_date_edit = QLineEdit(cal_card)
        self._cal_date_edit.setObjectName("intakeCalDateEdit")
        self._cal_date_edit.setPlaceholderText("YYYY-MM-DD")
        self._cal_date_edit.textChanged.connect(self._on_cal_date_changed)

        self._nuc_date_edit = QLineEdit(cal_card)
        self._nuc_date_edit.setObjectName("intakeNucDateEdit")
        self._nuc_date_edit.setPlaceholderText("YYYY-MM-DD")
        self._nuc_date_edit.textChanged.connect(self._field_changed)

        # 🔴 The PYRANOMETER's traceability, beside the camera's. The
        # irradiance READING has been captured since the beginning and the
        # instrument behind it never was -- so `check_acquisition` warned on
        # every GUI-created site about fields the GUI had no box for.
        self._irr_instrument_edit = QLineEdit(cal_card)
        self._irr_instrument_edit.setObjectName("intakeIrrInstrumentEdit")
        self._irr_instrument_edit.setPlaceholderText("Apogee MP-100")
        self._irr_instrument_edit.textChanged.connect(self._field_changed)

        self._irr_cert_edit = QLineEdit(cal_card)
        self._irr_cert_edit.setObjectName("intakeIrrCertEdit")
        self._irr_cert_edit.setPlaceholderText("MP100-88213")
        self._irr_cert_edit.textChanged.connect(self._field_changed)

        self._irr_cal_date_edit = QLineEdit(cal_card)
        self._irr_cal_date_edit.setObjectName("intakeIrrCalDateEdit")
        self._irr_cal_date_edit.setPlaceholderText("YYYY-MM-DD")
        self._irr_cal_date_edit.textChanged.connect(self._field_changed)

        cal_form.addRow("Emissivity", self._emissivity_spin)
        cal_form.addRow("Relative humidity", self._rh_spin)
        cal_form.addRow("Atmospheric pressure", self._pressure_spin)
        cal_form.addRow("Distance to target", self._distance_spin)
        cal_form.addRow("Sensor calibration ID", self._sensor_cal_id_edit)
        cal_form.addRow("Sensor calibration date", self._cal_date_edit)
        cal_form.addRow("Last NUC (UTC date)", self._nuc_date_edit)
        cal_form.addRow("Pyranometer", self._irr_instrument_edit)
        cal_form.addRow("Pyranometer cal. certificate", self._irr_cert_edit)
        cal_form.addRow("Pyranometer cal. date", self._irr_cal_date_edit)
        cal_card_layout.addLayout(cal_form)

        self._cal_warning_label = QLabel("", cal_card)
        self._cal_warning_label.setObjectName("intakeCalWarningLabel")
        self._cal_warning_label.setProperty("warning", True)
        self._cal_warning_label.setVisible(False)
        cal_card_layout.addWidget(self._cal_warning_label)

        layout.addWidget(cal_card)

        # ------------------------------------------------------------------
        # RTK positioning card (G8 β3c)
        # ------------------------------------------------------------------
        # Its own card rather than a row in Calibration: this is POSITIONING
        # provenance, not radiometry, and it lands in [rtk_setup] rather than
        # [acquisition].
        #
        # ⚠️ NOT the same thing as [rtk_gate], which records the ABSENCE of RTK
        # (a bypass with a reason). This records its presence.
        rtk_card = make_card(self)
        rtk_card_layout: QVBoxLayout = rtk_card.layout()  # type: ignore[assignment]

        rtk_header = QLabel("RTK positioning", rtk_card)
        rtk_header.setObjectName("fieldLabel")
        rtk_card_layout.addWidget(rtk_header)

        rtk_form = QFormLayout()
        rtk_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        rtk_form.setHorizontalSpacing(12)
        rtk_form.setVerticalSpacing(10)

        self._rtk_source = QComboBox(rtk_card)
        self._rtk_source.setObjectName("intakeRtkSourceCombo")
        self._rtk_source.addItem("(not recorded)", _RTK_SOURCE_NONE_DATA)
        for _value, _label in RTK_CORRECTION_SOURCES:
            self._rtk_source.addItem(_label, _value)
        self._rtk_source.currentIndexChanged.connect(self._on_rtk_source_changed)
        rtk_form.addRow("Corrections from", self._rtk_source)

        self._basestation_picker = QComboBox(rtk_card)
        self._basestation_picker.setObjectName("intakeBasestationPicker")
        self._basestation_picker.addItem(
            "(none — hand-edit below)", _BASESTATION_PICKER_NONE_DATA,
        )
        self._populate_basestation_picker()
        self._basestation_picker.currentIndexChanged.connect(
            self._on_basestation_picker_changed,
        )
        rtk_form.addRow("Base station", self._basestation_picker)

        self._rtk_height_spin = QDoubleSpinBox(rtk_card)
        self._rtk_height_spin.setObjectName("intakeRtkHeightSpin")
        # Minimum 0.00 is also the "not recorded" sentinel, so an untouched box
        # means exactly what it appears to. That is the #571 shape handled on
        # purpose: there, an untouched spin box wrote a fabricated 0.0° sun
        # elevation because 0.0 was both the default AND a plausible value.
        self._rtk_height_spin.setRange(0.0, 10.0)
        self._rtk_height_spin.setSingleStep(0.005)
        # ⚠️ MILLIMETRES, not centimetres. Antenna height error goes straight
        # into RTK vertical position, and surveyors record it to the mm (1.842).
        # Two decimals silently rounded 1.842 -> 1.84, i.e. the widget quietly
        # discarded precision the operator had measured. The catalog's
        # `typical_antenna_height_m` stays at 2 dp on purpose — it is a typical
        # value, not a measurement.
        self._rtk_height_spin.setDecimals(3)
        self._rtk_height_spin.setSuffix(" m")
        self._rtk_height_spin.valueChanged.connect(self._on_rtk_height_changed)
        rtk_form.addRow("Antenna height", self._rtk_height_spin)

        self._rtk_height_confirmed = QCheckBox(
            "I measured this at the tripod for this setup", rtk_card,
        )
        self._rtk_height_confirmed.setObjectName("intakeRtkHeightConfirmed")
        self._rtk_height_confirmed.stateChanged.connect(self._field_changed)
        rtk_form.addRow("", self._rtk_height_confirmed)

        self._rtk_height_hint = QLabel(_RTK_HEIGHT_HINT, rtk_card)
        self._rtk_height_hint.setObjectName("intakeRtkHeightHint")
        self._rtk_height_hint.setWordWrap(True)
        self._rtk_height_hint.setStyleSheet(
            "QLabel { color: #5C6577; font-size: 9pt; }"
        )
        rtk_form.addRow("", self._rtk_height_hint)

        self._rtk_survey = QLineEdit(rtk_card)
        self._rtk_survey.setObjectName("intakeRtkSurveyEdit")
        self._rtk_survey.setPlaceholderText(
            "how the base position was established / NTRIP mountpoint"
        )
        self._rtk_survey.textChanged.connect(self._field_changed)
        rtk_form.addRow("Base position", self._rtk_survey)

        rtk_card_layout.addLayout(rtk_form)
        layout.addWidget(rtk_card)

        self._refresh_rtk_enablement()
        layout.addStretch(1)

    def _make_temp_spin(
        self,
        parent: QWidget,
        object_name: str,
        lo: float = -40.0,
        hi: float = 60.0,
    ) -> QDoubleSpinBox:
        spin = QDoubleSpinBox(parent)
        spin.setObjectName(object_name)
        spin.setRange(lo, hi)
        spin.setDecimals(1)
        spin.setSuffix(" °C")
        spin.valueChanged.connect(self._field_changed)
        return spin

    def _make_wind_spin(self, parent: QWidget, object_name: str) -> QDoubleSpinBox:
        spin = QDoubleSpinBox(parent)
        spin.setObjectName(object_name)
        spin.setRange(0.0, 50.0)
        spin.setDecimals(1)
        spin.setSuffix(" m/s")
        spin.valueChanged.connect(self._field_changed)
        return spin

    # ------------------------------------------------------------------
    # readings table mechanics
    # ------------------------------------------------------------------

    def _add_reading(self) -> None:
        # Snapshot the suggested time BEFORE the new row exists; once
        # insertRow() runs, _default_next_time() would inspect the new
        # (empty) row and always return the 09:30 fallback.
        next_time = self._default_next_time()
        self._table.blockSignals(True)
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._table.setItem(row, 0, QTableWidgetItem(next_time))
        self._table.setItem(row, 1, QTableWidgetItem("0"))
        self._table.blockSignals(False)
        self._refresh_chart()
        self._field_changed()

    def _remove_selected_reading(self) -> None:
        rows = sorted({i.row() for i in self._table.selectedIndexes()}, reverse=True)
        if not rows:
            return
        self._table.blockSignals(True)
        for row in rows:
            self._table.removeRow(row)
        self._table.blockSignals(False)
        self._refresh_chart()
        self._field_changed()

    def _default_next_time(self) -> str:
        """If at least one reading exists, suggest +30 min from the
        last one; otherwise default to 09:30 (start of a typical
        utility-scale solar window)."""
        if self._table.rowCount() == 0:
            return "09:30"
        last_item = self._table.item(self._table.rowCount() - 1, 0)
        if last_item is None:
            return "09:30"
        try:
            hh, mm = last_item.text().split(":")
            minutes = int(hh) * 60 + int(mm) + 30
            return f"{(minutes // 60) % 24:02d}:{minutes % 60:02d}"
        except (ValueError, AttributeError):
            return "09:30"

    def _on_item_changed(self, _item) -> None:
        if self._suspend_signals:
            return
        self._refresh_chart()
        self._field_changed()

    def _refresh_chart(self) -> None:
        self._chart.redraw(self._readings_from_table())

    def _readings_from_table(self) -> list[IrradianceReading]:
        out: list[IrradianceReading] = []
        for row in range(self._table.rowCount()):
            time_item = self._table.item(row, 0)
            value_item = self._table.item(row, 1)
            if time_item is None or value_item is None:
                continue
            time = time_item.text().strip()
            try:
                value = int(value_item.text().strip() or 0)
            except ValueError:
                continue
            if not time:
                continue
            out.append(IrradianceReading(time=time, w_per_m2=value))
        return out

    def _field_changed(self, *_args) -> None:
        if self._suspend_signals:
            return
        self.fieldChanged.emit()

    # ------------------------------------------------------------------
    # IntakePanelBase contract
    # ------------------------------------------------------------------

    def populate_from_draft(self, draft: IntakeDraft) -> None:
        self._suspend_signals = True
        self._sun_from_frames = bool(draft.sun_elevation_from_frames)
        self._sun_elevation.setValue(
            SUN_ELEVATION_UNSET if draft.sun_elevation_deg is None
            else float(draft.sun_elevation_deg))
        self._sun_note.setText(
            "Derived from the frames' GPS + UTCAtExposure."
            if draft.sun_elevation_from_frames else "")
        self._table.blockSignals(True)
        self._table.setRowCount(0)
        for reading in draft.irradiance_readings:
            row = self._table.rowCount()
            self._table.insertRow(row)
            self._table.setItem(row, 0, QTableWidgetItem(reading.time))
            self._table.setItem(row, 1, QTableWidgetItem(str(reading.w_per_m2)))
        self._table.blockSignals(False)
        self._ambient_takeoff.setValue(float(draft.ambient_c_takeoff))
        self._ambient_landing.setValue(float(draft.ambient_c_landing))
        self._wind_avg.setValue(float(draft.wind_avg_m_per_s))
        self._wind_gust.setValue(float(draft.wind_gust_m_per_s))
        self._reflected_temp.setValue(float(draft.reflected_temp_c))
        self._reflected_from_ambient = bool(
            draft.reflected_temp_from_ambient)
        self._reflected_note.setText(
            'assumed = ambient; the sky was not measured'
            if draft.reflected_temp_from_ambient else '')
        self._ground_truth_temp.setValue(
            GROUND_TRUTH_TEMP_UNSET if draft.ground_truth_temp_c is None
            else float(draft.ground_truth_temp_c))
        self._ground_truth_target.setText(draft.ground_truth_target)
        self._ground_truth_time.setText(draft.ground_truth_time_local)
        self._ground_truth_instrument.setText(draft.ground_truth_instrument)
        # --- RTK positioning ---------------------------------------------
        # blockSignals throughout: restoring a saved draft must not look like
        # operator edits, and must NOT trip the confirmation-clearing handlers —
        # a reload that silently unticked a real confirmation would be its own
        # data-loss bug.
        for _w in (self._rtk_source, self._basestation_picker,
                   self._rtk_height_spin, self._rtk_height_confirmed):
            _w.blockSignals(True)
        _src_idx = self._rtk_source.findData(draft.rtk_correction_source or "")
        self._rtk_source.setCurrentIndex(_src_idx if _src_idx >= 0 else 0)
        _bs_idx = self._basestation_picker.findData(
            draft.rtk_basestation_serial or "")
        self._basestation_picker.setCurrentIndex(_bs_idx if _bs_idx >= 0 else 0)
        self._rtk_height_spin.setValue(
            0.0 if draft.rtk_antenna_height_m is None
            else float(draft.rtk_antenna_height_m))
        self._rtk_height_confirmed.setChecked(
            bool(draft.rtk_antenna_height_confirmed))
        for _w in (self._rtk_source, self._basestation_picker,
                   self._rtk_height_spin, self._rtk_height_confirmed):
            _w.blockSignals(False)
        self._rtk_survey.setText(draft.rtk_survey_method)
        self._refresh_rtk_enablement()

        _gt_idx = self._ground_truth_method.findData(draft.ground_truth_method or "")
        self._ground_truth_method.setCurrentIndex(max(_gt_idx, 0))
        _gs_idx = self._ground_truth_surface.findData(draft.ground_truth_surface or "")
        self._ground_truth_surface.setCurrentIndex(max(_gs_idx, 0))
        self._notes_edit.setText(draft.acquisition_notes)
        self._emissivity_spin.setValue(float(draft.emissivity))
        self._rh_spin.setValue(float(draft.rh_percent))
        self._pressure_spin.setValue(float(draft.pressure_hpa))
        self._distance_spin.setValue(float(draft.distance_to_target_m))
        self._sensor_cal_id_edit.setText(draft.sensor_calibration_id)
        self._cal_date_edit.setText(draft.calibration_date_utc)
        self._irr_instrument_edit.setText(draft.irradiance_instrument)
        self._irr_cert_edit.setText(draft.irradiance_cal_cert_id)
        self._irr_cal_date_edit.setText(draft.irradiance_cal_date)
        self._nuc_date_edit.setText(draft.nuc_last_done_utc)
        self._refresh_chart()
        self._refresh_calibration_warning()
        self._suspend_signals = False
        # S2.3 of the 2026-06-27 newcomer assessment: when the picker
        # was pre-selected to the cached last-used aircraft but the
        # calibration fields stayed at their defaults/blanks, the
        # picker UI implied "this aircraft is applied" while the
        # fields didn't reflect it. Close that gap with a conservative
        # first-paint autofill: trigger autofill + emit the audit
        # event IFF the picker has a real aircraft selected AND the
        # calibration fields look untouched. Won't overwrite hand-
        # entered values on an edit-mode draft.
        self._apply_first_paint_autofill_if_appropriate()
        # Re-derive the reference-reading caveat for a RELOADED draft. Without
        # this, reopening a flight whose reading was taken with an IR gun shows
        # the number with no warning attached — and the warning is the part that
        # governs how much the number is worth.
        self._refresh_ground_truth_note()

    def _on_reflected_edited(self, *_args) -> None:
        """Typing over the value makes it operator-entered again.

        Mirrors :meth:`_on_sun_edited`. Otherwise the provenance flag would
        outlive the number it describes, and the report would print
        "assumed = ambient" beside a figure the operator measured -- the same
        error as the omission, pointing the other way.
        """
        if not self._suspend_signals:
            self._reflected_from_ambient = False
            self._reflected_note.setText("")
        self._field_changed()

    def _on_use_ambient_for_reflected(self) -> None:
        """Copy takeoff ambient into reflected temp AND record the assumption.

        The CLI wizard has always offered this (`tnv/wizard/preflight.py`); the
        GUI offered the field with no way to say where the number came from.
        """
        if not self._suspend_signals:
            self._suspend_signals = True
            try:
                self._reflected_temp.setValue(
                    float(self._ambient_takeoff.value()))
            finally:
                self._suspend_signals = False
            self._reflected_from_ambient = True
            self._reflected_note.setText(
                "assumed = ambient; the sky was not measured")
            self._field_changed()

    def _on_sun_edited(self, *_args) -> None:
        """Typing over a derived value makes it operator-estimated again.

        Otherwise the provenance flag would outlive the number it describes, and the
        audit would claim a hand-typed elevation came from the frames.
        """
        if not self._suspend_signals:
            self._sun_from_frames = False
            self._sun_note.setText("")
        self._field_changed()

    def _on_ground_truth_edited(self, *_args) -> None:
        """Operator edit: update the caveat, then report the change."""
        self._refresh_ground_truth_note()
        self._field_changed()

    def _refresh_ground_truth_note(self) -> None:
        """Say on screen what the reading is worth, at the moment it is entered.

        ⚠️ Deliberately does NOT emit `fieldChanged` — `populate_from_draft`
        calls it, and populate emitting a change arms the 350 ms autosave, which
        recreates `.intake-draft.toml` for an already-submitted site and makes it
        reappear forever under "Continue a draft". Caught by
        `test_opening_does_not_resurrect_a_draft` when this was one method.

        🔑 An IR spot thermometer applies the SAME emissivity and reflected-
        temperature assumptions the camera does, so a matching reading is the
        same measurement taken twice, not corroboration. The operator is the
        only person who can choose the contact probe instead, and the only
        moment that choice is live is while they are standing in the array —
        which is why this warning belongs here and not in a report footnote
        read weeks later.
        """
        method = self._ground_truth_method.currentData() or ""
        surface = self._ground_truth_surface.currentData() or ""
        taken = self._ground_truth_temp.value() > GROUND_TRUTH_TEMP_UNSET
        if not taken:
            self._ground_truth_note.setText("")
        elif method == METHOD_CONTACT and surface == SURFACE_FRONT_GLASS:
            self._ground_truth_note.setText(
                "Independent of the camera, and on the face the camera images — "
                "this is the reference that can actually check an absolute "
                "temperature."
            )
        elif method == METHOD_CONTACT and surface == SURFACE_BACKSHEET:
            # The moment this matters is NOW, standing at the module: moving the
            # probe to the front is seconds of work, and discovering it weeks
            # later costs a site visit. 2026-08-12 is exactly that story.
            self._ground_truth_note.setText(
                "⚠ Backsheet readings are the standard T_mod, but the camera "
                "images the FRONT GLASS — measured 2026-08-12, the two differed "
                "by 13.3 K on one module. This is a valid module temperature and "
                "NOT a check on the camera. Move the probe to the front face if "
                "you can."
            )
        elif method == METHOD_CONTACT and not surface:
            self._ground_truth_note.setText(
                "⚠ Independent method — but record WHICH SURFACE. Front glass "
                "checks the camera; the backsheet reads ~13 K cooler and cannot."
            )
        elif method == METHOD_CONTACT:
            self._ground_truth_note.setText(
                "⚠ Independent method, but this surface is not the face the "
                "camera images, so it cannot check absolute temperature."
            )
        elif method == METHOD_IR_THERMOMETER:
            self._ground_truth_note.setText(
                "⚠ An IR spot reading shares the camera's emissivity and "
                "reflected-temperature assumptions, so agreement does NOT verify "
                "absolute temperature. Use a contact probe if you have one."
            )
        else:
            self._ground_truth_note.setText(
                "⚠ Record how it was measured — without that, the reading cannot "
                "be treated as an independent reference."
            )

    def _derive_sun_elevation(self) -> None:
        """Compute sun elevation from the frames, as the CLI wizard does (#514).

        Records the flight MINIMUM (`gate_value_deg`) because the IEC criterion is a
        floor. Best-effort: every failure path — no site yet, no frames_dir, folder
        gone, no GPS, no UTCAtExposure — tells the operator and leaves the field alone,
        because they can always measure the sun angle themselves.
        """
        frames = self._configured_frames_dir()
        if frames is None:
            self._sun_note.setText(
                "No frames folder configured for this site yet — type the angle, or "
                "set [detect.rjpeg_frame].frames_dir first.")
            return
        try:
            from tnv.solar_position import derive_flight_sun_elevation

            result = derive_flight_sun_elevation(frames)
        except Exception as exc:  # noqa: BLE001 - reported, never raised at the operator
            self._sun_note.setText(f"Could not derive from frames: {exc}")
            return
        if result is None:
            self._sun_note.setText(
                "Frames carry no usable GPS + UTCAtExposure — type the angle instead.")
            return

        self._suspend_signals = True
        self._sun_elevation.setValue(float(result.gate_value_deg))
        self._suspend_signals = False
        self._sun_from_frames = True
        self._sun_note.setText(
            f"Derived: {result.summary()} — using the MINIMUM "
            f"({result.gate_value_deg:.1f}°), the value the IEC floor is judged against.")
        self._field_changed()

    def _configured_frames_dir(self):
        """The site's `[detect.rjpeg_frame].frames_dir`, or None.

        The GUI intake does not capture this — it comes from the scaffolded site.toml,
        the same place `run_inspection` and the confirm-before-write check read it.
        """
        from pathlib import Path
        import tomllib

        short_id = getattr(self, "_short_id", "") or ""
        repo_root = getattr(self, "_repo_root", None)
        if not short_id or repo_root is None:
            return None
        site_toml = Path(repo_root) / "sites" / short_id / "site.toml"
        try:
            with open(site_toml, "rb") as fh:
                data = tomllib.load(fh)
        except (OSError, tomllib.TOMLDecodeError):
            return None
        raw = ((data.get("detect") or {}).get("rjpeg_frame") or {}).get("frames_dir")
        if not raw:
            return None
        folder = Path(raw)
        return folder if folder.is_dir() else None

    def apply_to_draft(self, draft: IntakeDraft) -> None:
        draft.irradiance_readings = self._readings_from_table()
        draft.ambient_c_takeoff = float(self._ambient_takeoff.value())
        draft.reflected_temp_from_ambient = bool(
            getattr(self, '_reflected_from_ambient', False))
        draft.ambient_c_landing = float(self._ambient_landing.value())
        draft.wind_avg_m_per_s = float(self._wind_avg.value())
        draft.wind_gust_m_per_s = float(self._wind_gust.value())
        draft.reflected_temp_c = float(self._reflected_temp.value())
        _sun = float(self._sun_elevation.value())
        # --- RTK positioning ---------------------------------------------
        draft.rtk_correction_source = self._rtk_source.currentData() or ""
        draft.rtk_basestation_serial = (
            self._basestation_picker.currentData() or "")
        _h = float(self._rtk_height_spin.value())
        # 0.00 is the not-recorded sentinel, not a height. Writing it as a
        # number would claim the antenna sat at its own ground point.
        draft.rtk_antenna_height_m = None if _h <= 0 else _h
        # A confirmation cannot outlive the number it affirmed.
        draft.rtk_antenna_height_confirmed = (
            draft.rtk_antenna_height_m is not None
            and self._rtk_height_confirmed.isChecked())
        draft.rtk_survey_method = self._rtk_survey.text().strip()
        draft.sun_elevation_deg = None if _sun <= SUN_ELEVATION_UNSET else _sun
        draft.sun_elevation_from_frames = (
            self._sun_from_frames and draft.sun_elevation_deg is not None)
        _gt = float(self._ground_truth_temp.value())
        draft.ground_truth_temp_c = None if _gt <= GROUND_TRUTH_TEMP_UNSET else _gt
        draft.ground_truth_target = self._ground_truth_target.text().strip()
        draft.ground_truth_time_local = self._ground_truth_time.text().strip()
        draft.ground_truth_instrument = self._ground_truth_instrument.text().strip()
        draft.ground_truth_method = self._ground_truth_method.currentData() or ""
        draft.ground_truth_surface = self._ground_truth_surface.currentData() or ""
        draft.acquisition_notes = self._notes_edit.text().strip()
        draft.emissivity = float(self._emissivity_spin.value())
        draft.rh_percent = float(self._rh_spin.value())
        draft.pressure_hpa = float(self._pressure_spin.value())
        draft.distance_to_target_m = float(self._distance_spin.value())
        draft.sensor_calibration_id = self._sensor_cal_id_edit.text().strip()
        draft.calibration_date_utc = self._cal_date_edit.text().strip()
        draft.irradiance_instrument = self._irr_instrument_edit.text().strip()
        draft.irradiance_cal_cert_id = self._irr_cert_edit.text().strip()
        draft.irradiance_cal_date = self._irr_cal_date_edit.text().strip()
        draft.nuc_last_done_utc = self._nuc_date_edit.text().strip()

    # ------------------------------------------------------------------
    # calibration date warning
    # ------------------------------------------------------------------

    def _on_cal_date_changed(self, _text: str) -> None:
        self._refresh_calibration_warning()
        self._field_changed()

    def _refresh_calibration_warning(self) -> None:
        text = self._cal_date_edit.text().strip()
        warning = _calibration_warning(text, datetime.now(timezone.utc))
        if warning:
            self._cal_warning_label.setText(warning)
            self._cal_warning_label.setVisible(True)
        else:
            self._cal_warning_label.clear()
            self._cal_warning_label.setVisible(False)

    # ------------------------------------------------------------------
    # Aircraft profile autofill (PR γ of the G7 arc)
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # RTK positioning (G8 β3c)
    # ------------------------------------------------------------------

    def _populate_basestation_picker(self) -> None:
        """Append every ACTIVE base station to the picker.

        Best-effort: a missing or corrupt catalog leaves just "(none)", which is
        the pre-catalog behaviour. A read failure must not stop an inspection.
        """
        try:
            from tnv.basestation_profiles import (
                active_profiles as _active,
                load_profiles as _load,
            )
            from terranova_operator.services.config import locate_repo_root
        except ImportError:  # pragma: no cover — in-repo
            return
        try:
            for profile in _active(_load(locate_repo_root())):
                self._basestation_picker.addItem(
                    profile.display_label(), profile.serial,
                )
        except Exception:  # pragma: no cover — best-effort
            return

    def _on_basestation_picker_changed(self, *_args) -> None:
        """Prefill the height from the chosen station — and CLEAR the tick.

        ⭐ THE CLEARING IS THE POINT. A different base station has a different
        typical height, so an affirmation the operator made about the previous
        one cannot carry over. Without this, picking station B after confirming
        station A's height would ship B's prefill wearing A's confirmation —
        which is precisely the "prefill laundered into a measurement" failure
        this whole arc exists to prevent.
        """
        serial = self._basestation_picker.currentData() or ""
        self._rtk_height_confirmed.setChecked(False)
        if serial:
            try:
                from tnv.basestation_profiles import get_profile_by_serial
                from terranova_operator.services.config import locate_repo_root

                profile = get_profile_by_serial(serial, locate_repo_root())
            except Exception:  # pragma: no cover — best-effort
                profile = None
            if profile is not None and profile.typical_antenna_height_m > 0:
                # Suspended so the prefill does not look like an operator edit
                # in the audit trail; the tick above is already cleared.
                self._rtk_height_spin.blockSignals(True)
                self._rtk_height_spin.setValue(
                    float(profile.typical_antenna_height_m),
                )
                self._rtk_height_spin.blockSignals(False)
        self._refresh_rtk_enablement()
        self._field_changed()

    def _on_rtk_height_changed(self, *_args) -> None:
        """Any change to the number invalidates a prior confirmation.

        The tick means "I measured THIS number". Editing the number after
        ticking would leave an affirmation attached to a value nobody affirmed,
        so the tick must be the last act.
        """
        self._rtk_height_confirmed.setChecked(False)
        self._field_changed()

    def _on_rtk_source_changed(self, *_args) -> None:
        self._refresh_rtk_enablement()
        self._field_changed()

    def _refresh_rtk_enablement(self) -> None:
        """A network-corrections flight has no local antenna.

        Height and confirmation are disabled for NTRIP rather than merely
        ignored: asking for a number that means nothing trains operators to type
        one, and a typed number is indistinguishable from a measured one later.
        """
        try:
            from tnv.rtk_setup import SOURCES_WITH_LOCAL_ANTENNA
        except ImportError:  # pragma: no cover — in-repo
            return
        source = self._rtk_source.currentData() or ""
        local = source in SOURCES_WITH_LOCAL_ANTENNA
        self._basestation_picker.setEnabled(local)
        self._rtk_height_spin.setEnabled(local)
        self._rtk_height_confirmed.setEnabled(local)
        self._rtk_height_hint.setVisible(local)

    def _populate_aircraft_picker(self) -> None:
        """Append every active aircraft profile to the picker + set
        the initial selection to the last-used aircraft (or "(none)"
        when no cache or the cached serial isn't in the current
        active list).

        Best-effort throughout — profile read failures fall through
        to an empty active list (just "(none)"); cache read failures
        leave the picker on row 0. Signal-suspended so the initial
        population doesn't trip an audit emit before the operator
        has actually touched the picker.
        """
        try:
            from tnv.aircraft_profiles import (
                active_profiles as _active,
                load_profiles as _load,
            )
            from tnv.last_aircraft_cache import (
                load_last_aircraft_serial as _load_last,
            )
        except ImportError:  # pragma: no cover — in-repo
            return

        try:
            from terranova_operator.services.config import (
                locate_repo_root,
            )
            repo_root = locate_repo_root()
        except Exception:  # pragma: no cover — defensive
            return

        profiles = _active(_load(repo_root))
        last_serial = _load_last()

        self._aircraft_picker.blockSignals(True)
        try:
            # Drop everything except the "(none)" row at index 0 so a
            # subsequent refresh doesn't append duplicate rows. The
            # caller never repopulates today (PR γ doesn't ship a
            # "refresh" affordance) but the guard keeps the future
            # additive.
            # ⚠️ Whatever the operator has ALREADY chosen wins over the cache.
            # This method now runs on every entry to the intake screen (so a
            # profile added on the Aircraft screen shows up without a restart),
            # and re-applying `last_serial` each time would silently swap the
            # aircraft mid-intake to whichever was used last. Signals stay
            # blocked throughout, so no autofill fires either way — and that
            # matters: the autofill overwrites emissivity and
            # distance_to_target_m, which is the wipe #565 fixed.
            keep_serial = self._aircraft_picker.currentData() or ""
            while self._aircraft_picker.count() > 1:
                self._aircraft_picker.removeItem(1)
            for profile in profiles:
                self._aircraft_picker.addItem(
                    profile.display_label(), profile.serial,
                )
            restore_to = keep_serial or last_serial
            if restore_to:
                idx = self._aircraft_picker.findData(restore_to)
                if idx >= 0:
                    self._aircraft_picker.setCurrentIndex(idx)
        finally:
            self._aircraft_picker.blockSignals(False)

    def reload_aircraft_profiles(self) -> None:
        """Public entry point for the shell: re-read the profile list from disk.

        A profile added on the Aircraft screen was invisible to intake until the
        application restarted, because this list was built once at construction
        and `MainWindow` never rebuilt it.
        """
        self._populate_aircraft_picker()

    def _on_aircraft_picker_changed(self, index: int) -> None:
        """Autofill (or clear) the five calibration fields based on
        the new selection. Updates the last-used cache + emits the
        ``acquisition.aircraft_profile_applied`` audit event when a
        real profile is picked. Picking "(none)" clears the fields
        + clears the cache + does NOT emit (clearing is not
        "applying a profile")."""
        if self._suspend_signals:
            # Initial setCurrentIndex from _populate_aircraft_picker
            # already runs with signals blocked, but defense-in-depth
            # against draft loads / future flows that touch the
            # picker programmatically.
            return

        serial = self._aircraft_picker.itemData(index)
        if not isinstance(serial, str):
            serial = ""

        if serial == _AIRCRAFT_PICKER_NONE_DATA:
            self._clear_aircraft_autofill_fields()
            self._update_last_aircraft_cache("")
            # No audit emit on clear — see narrative.
            return

        try:
            from tnv.aircraft_profiles import get_profile_by_serial
            from terranova_operator.services.config import (
                locate_repo_root,
            )
            repo_root = locate_repo_root()
            profile = get_profile_by_serial(serial, repo_root)
        except Exception:  # pragma: no cover — defensive
            return

        if profile is None:
            # Picker shows a serial that's no longer in the file
            # (operator decommissioned it in another window then came
            # back here). Fall back to "(none)" rather than rendering
            # a stale autofill.
            self._aircraft_picker.blockSignals(True)
            try:
                self._aircraft_picker.setCurrentIndex(0)
            finally:
                self._aircraft_picker.blockSignals(False)
            self._clear_aircraft_autofill_fields()
            self._update_last_aircraft_cache("")
            return

        self._apply_aircraft_autofill(profile)
        self._update_last_aircraft_cache(profile.serial)
        self._emit_aircraft_profile_applied(profile)

    def _apply_first_paint_autofill_if_appropriate(self) -> None:
        """Trigger autofill on the cached aircraft if + only if the
        calibration fields look untouched.

        Conservative heuristic from S2.3 of the 2026-06-27 newcomer
        assessment. Considers the calibration fields "untouched" when
        ``sensor_calibration_id`` + ``calibration_date_utc`` +
        ``nuc_last_done_utc`` are ALL blank. The emissivity +
        distance fields aren't part of the check — they have numeric
        defaults (0.88 + 0.0) that don't reliably distinguish
        "operator typed this" from "default".

        Edit-mode drafts that loaded any prior calibration values
        are NOT autofilled — preserves operator intent. Only
        truly-fresh drafts (or operator-deliberately-cleared
        drafts) get the auto-apply.

        When autofill IS triggered, the audit event fires with the
        same payload shape as the picker-triggered path so the
        audit log accurately records which aircraft was used for
        this inspection — even if the operator never touched the
        picker. Closes the audit-log gap from S2.3.
        """
        serial = self._aircraft_picker.currentData()
        if not isinstance(serial, str) or not serial:
            return  # picker is "(none)" — nothing to apply

        # 🔴 THIS GUARD USED TO INSPECT THE WRONG FIELDS.
        #
        # It checked only the three STRING fields below, while the autofill writes
        # FIVE — including `emissivity` and `distance_to_target_m`. Any aircraft
        # profile whose cal-ID/date/NUC strings are blank (common: not every airframe
        # has a factory cal ID on file) left the guard permanently true, so EVERY
        # visit to this panel silently re-wrote those two numbers from the profile.
        #
        # Consequences seen in review: an operator typed emissivity 0.85 / distance
        # 45.0, navigated away and back, and the draft held 0.95 / 12.0 again. Worse,
        # `populate_from_draft` runs on every field-tablet submission, so a pilot's
        # measured values were overwritten by the profile the moment they arrived.
        #
        # ⚠️ Emissivity feeds the Planck inversion — it sets EVERY temperature in the
        # flight. This is the #555 class of harm: a measured value silently replaced
        # by a default that looks just as plausible.
        #
        # The guard now asks the question that actually matters: has ANY field this
        # autofill would write already been set? A blank string, a 0.0 distance and
        # the untouched IEC default emissivity together mean "nothing entered yet".
        sensor_blank = not self._sensor_cal_id_edit.text().strip()
        cal_date_blank = not self._cal_date_edit.text().strip()
        nuc_blank = not self._nuc_date_edit.text().strip()
        distance_blank = float(self._distance_spin.value()) == 0.0
        emissivity_untouched = (
            abs(float(self._emissivity_spin.value()) - DEFAULT_EMISSIVITY_PV_GLASS)
            < 1e-9
        )
        if not (sensor_blank and cal_date_blank and nuc_blank
                and distance_blank and emissivity_untouched):
            return  # something here was entered already; never overwrite it

        try:
            from tnv.aircraft_profiles import get_profile_by_serial
            from terranova_operator.services.config import (
                locate_repo_root,
            )
            repo_root = locate_repo_root()
            profile = get_profile_by_serial(serial, repo_root)
        except Exception:  # pragma: no cover — defensive
            return

        if profile is None:
            return

        self._apply_aircraft_autofill(profile)
        self._emit_aircraft_profile_applied(profile)

    def _apply_aircraft_autofill(self, profile) -> None:
        """Write the five autofill-eligible fields into the form.

        Suspends `_suspend_signals` so the cascade of valueChanged /
        textChanged emits doesn't spam fieldChanged. One explicit
        emit happens at the end so the parent intake screen knows
        the draft is dirty.
        """
        self._suspend_signals = True
        try:
            self._emissivity_spin.setValue(float(profile.emissivity))
            self._sensor_cal_id_edit.setText(profile.sensor_calibration_id)
            self._cal_date_edit.setText(profile.calibration_date_utc)
            self._nuc_date_edit.setText(profile.nuc_last_done_utc)
            self._distance_spin.setValue(float(profile.distance_to_target_m))
        finally:
            self._suspend_signals = False
        # Re-render the stale-cal warning since cal_date may have
        # changed; suspend_signals blocked the textChanged path that
        # would normally trigger it.
        self._refresh_calibration_warning()
        self.fieldChanged.emit()

    def _clear_aircraft_autofill_fields(self) -> None:
        """Reset the five autofill-eligible fields to their blank /
        default state when the operator picks "(none)".

        Per G7 Q5 of the scoping memo: "(none)" is a deliberate
        operator choice meaning 'I want to hand-edit'. Clearing
        first is the least-surprise behavior — leaving the prior
        autofill in place after the operator explicitly picked
        "(none)" would surprise them at preflight gate time.
        """
        self._suspend_signals = True
        try:
            self._emissivity_spin.setValue(DEFAULT_EMISSIVITY_PV_GLASS)
            self._sensor_cal_id_edit.setText("")
            self._cal_date_edit.setText("")
            self._nuc_date_edit.setText("")
            self._distance_spin.setValue(0.0)
        finally:
            self._suspend_signals = False
        self._refresh_calibration_warning()
        self.fieldChanged.emit()

    def _update_last_aircraft_cache(self, serial: str) -> None:
        """Best-effort cache update. Cache failures don't break the
        panel (logged at WARNING inside last_aircraft_cache)."""
        try:
            from tnv.last_aircraft_cache import save_last_aircraft
        except ImportError:  # pragma: no cover — in-repo
            return
        save_last_aircraft(serial)

    def _emit_aircraft_profile_applied(self, profile) -> None:
        """Best-effort `acquisition.aircraft_profile_applied` emit.

        Records which aircraft got picked + which fields the autofill
        wrote, so audit-dashboard queries can answer "which drone
        was the operator using for this inspection?" + "did they
        hand-edit any of the autofilled values before submitting?"
        """
        try:
            from terranova_operator.services.config import (
                locate_repo_root,
            )
            from tnv.audit_log import emit_platform_event
            repo_root = locate_repo_root()
        except Exception:  # pragma: no cover — defensive
            return
        try:
            emit_platform_event(
                repo_root=repo_root,
                event_type="acquisition.aircraft_profile_applied",
                severity="info",
                actor="terranova_operator.acquisition_panel",
                tenant_id="",
                details={
                    "serial": profile.serial,
                    "model": profile.model,
                    "display_name": profile.display_name,
                    "applied_fields": list(_AIRCRAFT_AUTOFILL_FIELDS),
                },
            )
        except Exception:  # pragma: no cover — best-effort
            pass


def _calibration_warning(date_text: str, now: datetime) -> str:
    """Return a non-empty warning string when the sensor calibration
    date parses cleanly AND is older than CALIBRATION_STALE_AFTER_DAYS.
    Empty / unparseable text returns "" — no warning, since we don't
    want to nag the operator about an as-yet-unfilled field."""
    if not date_text:
        return ""
    try:
        parsed = datetime.strptime(date_text, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return ""
    age = now - parsed
    if age > timedelta(days=CALIBRATION_STALE_AFTER_DAYS):
        years = age.days / 365.25
        return f"Sensor calibration is {years:.1f} years old — IEC TS 62446-3 recommends ≤ 2 years."
    return ""
