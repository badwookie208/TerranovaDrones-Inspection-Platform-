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

from terranova_operator.screens.intake_panels._base import (
    IntakePanelBase,
    make_card,
    make_section_header,
)
from terranova_operator.services.intake_draft import IntakeDraft, IrradianceReading
from terranova_operator.theme import BLUE, CARD, CARD_BORDER, NAVY, TEXT, WARNING


IEC_IRRADIANCE_THRESHOLD_W_PER_M2 = 600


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
        self._notes_edit = QLineEdit(card)
        self._notes_edit.setObjectName("intakeAcquisitionNotesEdit")
        self._notes_edit.setPlaceholderText("Cloud cover, soiling notes, etc.")
        self._notes_edit.textChanged.connect(self._field_changed)

        sub_form.addRow("Ambient (takeoff)", self._ambient_takeoff)
        sub_form.addRow("Ambient (landing)", self._ambient_landing)
        sub_form.addRow("Wind avg", self._wind_avg)
        sub_form.addRow("Wind gust", self._wind_gust)
        sub_form.addRow("Reflected temp", self._reflected_temp)
        sub_form.addRow("Notes", self._notes_edit)
        card_layout.addLayout(sub_form)

        layout.addWidget(card)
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
        self._notes_edit.setText(draft.acquisition_notes)
        self._refresh_chart()
        self._suspend_signals = False

    def apply_to_draft(self, draft: IntakeDraft) -> None:
        draft.irradiance_readings = self._readings_from_table()
        draft.ambient_c_takeoff = float(self._ambient_takeoff.value())
        draft.ambient_c_landing = float(self._ambient_landing.value())
        draft.wind_avg_m_per_s = float(self._wind_avg.value())
        draft.wind_gust_m_per_s = float(self._wind_gust.value())
        draft.reflected_temp_c = float(self._reflected_temp.value())
        draft.acquisition_notes = self._notes_edit.text().strip()
