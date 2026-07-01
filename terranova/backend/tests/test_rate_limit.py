"""Per-IP rate limit tests (Tier-S3 pilot-readiness).

These tests flip slowapi between enabled/disabled at runtime via the
shared Limiter instance. The conftest's per-test `clean_tables` fixture
truncates between tests, but slowapi's in-memory counter persists in
the Limiter instance across tests — `_storage.reset()` between tests
keeps the counts deterministic.
"""
from __future__ import annotations

import pytest

from types import SimpleNamespace

from app.middleware.rate_limit import get_client_ip, limiter


@pytest.fixture(autouse=True)
def _reset_limiter_storage():
    """Clear slowapi's in-memory counters between tests; flip limiter on."""
    limiter.reset()
    limiter.enabled = True
    yield
    limiter.enabled = True


# ---------------------------------------------------------------------------
# get_client_ip — X-Forwarded-For unwrap
# ---------------------------------------------------------------------------


def _req(headers: dict[str, str], client_host: str = "127.0.0.1"):
    """Synthetic Request stub with just enough surface for get_client_ip."""
    return SimpleNamespace(
        headers=headers,
        client=SimpleNamespace(host=client_host),
    )


def test_get_client_ip_prefers_xff_first_entry():
    """Render sets X-Forwarded-For = '<real-client>, <render-proxy>'."""
    ip = get_client_ip(_req({"X-Forwarded-For": "203.0.113.5, 10.0.0.1"}))
    assert ip == "203.0.113.5"


def test_get_client_ip_strips_whitespace():
    ip = get_client_ip(_req({"X-Forwarded-For": "  203.0.113.5  ,10.0.0.1"}))
    assert ip == "203.0.113.5"


def test_get_client_ip_single_xff_entry():
    ip = get_client_ip(_req({"X-Forwarded-For": "203.0.113.5"}))
    assert ip == "203.0.113.5"


def test_get_client_ip_falls_back_to_remote_address_when_no_xff():
    """Local dev / direct connection / tests — no proxy header."""
    ip = get_client_ip(_req({}, client_host="192.168.1.10"))
    assert ip == "192.168.1.10"


def test_get_client_ip_falls_back_when_xff_header_blank():
    """Defensive: an XFF header set to empty string shouldn't break."""
    ip = get_client_ip(_req({"X-Forwarded-For": ""}, client_host="192.168.1.10"))
    assert ip == "192.168.1.10"


def test_get_client_ip_falls_back_when_xff_first_entry_blank():
    """Defensive: '  , 10.0.0.1' shouldn't claim '' as the client."""
    ip = get_client_ip(
        _req({"X-Forwarded-For": "  , 10.0.0.1"}, client_host="192.168.1.10")
    )
    assert ip == "192.168.1.10"


@pytest.mark.asyncio
async def test_default_limit_allows_normal_traffic(client, seeded_org, admin_headers):
    """A small burst of GETs under the default limit (60/min) all succeed."""
    for _ in range(5):
        r = await client.get("/api/v1/sites", headers=admin_headers)
        assert r.status_code == 200


@pytest.mark.asyncio
async def test_upload_limit_429s_after_five_requests(
    client, seeded_org, admin_headers,
):
    """6th report-job enqueue in the same minute is rejected with 429.

    Uses the async report-job enqueue endpoint because it's decorated
    with @limiter.limit(upload_limit). The actual work is off-loaded to
    the worker, but a fake inspection_id 404s before the enqueue runs;
    that still counts against the limit (rate-limiting happens BEFORE
    the route body). Prior to the sync-endpoint cleanup PR (2026-07-01)
    this test hit POST /reports; migrated to /reports/jobs when the old
    sync endpoint was removed."""
    fake_id = "00000000-0000-0000-0000-000000000000"
    # First 5 land at the route (which 404s because inspection doesn't exist).
    for _ in range(5):
        r = await client.post(
            f"/api/v1/inspections/{fake_id}/reports/jobs", headers=admin_headers,
        )
        assert r.status_code in (404, 500), f"got {r.status_code}"

    # 6th is rejected by the limiter before the route body runs.
    r = await client.post(
        f"/api/v1/inspections/{fake_id}/reports/jobs", headers=admin_headers,
    )
    assert r.status_code == 429
    assert "Rate limit exceeded" in r.json()["detail"]
    assert r.headers.get("Retry-After") == "60"


@pytest.mark.asyncio
async def test_health_endpoint_not_rate_limited(client):
    """/health is the load-balancer probe — bursts allowed."""
    for _ in range(100):
        r = await client.get("/health")
        assert r.status_code == 200


@pytest.mark.asyncio
async def test_disabled_limiter_allows_unlimited(
    client, seeded_org, admin_headers,
):
    """When `limiter.enabled=False`, the upload limit is a no-op."""
    limiter.enabled = False
    fake_id = "00000000-0000-0000-0000-000000000000"
    for _ in range(10):  # 2x the upload limit
        r = await client.post(
            f"/api/v1/inspections/{fake_id}/reports/jobs", headers=admin_headers,
        )
        # All 10 should land at the route (404), not the limiter (429).
        assert r.status_code != 429


@pytest.mark.asyncio
async def test_rate_limit_response_does_not_emit_audit_row(
    client, seeded_org, admin_headers, db,
):
    """SlowAPIMiddleware wraps AuditMiddleware, so 429 short-circuits
    before audit can record. A rate-limited request must NOT pollute
    the audit log (otherwise an attacker could fill the log via the
    same vector they're DOSing)."""
    from sqlalchemy import func, select

    from app.db.models import AuditLog

    fake_id = "00000000-0000-0000-0000-000000000000"
    # Exhaust the upload limit.
    for _ in range(5):
        await client.post(
            f"/api/v1/inspections/{fake_id}/reports/jobs", headers=admin_headers,
        )
    # First 5 mutating attempts each wrote an audit row (404 is still 4xx
    # and gets recorded). The 6th must NOT add a row.
    before = (await db.execute(select(func.count(AuditLog.id)))).scalar_one()
    r = await client.post(
        f"/api/v1/inspections/{fake_id}/reports/jobs", headers=admin_headers,
    )
    assert r.status_code == 429
    after = (await db.execute(select(func.count(AuditLog.id)))).scalar_one()
    assert after == before, (
        f"audit log grew on a 429-rejected request "
        f"(before={before}, after={after}) — slowapi must wrap audit, not vice-versa"
    )
