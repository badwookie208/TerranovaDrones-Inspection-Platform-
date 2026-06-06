from __future__ import annotations

"""Tests for the cmms webhook delivery channel.

Covers:
* :func:`build_tir_payload` — envelope shape + version + cluster-primary
  de-dup + missing-field tolerance.
* :func:`compute_hmac_signature` — known-vector + empty-secret sentinel
  + body-sensitive (mutating one byte changes the digest).
* :func:`make_idempotency_key` — deterministic from short_id + ts.
* :func:`post_to_webhook` — success (2xx), 5xx, timeout, URL error
  (all via urlopen monkeypatching, no network).
* End-to-end ship() integration emits ``deliverable.egressed`` with
  ``channel="api_webhook"`` (the DLP-framework enum mapping for the
  cmms_webhook ship channel).

No network IO. No new dependencies.
"""

import hashlib
import hmac
import json
import textwrap
import urllib.error
from pathlib import Path

import pytest

from tnv.delivery.cmms import (
    TIR_SCHEMA_NAME,
    TIR_SCHEMA_VERSION,
    WebhookResult,
    build_tir_payload,
    compute_hmac_signature,
    make_idempotency_key,
    post_to_webhook,
)


# ---------------------------------------------------------------------------
# build_tir_payload
# ---------------------------------------------------------------------------


def _site_cfg() -> dict:
    return {
        "site": {
            "short_id": "acme-2026-06-15",
            "location_id": "TX-MIDLAND-04",
            "name": "Acme West Texas Solar 4",
            "capacity_mw": 75.0,
            "location": "Midland, TX",
        },
        "customer": {"slug": "acme"},
    }


def _summary() -> dict:
    return {
        "anomaly_count": 12,
        "high_severity_count": 4,
        "affected_kw": 16.9,
        "p1_recoverable_annual_usd": 1288.0,
        "annual_revenue_loss_usd": 2400.0,
    }


def _anomalies() -> list[dict]:
    return [
        # Primary of a 2-anomaly cluster — kept.
        {
            "id": "A-001", "class_slug": "string_outage",
            "class_name": "String outage", "severity": "High",
            "priority": "P0", "lat": 32.105498, "lon": -102.589123,
            "kw_affected": 12.3, "annual_loss_usd": 524.0,
            "recommended_action": "Replace fuse",
            "address": "INV-03 / STR-12",
            "cluster_id": "A-001", "cluster_size": 2,
            "delta_t_c": 18.5,
        },
        # Cluster member (cluster_id != id) — filtered out.
        {
            "id": "A-002", "class_slug": "string_outage",
            "severity": "High", "priority": "P0",
            "lat": 32.105511, "lon": -102.589140,
            "cluster_id": "A-001", "cluster_size": 2,
        },
        # Singleton (no cluster_id) — kept.
        {
            "id": "A-003", "class_slug": "hotspot",
            "class_name": "Hotspot", "severity": "Medium",
            "priority": "P2", "lat": 32.106000, "lon": -102.590000,
            "kw_affected": 0.4, "annual_loss_usd": 17.0,
            "prior_run_match": {"prior_short_id": "acme-2025-06-15"},
        },
    ]


def test_build_tir_payload_envelope_shape() -> None:
    payload = build_tir_payload(
        _site_cfg(), _summary(), _anomalies(),
        idempotency_key="acme-2026-06-15-1717686000",
        shipped_at_utc="2026-06-06T20:00:00Z",
    )

    assert payload["schema"] == TIR_SCHEMA_NAME
    assert payload["schema_version"] == TIR_SCHEMA_VERSION
    assert payload["idempotency_key"] == "acme-2026-06-15-1717686000"
    assert payload["shipped_at_utc"] == "2026-06-06T20:00:00Z"

    site = payload["site"]
    assert site["short_id"] == "acme-2026-06-15"
    assert site["location_id"] == "TX-MIDLAND-04"
    assert site["capacity_mw"] == 75.0
    assert site["customer_slug"] == "acme"

    summary = payload["summary"]
    assert summary["anomaly_count"] == 12
    assert summary["high_severity_count"] == 4
    assert summary["affected_kw"] == 16.9
    assert summary["p1_recoverable_annual_usd"] == 1288.0
    assert summary["annual_revenue_loss_usd"] == 2400.0


def test_build_tir_payload_dedups_by_cluster() -> None:
    payload = build_tir_payload(
        _site_cfg(), _summary(), _anomalies(),
        idempotency_key="k",
        shipped_at_utc="2026-06-06T20:00:00Z",
    )
    # 3 anomalies in → 2 findings out (A-002 filtered as cluster member).
    findings = payload["findings"]
    assert [f["id"] for f in findings] == ["A-001", "A-003"]
    # Primary keeps cluster_size, qr_geo_uri, is_repeat fields.
    a001 = findings[0]
    assert a001["cluster_size"] == 2
    assert a001["is_repeat"] is False
    assert a001["prior_inspection_short_id"] is None
    assert a001["qr_geo_uri"].startswith("geo:32.105498,-102.589123")

    a003 = findings[1]
    assert a003["cluster_size"] == 1  # singleton default
    assert a003["is_repeat"] is True
    assert a003["prior_inspection_short_id"] == "acme-2025-06-15"


def test_build_tir_payload_tolerates_missing_fields() -> None:
    # All inputs empty — envelope still builds with zero/None defaults.
    payload = build_tir_payload(
        {}, {}, [],
        idempotency_key="k",
        shipped_at_utc="2026-06-06T20:00:00Z",
    )
    assert payload["schema"] == TIR_SCHEMA_NAME
    assert payload["site"]["short_id"] == ""
    assert payload["site"]["capacity_mw"] is None
    assert payload["summary"]["anomaly_count"] == 0
    assert payload["findings"] == []


def test_build_tir_payload_skips_non_dict_anomalies() -> None:
    payload = build_tir_payload(
        _site_cfg(), _summary(),
        ["not a dict", None, {"id": "A-001"}],
        idempotency_key="k",
        shipped_at_utc="2026-06-06T20:00:00Z",
    )
    assert [f["id"] for f in payload["findings"]] == ["A-001"]


# ---------------------------------------------------------------------------
# compute_hmac_signature
# ---------------------------------------------------------------------------


def test_compute_hmac_signature_known_vector() -> None:
    body = b'{"hello":"world"}'
    secret = "shh-its-a-secret"
    expected_hex = hmac.new(
        secret.encode("utf-8"), body, hashlib.sha256
    ).hexdigest()
    assert compute_hmac_signature(body, secret) == f"sha256={expected_hex}"


def test_compute_hmac_signature_empty_secret_returns_sentinel() -> None:
    # Empty secret → "sha256=" so the operator sees a missing-secret
    # misconfiguration explicitly (no silent unsigned send).
    assert compute_hmac_signature(b"body", "") == "sha256="


def test_compute_hmac_signature_changes_with_body() -> None:
    secret = "s"
    a = compute_hmac_signature(b'{"a":1}', secret)
    b = compute_hmac_signature(b'{"a":2}', secret)
    assert a != b


# ---------------------------------------------------------------------------
# make_idempotency_key
# ---------------------------------------------------------------------------


def test_make_idempotency_key_format() -> None:
    key = make_idempotency_key("acme-2026-06-15", "2026-06-06T20:00:00Z")
    assert key.startswith("acme-2026-06-15-")
    # The suffix is a positive integer unix timestamp.
    unix_part = key.rsplit("-", 1)[-1]
    assert unix_part.isdigit()
    assert int(unix_part) > 0


def test_make_idempotency_key_invalid_ts_falls_back_to_now() -> None:
    key = make_idempotency_key("acme", "not-a-timestamp")
    assert key.startswith("acme-")
    assert key.rsplit("-", 1)[-1].isdigit()


# ---------------------------------------------------------------------------
# post_to_webhook
# ---------------------------------------------------------------------------


class _FakeResponse:
    """Stand-in for urllib's HTTPResponse context manager."""

    def __init__(self, status: int, body: bytes = b"") -> None:
        self.status = status
        self._body = body

    def __enter__(self):  # noqa: D401
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            return self._body
        return self._body[:n]


def _capture_request(captured: dict):
    def _urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["headers"] = dict(req.header_items())
        captured["body"] = req.data
        captured["timeout"] = timeout
        captured["method"] = req.get_method()
        return _FakeResponse(202, b'{"ok":true}')
    return _urlopen


def test_post_to_webhook_success_sets_headers(monkeypatch) -> None:
    captured: dict = {}
    monkeypatch.setattr(
        "tnv.delivery.cmms.urllib.request.urlopen",
        _capture_request(captured),
    )
    payload = {"schema": TIR_SCHEMA_NAME, "k": "v"}
    result = post_to_webhook(
        "https://cmms.example/hooks/intake",
        payload,
        secret="shh",
        idempotency_key="acme-2026-06-15-123",
    )
    assert result.success is True
    assert result.status_code == 202
    assert result.body_excerpt == '{"ok":true}'
    assert result.idempotency_key == "acme-2026-06-15-123"
    assert result.url == "https://cmms.example/hooks/intake"

    # Headers (urllib lowercases the header keys on header_items()).
    hdrs = {k.lower(): v for k, v in captured["headers"].items()}
    assert hdrs["content-type"] == "application/json"
    assert hdrs["user-agent"] == "tnv-delivery-cmms/1"
    assert hdrs["x-terranova-signature"].startswith("sha256=")
    assert hdrs["idempotency-key"] == "acme-2026-06-15-123"

    # Signature covers the exact wire body.
    expected = compute_hmac_signature(captured["body"], "shh")
    assert hdrs["x-terranova-signature"] == expected

    # Body is canonical JSON (sort_keys=True).
    assert captured["body"] == json.dumps(payload, sort_keys=True).encode("utf-8")
    assert captured["method"] == "POST"


def test_post_to_webhook_5xx_marks_failure(monkeypatch) -> None:
    import io

    def _urlopen(req, timeout=None):
        raise urllib.error.HTTPError(
            req.full_url, 503, "Service Unavailable",
            hdrs={}, fp=io.BytesIO(b"{\"error\":\"queue full\"}"),
        )

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)
    result = post_to_webhook(
        "https://cmms.example/hooks/intake",
        {"k": "v"}, secret="s",
    )
    assert result.success is False
    assert result.status_code == 503
    assert "queue full" in result.body_excerpt
    assert "HTTP 503" in result.error


def test_post_to_webhook_url_error(monkeypatch) -> None:
    def _urlopen(req, timeout=None):
        raise urllib.error.URLError("name resolution failed")

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)
    result = post_to_webhook(
        "https://nope.invalid/hooks", {"k": "v"}, secret="s",
    )
    assert result.success is False
    assert result.status_code is None
    assert "URL error" in result.error


def test_post_to_webhook_timeout(monkeypatch) -> None:
    def _urlopen(req, timeout=None):
        raise TimeoutError("read timed out")

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)
    result = post_to_webhook(
        "https://slow.example/hooks", {"k": "v"}, secret="s",
        timeout_seconds=0.01,
    )
    assert result.success is False
    assert "transport error" in result.error


def test_post_to_webhook_extra_headers_merge(monkeypatch) -> None:
    captured: dict = {}
    monkeypatch.setattr(
        "tnv.delivery.cmms.urllib.request.urlopen",
        _capture_request(captured),
    )
    post_to_webhook(
        "https://cmms.example/hooks/intake",
        {"k": "v"}, secret="s",
        extra_headers={"X-Tenant-Id": "acme", "X-Api-Version": "2026-06-01"},
    )
    hdrs = {k.lower(): v for k, v in captured["headers"].items()}
    assert hdrs["x-tenant-id"] == "acme"
    assert hdrs["x-api-version"] == "2026-06-01"


# ---------------------------------------------------------------------------
# ship() integration (end-to-end)
# ---------------------------------------------------------------------------


def _write(path: Path, contents: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(contents).lstrip(), encoding="utf-8")


@pytest.fixture
def site_for_webhook(tmp_path: Path) -> Path:
    site = tmp_path / "sites" / "acme-2026-06-15"
    deliv = site / "deliverable"
    deliv.mkdir(parents=True)
    (deliv / "acme-2026-06-15-customer-portal.html").write_text("<html>x</html>", encoding="utf-8")
    (deliv / "acme-2026-06-15-inspection-report.pdf").write_bytes(b"%PDF fake")
    _write(
        site / "site.toml",
        """
        [identity]
        vertical = "solar"

        [site]
        short_id = "acme-2026-06-15"
        capacity_mw = 75.0

        [customer]
        slug = "acme"

        [flight]
        date = "2026-06-15"
        """,
    )
    analysis = site / "analysis"
    analysis.mkdir()
    (analysis / "summary.json").write_text(
        json.dumps(_summary()), encoding="utf-8",
    )
    (analysis / "anomalies.json").write_text(
        json.dumps(_anomalies()), encoding="utf-8",
    )
    return site


@pytest.fixture
def customer_with_webhook(tmp_path: Path) -> Path:
    cust = tmp_path / "customers" / "acme-cmms"
    _write(
        cust / "customer.toml",
        """
        [identity]
        slug = "acme-cmms"

        [contacts.primary]
        email = "ops@acme.example"

        [delivery]
        method = "cmms-webhook"

        [delivery.cmms_webhook]
        url = "https://cmms.example/hooks/intake"
        secret = "shh-its-a-secret"
        timeout_seconds = 5
        """,
    )
    return cust


def test_ship_cmms_webhook_end_to_end(
    site_for_webhook, customer_with_webhook, monkeypatch,
) -> None:
    captured: dict = {}

    def _urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["headers"] = dict(req.header_items())
        captured["body"] = req.data
        captured["timeout"] = timeout
        return _FakeResponse(200, b'{"work_order_id":"WO-12345"}')

    monkeypatch.setattr(
        "tnv.delivery.cmms.urllib.request.urlopen", _urlopen,
    )

    from tnv.delivery.ship import ship
    result = ship(
        site_for_webhook,
        customer_with_webhook,
        channel="cmms_webhook",
        pre_flight_checklist_completed=True,
    )

    assert result.channel == "cmms_webhook"
    assert result.upload is None
    assert result.email is None
    assert result.webhook is not None
    assert result.webhook.success is True
    assert result.webhook.status_code == 200
    assert "WO-12345" in result.webhook.body_excerpt
    assert result.webhook.idempotency_key.startswith("acme-2026-06-15-")

    # The POST hit the configured URL with the configured timeout.
    assert captured["url"] == "https://cmms.example/hooks/intake"
    assert captured["timeout"] == 5.0

    # The POST body parses as the TIR envelope.
    posted = json.loads(captured["body"].decode("utf-8"))
    assert posted["schema"] == TIR_SCHEMA_NAME
    assert posted["site"]["short_id"] == "acme-2026-06-15"
    assert posted["site"]["customer_slug"] == "acme"
    assert posted["summary"]["anomaly_count"] == 12
    assert [f["id"] for f in posted["findings"]] == ["A-001", "A-003"]

    # Audit log records the egress with channel="api_webhook".
    audit_path = site_for_webhook / "analysis" / "audit_log.jsonl"
    assert audit_path.is_file()
    events = [json.loads(line) for line in audit_path.read_text("utf-8").splitlines()]
    assert len(events) == 1
    event = events[0]
    assert event["event_type"] == "deliverable.egressed"
    assert event["tenant_id"] == "acme"
    details = event["details"]
    assert details["channel"] == "api_webhook"
    assert details["recipient_id"] == "https://cmms.example/hooks/intake"
    assert details["webhook_status_code"] == 200
    assert details["webhook_idempotency_key"].startswith("acme-2026-06-15-")


def test_ship_cmms_webhook_raises_on_5xx(
    site_for_webhook, customer_with_webhook, monkeypatch,
) -> None:
    import io

    def _urlopen(req, timeout=None):
        raise urllib.error.HTTPError(
            req.full_url, 503, "Service Unavailable",
            hdrs={}, fp=io.BytesIO(b"queue full"),
        )

    monkeypatch.setattr(
        "tnv.delivery.cmms.urllib.request.urlopen", _urlopen,
    )

    from tnv.delivery.ship import ship
    with pytest.raises(RuntimeError, match="cmms_webhook POST"):
        ship(
            site_for_webhook,
            customer_with_webhook,
            channel="cmms_webhook",
            pre_flight_checklist_completed=True,
        )


def test_ship_cmms_webhook_requires_url(
    site_for_webhook, tmp_path,
) -> None:
    cust = tmp_path / "customers" / "acme-noweb"
    _write(
        cust / "customer.toml",
        """
        [identity]
        slug = "acme-noweb"

        [delivery]
        method = "cmms-webhook"

        [delivery.cmms_webhook]
        secret = "s"
        """,
    )
    from tnv.delivery.ship import ship
    with pytest.raises(ValueError, match=r"\[delivery\.cmms_webhook\]\.url"):
        ship(
            site_for_webhook, cust,
            channel="cmms_webhook",
            pre_flight_checklist_completed=True,
        )
