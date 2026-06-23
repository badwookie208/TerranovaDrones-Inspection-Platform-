"""Per-IP rate limit tests (Tier-S3 pilot-readiness).

These tests flip slowapi between enabled/disabled at runtime via the
shared Limiter instance. The conftest's per-test `clean_tables` fixture
truncates between tests, but slowapi's in-memory counter persists in
the Limiter instance across tests — `_storage.reset()` between tests
keeps the counts deterministic.
"""
from __future__ import annotations

import pytest

from app.middleware.rate_limit import limiter


@pytest.fixture(autouse=True)
def _reset_limiter_storage():
    """Clear slowapi's in-memory counters between tests; flip limiter on."""
    limiter.reset()
    limiter.enabled = True
    yield
    limiter.enabled = True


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
    """6th report-generation POST in the same minute is rejected with 429.

    Uses the report endpoint because it's decorated with @limiter.limit(
    upload_limit). The actual render is patched out via the fact that
    the inspection doesn't exist -> 404, which counts against the limit
    as well (rate-limiting happens BEFORE the route body runs)."""
    fake_id = "00000000-0000-0000-0000-000000000000"
    # First 5 land at the route (which 404s because inspection doesn't exist).
    for _ in range(5):
        r = await client.post(
            f"/api/v1/inspections/{fake_id}/reports", headers=admin_headers,
        )
        assert r.status_code in (404, 500), f"got {r.status_code}"

    # 6th is rejected by the limiter before the route body runs.
    r = await client.post(
        f"/api/v1/inspections/{fake_id}/reports", headers=admin_headers,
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
            f"/api/v1/inspections/{fake_id}/reports", headers=admin_headers,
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
            f"/api/v1/inspections/{fake_id}/reports", headers=admin_headers,
        )
    # First 5 mutating attempts each wrote an audit row (404 is still 4xx
    # and gets recorded). The 6th must NOT add a row.
    before = (await db.execute(select(func.count(AuditLog.id)))).scalar_one()
    r = await client.post(
        f"/api/v1/inspections/{fake_id}/reports", headers=admin_headers,
    )
    assert r.status_code == 429
    after = (await db.execute(select(func.count(AuditLog.id)))).scalar_one()
    assert after == before, (
        f"audit log grew on a 429-rejected request "
        f"(before={before}, after={after}) — slowapi must wrap audit, not vice-versa"
    )
