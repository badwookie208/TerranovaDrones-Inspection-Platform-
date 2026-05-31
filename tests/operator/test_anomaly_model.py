from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtGui import QBrush

from tnv.classify import ClassifiedAnomaly

from terranova_operator.models.anomaly_model import (
    COLUMN_LOSS,
    COLUMN_PRIORITY,
    COLUMN_SEVERITY,
    AnomalyTableModel,
    priority_color,
)


def _anomaly(**overrides) -> ClassifiedAnomaly:
    defaults = dict(
        id="A001",
        lat=0.0,
        lon=0.0,
        delta_t_c=15.0,
        class_slug="bypass_diode",
        class_name="Bypass Diode Failure",
        severity="High",
        confidence=0.8,
        recommended_action="Replace",
        production_derate=0.33,
        address="INV-01/STR-01/MOD-01",
        priority="P0",
        kw_affected=0.18,
        annual_loss_usd=320.0,
    )
    defaults.update(overrides)
    return ClassifiedAnomaly(**defaults)


def test_empty_model_has_zero_rows():
    model = AnomalyTableModel()
    assert model.rowCount() == 0
    assert model.columnCount() > 0


def test_set_anomalies_populates_rows():
    model = AnomalyTableModel([_anomaly(), _anomaly(id="A002")])
    assert model.rowCount() == 2


def test_priority_column_paints_p0_red():
    model = AnomalyTableModel([_anomaly(priority="P0")])
    brush = model.data(
        model.index(0, COLUMN_PRIORITY), Qt.ItemDataRole.BackgroundRole
    )
    assert isinstance(brush, QBrush)
    assert priority_color("P0") is not None


def test_priority_falls_back_to_severity_mapping():
    # Anomaly stored without an explicit priority — model derives from severity.
    a = _anomaly(priority="", severity="High")
    model = AnomalyTableModel([a])
    assert model.data(model.index(0, COLUMN_PRIORITY)) == "P0"


def test_loss_column_formats_as_currency():
    model = AnomalyTableModel([_anomaly(annual_loss_usd=1234.56)])
    assert model.data(model.index(0, COLUMN_LOSS)) == "$1,235"


def test_severity_column_passes_through():
    model = AnomalyTableModel([_anomaly(severity="Medium-High")])
    assert model.data(model.index(0, COLUMN_SEVERITY)) == "Medium-High"


def test_invalid_index_returns_none():
    model = AnomalyTableModel([_anomaly()])
    assert model.data(QModelIndex()) is None
    assert model.data(model.index(0, 0), Qt.ItemDataRole.EditRole) is None


def test_anomaly_at_bounds():
    model = AnomalyTableModel([_anomaly()])
    assert model.anomaly_at(0) is not None
    assert model.anomaly_at(99) is None
