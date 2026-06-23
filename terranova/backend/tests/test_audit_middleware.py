"""Unit tests for the audit-middleware policy and extractor functions.

Multi-tenant isolation of the audit log itself lives in
`test_audit_log_isolation.py`; this file pins the routing-table-shaped
decisions (which paths get audited, what action a method maps to,
what resource_type a path maps to) so future schema changes can't
silently bypass review.
"""
from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.middleware.audit import (
    _derive_action,
    _extract_resource,
    _should_audit,
)


def _req(method: str, path: str):
    return SimpleNamespace(method=method, url=SimpleNamespace(path=path))


def _resp(status_code: int):
    return SimpleNamespace(status_code=status_code)


@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
def test_should_audit_mutations_on_v1_with_2xx(method):
    assert _should_audit(_req(method, "/api/v1/sites"), _resp(201))


@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
def test_should_audit_records_4xx_for_security_review(method):
    # Failed mutations are a security-relevant signal — record them.
    assert _should_audit(_req(method, "/api/v1/sites"), _resp(404))


def test_should_audit_skips_5xx():
    # 5xx is a mid-flight failure; Sentry has the trace, no business event.
    assert not _should_audit(_req("POST", "/api/v1/sites"), _resp(500))


def test_should_audit_skips_get():
    # Read volume would dominate; not required for pilot.
    assert not _should_audit(_req("GET", "/api/v1/sites"), _resp(200))


def test_should_audit_skips_health():
    assert not _should_audit(_req("POST", "/health"), _resp(200))


def test_should_audit_skips_clerk_webhook():
    # Webhook signs its own provenance via Clerk; out-of-band.
    assert not _should_audit(_req("POST", "/api/v1/clerk/webhook"), _resp(200))


def test_should_audit_skips_non_v1_paths():
    assert not _should_audit(_req("POST", "/api/v0/sites"), _resp(200))


@pytest.mark.parametrize(
    "method,expected",
    [("POST", "create"), ("PATCH", "update"), ("DELETE", "delete")],
)
def test_derive_action_from_method(method, expected):
    assert _derive_action(method, "/api/v1/sites") == expected


def test_extract_resource_site_by_id():
    uid = str(uuid4())
    assert _extract_resource(f"/api/v1/sites/{uid}") == ("site", uid)


def test_extract_resource_inspection_report_takes_precedence_over_inspection():
    uid = str(uuid4())
    rt, rid = _extract_resource(f"/api/v1/inspections/{uid}/reports")
    # Must NOT match the bare-inspection pattern — the more-specific
    # "inspection-report" pattern goes first.
    assert rt == "inspection-report"
    assert rid == uid


def test_extract_resource_defect_photo_takes_precedence_over_defect():
    uid = str(uuid4())
    rt, _ = _extract_resource(f"/api/v1/defects/{uid}/photos")
    assert rt == "defect-photo"


def test_extract_resource_site_inverter_data():
    uid = str(uuid4())
    rt, rid = _extract_resource(f"/api/v1/sites/{uid}/inverter-data")
    assert rt == "site-inverter-data"
    assert rid == uid


def test_extract_resource_collection_endpoints():
    assert _extract_resource("/api/v1/sites") == ("site", None)
    assert _extract_resource("/api/v1/inspections") == ("inspection", None)
    assert _extract_resource("/api/v1/defects") == ("defect", None)
    assert _extract_resource("/api/v1/assets") == ("asset", None)


def test_extract_resource_organization_me():
    assert _extract_resource("/api/v1/organizations/me") == ("organization", None)


def test_extract_resource_unknown_path_returns_none():
    assert _extract_resource("/api/v1/whatever") == (None, None)
