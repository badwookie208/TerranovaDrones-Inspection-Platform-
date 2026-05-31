from __future__ import annotations

"""Pure-Python tests for terranova_operator.services.anomalies."""

import json

import pytest

from tests.operator.conftest import (
    attach_anomalies,
    make_synthetic_customer,
    make_synthetic_site,
)

from terranova_operator.services.anomalies import (
    anomalies_path,
    load_anomalies,
    load_summary,
    summary_path,
)


@pytest.fixture
def site_with_anomalies(tmp_path):
    make_synthetic_customer(tmp_path, "acme")
    site = make_synthetic_site(
        tmp_path, "acme-1-2026-03-15", name="Acme 1", customer_slug="acme"
    )
    attach_anomalies(site)
    summary = site / "analysis" / "summary.json"
    summary.write_text(
        json.dumps(
            {
                "anomaly_count": 3,
                "high_severity_count": 1,
                "annual_revenue_loss_usd": 458.0,
                "affected_kw": 0.257,
            }
        ),
        encoding="utf-8",
    )
    return site


def test_load_anomalies_round_trip(site_with_anomalies):
    out = load_anomalies(site_with_anomalies)
    ids = {a.id for a in out}
    assert ids == {"A001", "A002", "A003"}


def test_load_summary_round_trip(site_with_anomalies):
    summary = load_summary(site_with_anomalies)
    assert summary["anomaly_count"] == 3
    assert summary["high_severity_count"] == 1


def test_load_anomalies_missing_file_returns_empty(tmp_path):
    site = tmp_path / "fresh-site"
    site.mkdir()
    assert load_anomalies(site) == []


def test_load_anomalies_malformed_json_returns_empty(tmp_path):
    site = tmp_path / "broken"
    site.mkdir()
    (site / "analysis").mkdir()
    (site / "analysis" / "anomalies.json").write_text("not json", encoding="utf-8")
    assert load_anomalies(site) == []


def test_load_anomalies_skips_malformed_entries(tmp_path):
    site = tmp_path / "partial"
    site.mkdir()
    (site / "analysis").mkdir()
    (site / "analysis" / "anomalies.json").write_text(
        json.dumps(
            [
                {"id": "A001"},  # missing required fields
                None,
                {
                    "id": "A002",
                    "lat": 0.0,
                    "lon": 0.0,
                    "delta_t_c": 5.0,
                    "class_slug": "x",
                    "class_name": "X",
                    "severity": "Low",
                    "confidence": 0.5,
                    "recommended_action": "act",
                    "production_derate": 0.1,
                    "address": "INV/STR/MOD",
                    "priority": "P3",
                },
            ]
        ),
        encoding="utf-8",
    )
    out = load_anomalies(site)
    assert [a.id for a in out] == ["A002"]


def test_paths_helpers(tmp_path):
    assert anomalies_path(tmp_path).name == "anomalies.json"
    assert summary_path(tmp_path).name == "summary.json"
