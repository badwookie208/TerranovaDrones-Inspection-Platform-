from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtGui import QBrush

from terranova_operator.models.audit_model import (
    COLUMN_DETAILS,
    COLUMN_DOMAIN,
    COLUMN_EVENT_TYPE,
    COLUMN_SEVERITY,
    COLUMN_SITE,
    COLUMN_TIMESTAMP,
    AuditTableModel,
)


def _event(**overrides) -> dict:
    base = {
        "timestamp_utc": "2026-05-31T20:00:00+00:00",
        "severity": "info",
        "domain": "solar",
        "event_type": "pipeline.run_started",
        "actor": "operator:alice",
        "site_id": "acme-1",
        "details": {"mission_id": "m42"},
    }
    base.update(overrides)
    return base


def test_empty_model_has_zero_rows():
    model = AuditTableModel()
    assert model.rowCount() == 0
    assert model.columnCount() > 0


def test_set_events_populates_and_resets():
    model = AuditTableModel()
    model.set_events([_event(), _event(event_type="pipeline.run_completed")])
    assert model.rowCount() == 2


def test_display_columns():
    model = AuditTableModel([_event()])
    assert model.data(model.index(0, COLUMN_TIMESTAMP)) == "2026-05-31T20:00:00+00:00"
    assert model.data(model.index(0, COLUMN_SEVERITY)) == "info"
    assert model.data(model.index(0, COLUMN_DOMAIN)) == "solar"
    assert model.data(model.index(0, COLUMN_EVENT_TYPE)) == "pipeline.run_started"


def test_details_column_joins_dict():
    model = AuditTableModel([_event()])
    text = model.data(model.index(0, COLUMN_DETAILS))
    assert "mission_id=m42" in text


def test_site_column_reads_top_level_site_id():
    """Site column reads the top-level event.site_id field (not
    details.site_id). Cross-tenant queries surface events from many
    sites — this column is how operators tell them apart."""
    model = AuditTableModel(
        [
            _event(site_id="permian-block-a"),
            _event(site_id="vandenberg-array-7"),
            _event(site_id=""),
        ]
    )
    assert model.data(model.index(0, COLUMN_SITE)) == "permian-block-a"
    assert model.data(model.index(1, COLUMN_SITE)) == "vandenberg-array-7"
    assert model.data(model.index(2, COLUMN_SITE)) == ""


def test_severity_paint_for_error_and_warning():
    model = AuditTableModel(
        [
            _event(severity="info"),
            _event(severity="warning"),
            _event(severity="error"),
            _event(severity="critical"),
        ]
    )
    for row in range(model.rowCount()):
        brush = model.data(
            model.index(row, COLUMN_SEVERITY), Qt.ItemDataRole.BackgroundRole
        )
        assert isinstance(brush, QBrush)


def test_invalid_index_returns_none():
    model = AuditTableModel([_event()])
    assert model.data(QModelIndex()) is None
    assert model.data(model.index(0, 0), Qt.ItemDataRole.EditRole) is None


def test_event_at_bounds():
    model = AuditTableModel([_event()])
    assert model.event_at(0) is not None
    assert model.event_at(99) is None
