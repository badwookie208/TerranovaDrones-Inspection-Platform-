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


class _Headers(dict):
    """Starlette-shaped: `get` returns the FIRST copy of a header, `getlist`
    every copy. Pass a list value to model a header sent more than once."""

    def get(self, name, default=None):
        for k, v in self.items():
            if k.lower() == name.lower():
                return v[0] if isinstance(v, list) else v
        return default

    def getlist(self, name):
        for k, v in self.items():
            if k.lower() == name.lower():
                return list(v) if isinstance(v, list) else [v]
        return []


def _req(headers: dict, client_host: str = "127.0.0.1"):
    """Synthetic Request stub with just enough surface for get_client_ip."""
    return SimpleNamespace(
        headers=_Headers(headers),
        client=SimpleNamespace(host=client_host),
    )


# Fixture addresses are REAL routable ones (93.184.216.34, 151.101.1.69):
# `ipaddress` does not call the RFC 5737 documentation ranges (203.0.113/24,
# 198.51.100/24) global, and that is exactly the rule under test, so a test
# written with the file's old 203.0.113.x convention would fail for the
# right reason. CGNAT 100.64/10 is the sentinel that separates `is_global`
# from `not is_private` on this Python: it is neither.


def test_get_client_ip_takes_the_rightmost_public_entry_not_the_caller_s_text():
    """Under the append model a caller's own header text sits to the LEFT of
    the entry the edge added; the leftmost key let every request pick its own
    bucket. Under the overwrite model the real client is first and the
    edge's hop, private, follows — skipped as not public."""
    assert get_client_ip(_req({"X-Forwarded-For": "1.2.3.4, 93.184.216.34"})) == "93.184.216.34"
    assert get_client_ip(_req({"X-Forwarded-For": "93.184.216.34, 10.0.0.1"})) == "93.184.216.34"
    assert get_client_ip(_req({"X-Forwarded-For": "9.9.9.9, 93.184.216.34, 10.0.0.1"})) == "93.184.216.34"
    assert get_client_ip(_req({"X-Forwarded-For": "93.184.216.34, 172.16.4.4, 100.64.0.9"})) == "93.184.216.34"


def test_get_client_ip_strips_whitespace():
    ip = get_client_ip(_req({"X-Forwarded-For": "  1.2.3.4 ,  93.184.216.34  "}))
    assert ip == "93.184.216.34"


def test_get_client_ip_single_xff_entry():
    ip = get_client_ip(_req({"X-Forwarded-For": "93.184.216.34"}))
    assert ip == "93.184.216.34"


def test_get_client_ip_all_private_entries_use_the_rightmost():
    """An internal caller (the worker on Render's private network) is keyed
    by its own address rather than the peer, so internal traffic still has a
    per-caller bucket."""
    assert get_client_ip(_req({"X-Forwarded-For": "10.1.1.1, 10.0.0.1"})) == "10.0.0.1"


@pytest.mark.parametrize("not_public", [
    "10.0.0.1",            # RFC 1918
    "172.16.4.4",          # RFC 1918
    "192.168.1.10",        # RFC 1918
    "100.64.0.9",          # carrier-grade NAT (the is_global / not is_private sentinel)
    "169.254.10.10",       # link-local
    "127.0.0.1",           # loopback
    "240.0.0.1",           # reserved
    "224.0.0.1",           # multicast (is_global on this Python; excluded explicitly)
    "203.0.113.5",         # RFC 5737 TEST-NET-3: documentation, never a caller
    "198.51.100.7",        # RFC 5737 TEST-NET-2
    "fd00::1",             # IPv6 unique local
    "fe80::1",             # IPv6 link-local
    "::1",                 # IPv6 loopback
])
def test_each_non_public_class_is_passed_over_for_the_public_entry_to_its_left(not_public):
    from app.middleware.rate_limit import pick_client_ip

    assert pick_client_ip(f"93.184.216.34, {not_public}", "10.9.9.9") == "93.184.216.34"


def test_documentation_range_is_not_a_public_key():
    """RFC 5737 TEST-NET addresses are not global per `ipaddress`; a header
    holding only one of them falls through to the rightmost-of-any-kind
    rule, never to a special case admitting it."""
    from app.middleware.rate_limit import pick_client_ip

    assert pick_client_ip("203.0.113.5, 10.0.0.1", "127.0.0.1") == "10.0.0.1"


def test_get_client_ip_keys_on_an_unparsable_rightmost_entry_not_the_text_to_its_left():
    """Round 1 skipped an unparsable entry; the security review showed that
    walks past the edge's own entry into caller-typed text. The entry is
    now the key itself (one shared, visible bucket) and the public address
    to its left is never reached."""
    assert get_client_ip(_req({"X-Forwarded-For": "93.184.216.34, not-an-ip"})) == "not-an-ip"
    assert get_client_ip(_req({"X-Forwarded-For": "unknown"}, client_host="192.168.1.10")) == "unknown"


def test_trusted_proxies_are_a_set_of_addresses_not_a_count():
    """An edge that appends a PUBLIC hop after the client can only be told
    apart by measurement; the measured hop is listed and skipped wherever it
    sits. A listed hop never drops the client; a wrong list keys everyone
    to the hop (visible), never to the caller's text."""
    from app.middleware.rate_limit import pick_client_ip

    hop = "151.101.1.69"
    assert pick_client_ip(f"93.184.216.34, {hop}", "10.9.9.9", trusted_proxies=hop) == "93.184.216.34"
    assert pick_client_ip("93.184.216.34", "10.9.9.9", trusted_proxies=hop) == "93.184.216.34"
    assert pick_client_ip(f"1.2.3.4, 93.184.216.34, {hop}", "10.9.9.9", trusted_proxies=hop) == "93.184.216.34"
    assert pick_client_ip(f"93.184.216.34, {hop}, 10.0.0.1", "10.9.9.9", trusted_proxies=hop) == "93.184.216.34"
    assert pick_client_ip(None, "10.9.9.9", trusted_proxies=hop) == "10.9.9.9"
    # A CIDR, and a list; an unparsable entry in the setting is ignored.
    assert pick_client_ip("93.184.216.34, 151.101.7.7", "10.9.9.9", trusted_proxies="151.101.0.0/16") == "93.184.216.34"
    assert pick_client_ip("93.184.216.34, 151.101.7.7", "10.9.9.9", trusted_proxies="garbage, 151.101.0.0/16") == "93.184.216.34"
    # The wrong-set failure is a shared bucket on the hop, not caller choice:
    # under append-only with NO edge hop, a listed address that the caller
    # happens to send is skipped — and the edge's appended real client is
    # still rightmost, so the caller still cannot choose.
    assert pick_client_ip(f"{hop}, 93.184.216.34", "10.9.9.9", trusted_proxies=hop) == "93.184.216.34"


def test_an_edge_that_writes_ip_port_or_bracketed_v6_still_keys_on_the_client():
    """Proxies write a client as ip:port, [v6] or [v6]:port. Read as "not an
    address" these were skipped, and the walk fell through to the caller's
    own text (review 2026-10-22)."""
    from app.middleware.rate_limit import pick_client_ip

    assert pick_client_ip("9.9.9.9, 93.184.216.34:443", "p") == "93.184.216.34"
    assert pick_client_ip("9.9.9.9, [2606:4700::1111]", "p") == "2606:4700::1111"
    assert pick_client_ip("9.9.9.9, [2606:4700::1111]:443", "p") == "2606:4700::1111"
    assert pick_client_ip("9.9.9.9, ::ffff:93.184.216.34", "p") == "::ffff:93.184.216.34"
    assert pick_client_ip("9.9.9.9, 2606:4700::1111", "p") == "2606:4700::1111"


def test_an_entry_that_names_no_address_stops_the_walk():
    """Skipping it would walk into caller-typed text; keying on it gives at
    worst one shared, visible bucket."""
    from app.middleware.rate_limit import pick_client_ip

    assert pick_client_ip("9.9.9.9, unknown", "p") == "unknown"
    assert pick_client_ip("9.9.9.9, [2001:db8::1", "p") == "[2001:db8::1"
    assert pick_client_ip("93.184.216.34, 10.0.0.1, unknown", "p") == "unknown"


def test_a_header_sent_twice_is_read_whole_in_order():
    """`headers.get` returns only the first copy; a caller sending the header
    twice would have keyed on its own first copy whatever the edge appended
    to the last. Every copy is joined with ", ", so the edge's entry stays
    rightmost."""
    assert get_client_ip(_req({"X-Forwarded-For": ["9.9.9.9", "8.8.8.8, 93.184.216.34"]})) == "93.184.216.34"
    assert get_client_ip(_req({"X-Forwarded-For": ["9.9.9.9", ""]})) == "9.9.9.9"


def test_get_client_ip_reads_the_trusted_list_from_settings(monkeypatch):
    from types import SimpleNamespace as _NS

    from app.middleware import rate_limit as rl

    monkeypatch.setattr(rl, "get_settings", lambda: _NS(rate_limit_trusted_proxies="151.101.1.69"))
    # Three entries, so neither LEFTMOST nor an empty list would also satisfy it.
    assert get_client_ip(_req({"X-Forwarded-For": "1.2.3.4, 93.184.216.34, 151.101.1.69"})) == "93.184.216.34"


def test_the_probe_reports_the_key_under_the_same_trusted_list_the_limiter_uses(monkeypatch):
    """The probe is the operator's only instrument for setting the list; it
    must not report a key the limiter does not use."""
    from types import SimpleNamespace as _NS

    from app.middleware import rate_limit as rl

    monkeypatch.setattr(rl, "get_settings", lambda: _NS(rate_limit_trusted_proxies="151.101.1.69"))
    report = rl.client_ip_report(_req({"X-Forwarded-For": ["1.2.3.4", "93.184.216.34, 151.101.1.69"]},
                                      client_host="10.9.9.9"))
    assert report == {
        "x_forwarded_for_headers": ["1.2.3.4", "93.184.216.34, 151.101.1.69"],
        "x_forwarded_for": "1.2.3.4, 93.184.216.34, 151.101.1.69",
        "peer": "10.9.9.9",
        "trusted_proxies": "151.101.1.69",
        "rate_limit_key": "93.184.216.34",
    }


def test_get_client_ip_falls_back_to_remote_address_when_no_xff():
    """Local dev / direct connection / tests — no proxy header."""
    ip = get_client_ip(_req({}, client_host="192.168.1.10"))
    assert ip == "192.168.1.10"


def test_get_client_ip_falls_back_when_xff_header_blank():
    """Defensive: an XFF header set to empty string shouldn't break."""
    ip = get_client_ip(_req({"X-Forwarded-For": ""}, client_host="192.168.1.10"))
    assert ip == "192.168.1.10"


def test_get_client_ip_blank_entries_are_ignored():
    """Defensive: '  , 10.0.0.1' has one real entry; '' is never a key."""
    ip = get_client_ip(
        _req({"X-Forwarded-For": "  , 10.0.0.1"}, client_host="192.168.1.10")
    )
    assert ip == "10.0.0.1"


@pytest.mark.asyncio
async def test_ops_client_ip_probe_is_staff_only_and_reports_what_the_limiter_sees(
    client, seeded_org, admin_headers, viewer_headers, staff_headers
):
    """The probe that settles Render's header model: raw header, peer and
    the key, to staff only (the peer is internal topology and the echo
    would be a free oracle for anyone probing the limiter)."""
    h = {"X-Forwarded-For": "1.2.3.4, 93.184.216.34, 10.0.0.1"}
    assert (await client.get("/api/v1/ops/client-ip", headers=h)).status_code == 401
    assert (await client.get("/api/v1/ops/client-ip", headers={**viewer_headers, **h})).status_code == 403
    assert (await client.get("/api/v1/ops/client-ip", headers={**admin_headers, **h})).status_code == 403
    r = await client.get("/api/v1/ops/client-ip", headers={**staff_headers, **h})
    assert r.status_code == 200
    body = r.json()
    assert body["x_forwarded_for"] == "1.2.3.4, 93.184.216.34, 10.0.0.1"
    assert body["x_forwarded_for_headers"] == ["1.2.3.4, 93.184.216.34, 10.0.0.1"]
    assert body["rate_limit_key"] == "93.184.216.34"
    assert body["trusted_proxies"] == ""
    assert body["peer"] == "127.0.0.1"                       # httpx's ASGI transport peer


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
