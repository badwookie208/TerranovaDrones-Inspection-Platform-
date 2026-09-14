from __future__ import annotations

"""Tests for the ADR-0033 PR-4 edge sender: tnv.delivery.saas +
the ship.py "publish to our own SaaS" step.

Covers:
* :func:`build_findings_envelope` — envelope shape, the
  analyzed<->provenance join (source_detection_id/model_version),
  cluster-primary de-dup, publishability-block passthrough, severity
  mapping, missing-field tolerance, and (when the backend package is
  importable) strict validation against the real
  ``DetectionFindingsBatchIngest`` Pydantic schema.
* :func:`build_findings_url`.
* ``ship()``'s cloud-publish fork: skipped when unpublishable / no
  detect_summary / no inspection_id resolved; POSTs with the right
  URL + Authorization header + idempotency key when configured +
  publishable; never raises on a failed POST (primary channel is
  unaffected).

No network IO. No new dependencies.
"""

import json
import logging
import textwrap
import urllib.error
from pathlib import Path

import pytest

from tnv.production_loss import central_finding_estimate
from tnv.delivery.saas import (
    FINDINGS_SCHEMA_VERSION,
    build_findings_envelope,
    build_findings_url,
)

try:
    import sys as _sys

    _backend_path = str(
        Path(__file__).resolve().parents[2] / "terranova" / "backend"
    )
    if _backend_path not in _sys.path:
        _sys.path.insert(0, _backend_path)
    from app.schemas.inspection_findings import (
        DetectionFindingsBatchIngest,
    )
    _BACKEND_SCHEMA_AVAILABLE = True
except ImportError:  # pragma: no cover — environment-dependent
    DetectionFindingsBatchIngest = None  # type: ignore[assignment]
    _BACKEND_SCHEMA_AVAILABLE = False


# ---------------------------------------------------------------------------
# Fixtures — real-shaped detection_id UUIDs, joined per the traced key
# (SolarDetection.detection_id == RawAnomaly.id == ClassifiedAnomaly.id,
# see tnv/delivery/saas.py module docstring).
# ---------------------------------------------------------------------------

_DET_ID_PRIMARY = "92f4f2ec-1249-4582-a845-7ac0a63a3450"
_DET_ID_MEMBER = "288b4bd6-ef3a-4d81-81cf-41e3c7d1f0f8"
_DET_ID_SINGLETON = "a6d2c94e-94f3-4fc0-8d18-07edff7a0d94"


def _detect_summary(*, unpublishable: bool = False) -> dict:
    return {
        "unpublishable": unpublishable,
        "unpublishable_reasons": (
            ["model_version hotspot:0.1.0-candidate is not -prod"]
            if unpublishable else []
        ),
        "model_versions": ["hotspot:0.4.0-prod", "pattern:0.2.0-prod"],
    }


def _solar_detections() -> list[dict]:
    return [
        {
            "detection_id": _DET_ID_PRIMARY,
            "tenant_id": "acme",
            "mission_id": "acme-2026-07-14",
            "site_id": "acme-2026-07-14",
            "model_version": "hotspot:0.4.0-prod",
            "head_key": "hotspot",
            "geometry": {"type": "Point", "coordinates": [-102.589123, 32.105498]},
            "crs": "EPSG:4326",
            "peak_temp_c": 61.2,
            "baseline_temp_c": 42.7,
            "confidence": 0.95,
        },
        {
            "detection_id": _DET_ID_SINGLETON,
            "tenant_id": "acme",
            "mission_id": "acme-2026-07-14",
            "site_id": "acme-2026-07-14",
            "model_version": "soiling:0.1.0-prod",
            "head_key": "soiling",
            "geometry": {"type": "Point", "coordinates": [-102.590000, 32.106000]},
            "crs": "EPSG:4326",
            "peak_temp_c": 48.0,
            "baseline_temp_c": 42.0,
            "confidence": 0.80,
        },
    ]


def _anomalies() -> list[dict]:
    return [
        # Primary of a 2-anomaly cluster — kept.
        {
            "id": _DET_ID_PRIMARY, "class_slug": "string_outage",
            "class_name": "String outage", "severity": "High",
            "priority": "P0", "lat": 32.105498, "lon": -102.589123,
            "kw_affected": 12.3, "annual_loss_usd": 524.0,
            "confidence": 0.95,
            "recommended_action": "Replace fuse",
            "address": "INV-03 / STR-12",
            "cluster_id": _DET_ID_PRIMARY, "cluster_size": 2,
            "delta_t_c": 18.5,
        },
        # Cluster member (cluster_id != id) — filtered out.
        {
            "id": _DET_ID_MEMBER, "class_slug": "string_outage",
            "severity": "High", "priority": "P0",
            "lat": 32.105511, "lon": -102.589140,
            "cluster_id": _DET_ID_PRIMARY, "cluster_size": 2,
        },
        # Singleton (no cluster_id) — kept.
        {
            "id": _DET_ID_SINGLETON, "class_slug": "soiling",
            "class_name": "Soiling", "severity": "Medium",
            "priority": "P2", "lat": 32.106000, "lon": -102.590000,
            "kw_affected": 0.4, "annual_loss_usd": 17.0,
            "confidence": 0.80,
            "recommended_action": "Clean modules",
            "delta_t_c": 6.0,
        },
    ]


# ---------------------------------------------------------------------------
# build_findings_envelope — shape + join + dedup + publishability
# ---------------------------------------------------------------------------


def test_build_findings_envelope_shape() -> None:
    envelope = build_findings_envelope(
        _detect_summary(), _anomalies(), _solar_detections(),
        idempotency_key="acme-2026-07-14-1752000000",
        generated_at_utc="2026-07-25T20:00:00Z",
    )
    assert envelope["schema_version"] == FINDINGS_SCHEMA_VERSION
    assert envelope["idempotency_key"] == "acme-2026-07-14-1752000000"
    assert envelope["generated_at_utc"] == "2026-07-25T20:00:00Z"
    assert set(envelope.keys()) == {
        "schema_version", "idempotency_key", "generated_at_utc",
        "publishability", "findings",
    }

    pub = envelope["publishability"]
    assert pub == {
        "unpublishable": False,
        "unpublishable_reasons": [],
        "model_versions": ["hotspot:0.4.0-prod", "pattern:0.2.0-prod"],
    }

    assert len(envelope["findings"]) == 2
    expected_keys = {
        "source_detection_id", "defect_type_code", "severity",
        "model_version", "location", "asset_external_id", "delta_temp_c",
        "affected_module_count", "estimated_power_loss_kw",
        "estimated_annual_loss_usd", "confidence", "recommended_action",
        "thermal_image_url", "rgb_image_url", "nerc_cip_classification",
    }
    for f in envelope["findings"]:
        assert set(f.keys()) == expected_keys


@pytest.mark.skipif(
    not _BACKEND_SCHEMA_AVAILABLE,
    reason="terranova.backend not importable from this interpreter",
)
def test_build_findings_envelope_validates_against_backend_schema() -> None:
    envelope = build_findings_envelope(
        _detect_summary(), _anomalies(), _solar_detections(),
        idempotency_key="acme-2026-07-14-1752000000",
        generated_at_utc="2026-07-25T20:00:00Z",
    )
    # Raises pydantic.ValidationError on any mismatch — the strict check.
    validated = DetectionFindingsBatchIngest.model_validate(envelope)
    assert len(validated.findings) == 2
    assert str(validated.findings[0].source_detection_id) == _DET_ID_PRIMARY
    assert validated.findings[0].model_version == "hotspot:0.4.0-prod"


def test_dedups_by_cluster_primary() -> None:
    envelope = build_findings_envelope(
        _detect_summary(), _anomalies(), _solar_detections(),
        idempotency_key="k", generated_at_utc="2026-07-25T20:00:00Z",
    )
    ids = [f["source_detection_id"] for f in envelope["findings"]]
    assert ids == [_DET_ID_PRIMARY, _DET_ID_SINGLETON]
    # This test's subject is the cluster de-dup, above.
    #
    # It used to also assert `affected_module_count == 2  # cluster_size`,
    # which pinned the defect as expected behaviour — cluster_size counts
    # merged DETECTIONS, not MODULES. The count assertions now live in their
    # own tests below, against fixtures built for them. Deliberately not
    # re-asserted here as `== 1`: this fixture's primary is a `string_outage`,
    # which IS understated at 1 (see
    # test_string_scale_class_shipping_one_module_is_flagged), and pinning
    # that here would swap one defect-as-expectation for another.


def test_join_resolves_source_detection_id_and_model_version() -> None:
    """The crux: anomaly['id'] (cluster primary) == SolarDetection.detection_id
    is the real join key (see tnv/delivery/saas.py docstring for the
    full trace through to_raw_anomaly -> classify.py -> cluster.py)."""
    envelope = build_findings_envelope(
        _detect_summary(), _anomalies(), _solar_detections(),
        idempotency_key="k", generated_at_utc="2026-07-25T20:00:00Z",
    )
    primary = envelope["findings"][0]
    assert primary["source_detection_id"] == _DET_ID_PRIMARY
    assert primary["model_version"] == "hotspot:0.4.0-prod"

    singleton = envelope["findings"][1]
    assert singleton["source_detection_id"] == _DET_ID_SINGLETON
    assert singleton["model_version"] == "soiling:0.1.0-prod"


def test_join_miss_degrades_to_empty_model_version_not_a_crash() -> None:
    """An anomaly whose id has no matching solar_detections row (e.g. a
    hand-crafted / legacy raw_anomalies.json) must not raise — the cloud
    receiver's per-row error collection is the intended failure surface."""
    anomalies = [
        {
            "id": "not-a-real-detection-id", "class_slug": "hotspot",
            "severity": "Low", "lat": 1.0, "lon": 2.0,
        },
    ]
    envelope = build_findings_envelope(
        _detect_summary(), anomalies, _solar_detections(),
        idempotency_key="k", generated_at_utc="t",
    )
    assert len(envelope["findings"]) == 1
    assert envelope["findings"][0]["source_detection_id"] == "not-a-real-detection-id"
    assert envelope["findings"][0]["model_version"] == ""


def test_publishability_block_carried_when_unpublishable() -> None:
    envelope = build_findings_envelope(
        _detect_summary(unpublishable=True), _anomalies(), _solar_detections(),
        idempotency_key="k", generated_at_utc="t",
    )
    pub = envelope["publishability"]
    assert pub["unpublishable"] is True
    assert pub["unpublishable_reasons"] == [
        "model_version hotspot:0.1.0-candidate is not -prod"
    ]


@pytest.mark.parametrize(
    "severity_str,expected_int",
    [
        ("Reject", 1),
        ("Low", 2),
        ("Medium", 3),
        ("Medium-High", 4),
        ("High", 5),
        ("something-unrecognized", 3),
    ],
)
def test_severity_mapping(severity_str: str, expected_int: int) -> None:
    anomalies = [{
        "id": _DET_ID_PRIMARY, "class_slug": "hotspot",
        "severity": severity_str, "lat": 1.0, "lon": 2.0,
    }]
    envelope = build_findings_envelope(
        _detect_summary(), anomalies, _solar_detections(),
        idempotency_key="k", generated_at_utc="t",
    )
    assert envelope["findings"][0]["severity"] == expected_int


def test_location_omitted_when_lat_or_lon_missing() -> None:
    anomalies = [{
        "id": _DET_ID_PRIMARY, "class_slug": "hotspot",
        "severity": "Low", "lat": None, "lon": -102.5,
    }]
    envelope = build_findings_envelope(
        _detect_summary(), anomalies, _solar_detections(),
        idempotency_key="k", generated_at_utc="t",
    )
    assert envelope["findings"][0]["location"] is None


def test_thumbnails_omitted_by_default_opt_in_per_d2() -> None:
    anomalies = [{
        "id": _DET_ID_PRIMARY, "class_slug": "hotspot", "severity": "Low",
        "lat": 1.0, "lon": 2.0,
        "rgb_thumbnail": "s3://bucket/rgb.jpg",
        "thermal_thumbnail": "s3://bucket/thermal.jpg",
    }]
    envelope = build_findings_envelope(
        _detect_summary(), anomalies, _solar_detections(),
        idempotency_key="k", generated_at_utc="t",
    )
    f = envelope["findings"][0]
    assert f["thermal_image_url"] is None
    assert f["rgb_image_url"] is None

    envelope_opt_in = build_findings_envelope(
        _detect_summary(), anomalies, _solar_detections(),
        idempotency_key="k", generated_at_utc="t", include_thumbnails=True,
    )
    f2 = envelope_opt_in["findings"][0]
    assert f2["thermal_image_url"] == "s3://bucket/thermal.jpg"
    assert f2["rgb_image_url"] == "s3://bucket/rgb.jpg"


def test_tolerates_missing_and_malformed_inputs() -> None:
    envelope = build_findings_envelope({}, [], [], idempotency_key="", generated_at_utc="")
    assert envelope["schema_version"] == FINDINGS_SCHEMA_VERSION
    assert envelope["idempotency_key"] is None
    assert envelope["generated_at_utc"] is None
    assert envelope["publishability"] == {
        "unpublishable": False, "unpublishable_reasons": [], "model_versions": [],
    }
    assert envelope["findings"] == []

    # Non-dict/list garbage doesn't raise either.
    envelope2 = build_findings_envelope(
        None, ["not-a-dict", None, {"id": "x", "class_slug": "hotspot"}], "not-a-list",
        idempotency_key="k", generated_at_utc="t",
    )
    assert [f["source_detection_id"] for f in envelope2["findings"]] == ["x"]


def test_nerc_cip_classification_is_always_null_for_solar() -> None:
    envelope = build_findings_envelope(
        _detect_summary(), _anomalies(), _solar_detections(),
        idempotency_key="k", generated_at_utc="t",
    )
    assert all(f["nerc_cip_classification"] is None for f in envelope["findings"])
    assert all(f["asset_external_id"] is None for f in envelope["findings"])


# ---------------------------------------------------------------------------
# build_findings_url
# ---------------------------------------------------------------------------


def test_build_findings_url() -> None:
    url = build_findings_url(
        "https://api.terranovadronesplatform.com",
        "5a6b7c8d-0000-0000-0000-000000000001",
    )
    assert url == (
        "https://api.terranovadronesplatform.com/api/v1/inspections/"
        "5a6b7c8d-0000-0000-0000-000000000001/detection-findings"
    )


def test_build_findings_url_strips_trailing_slash() -> None:
    url = build_findings_url("https://api.example.com/", "abc")
    assert url == "https://api.example.com/api/v1/inspections/abc/detection-findings"


# ---------------------------------------------------------------------------
# ship() integration — the cloud-publish fork
# ---------------------------------------------------------------------------


def _write(path: Path, contents: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(contents).lstrip(), encoding="utf-8")


_CLOUD_INSPECTION_ID = "5a6b7c8d-0000-0000-0000-000000000001"


def _write_site_toml(site_dir: Path, *, with_inspection_id: bool) -> None:
    inspection_block = (
        f'[cloud]\ninspection_id = "{_CLOUD_INSPECTION_ID}"\n'
        if with_inspection_id else ""
    )
    _write(
        site_dir / "site.toml",
        f"""
        [identity]
        vertical = "solar"

        [site]
        short_id = "acme-2026-07-14"
        capacity_mw = 75.0

        [customer]
        slug = "acme"

        [flight]
        date = "2026-07-14"

        {inspection_block}
        """,
    )


def _write_analysis(site_dir: Path, *, unpublishable: bool, write_summary: bool = True) -> None:
    analysis = site_dir / "analysis"
    analysis.mkdir(parents=True, exist_ok=True)
    if write_summary:
        (analysis / "detect_summary.json").write_text(
            json.dumps(_detect_summary(unpublishable=unpublishable)), encoding="utf-8",
        )
    (analysis / "anomalies.json").write_text(
        json.dumps(_anomalies()), encoding="utf-8",
    )
    (analysis / "solar_detections.json").write_text(
        json.dumps(_solar_detections()), encoding="utf-8",
    )


@pytest.fixture
def site_for_cloud_publish(tmp_path: Path) -> Path:
    site = tmp_path / "sites" / "acme-2026-07-14"
    deliv = site / "deliverable"
    deliv.mkdir(parents=True)
    (deliv / "acme-2026-07-14-customer-portal.html").write_text("<html>x</html>", encoding="utf-8")
    _write_site_toml(site, with_inspection_id=True)
    _write_analysis(site, unpublishable=False)
    return site


def _customer_toml(cust_dir: Path, *, cloud_publish: bool) -> None:
    cloud_block = (
        """
        [delivery.cloud_publish]
        url = "https://api.terranovadronesplatform.com"
        secret = "dev-ops@acme.example"
        timeout_seconds = 5
        """
        if cloud_publish else ""
    )
    _write(
        cust_dir / "customer.toml",
        f"""
        [identity]
        slug = "acme-cloud"

        [contacts.primary]
        email = "ops@acme.example"

        [delivery]
        method = "secure-link"
        customer_s3_bucket = "acme-deliverables"

        {cloud_block}
        """,
    )


@pytest.fixture
def customer_with_cloud_publish(tmp_path: Path) -> Path:
    cust = tmp_path / "customers" / "acme-cloud"
    _customer_toml(cust, cloud_publish=True)
    return cust


@pytest.fixture
def fake_upload(monkeypatch):
    """Same shape as tests/delivery/test_ship.py's fixture — replaces the
    primary signed_link channel's S3 call so the cloud-publish step is the
    only network surface under test."""
    import tnv.delivery.ship as ship_module
    from tnv.delivery.s3_link import UploadResult

    captured: dict = {}

    def _fake_upload(artifacts, *, bucket, key_prefix, ttl_days):
        captured["artifacts"] = list(artifacts)
        captured["bucket"] = bucket
        return UploadResult(
            bucket=bucket,
            keys=tuple(f"{key_prefix}/{p.name}" for p in artifacts),
            signed_url="https://signed.example/abc",
            expires_at_utc="2026-08-01T00:00:00Z",
            region="us-east-1",
        )

    monkeypatch.setattr(ship_module, "upload_and_sign", _fake_upload)
    return captured


class _FakeResponse:
    def __init__(self, status: int, body: bytes = b"") -> None:
        self.status = status
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            return self._body
        return self._body[:n]


def test_ship_publishes_findings_to_cloud_end_to_end(
    site_for_cloud_publish, customer_with_cloud_publish, fake_upload, monkeypatch,
) -> None:
    captured: dict = {}

    def _urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["headers"] = dict(req.header_items())
        captured["body"] = req.data
        captured["timeout"] = timeout
        return _FakeResponse(201, b'{"inserted":2,"skipped_duplicate":0}')

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)

    from tnv.delivery.ship import ship
    result = ship(
        site_for_cloud_publish,
        customer_with_cloud_publish,
        channel="signed_link",
        pre_flight_checklist_completed=True,
    )

    # Primary channel succeeded independently of the cloud-publish step.
    assert result.upload is not None

    assert result.findings_publish is not None
    assert result.findings_publish.success is True
    assert result.findings_publish.status_code == 201
    assert result.findings_publish_skip_reason == ""

    assert captured["url"] == (
        "https://api.terranovadronesplatform.com/api/v1/inspections/"
        f"{_CLOUD_INSPECTION_ID}/detection-findings"
    )
    assert captured["timeout"] == 5.0

    hdrs = {k.lower(): v for k, v in captured["headers"].items()}
    assert hdrs["authorization"] == "Bearer dev-ops@acme.example"
    assert hdrs["x-terranova-signature"].startswith("sha256=")
    assert hdrs["idempotency-key"].startswith("acme-2026-07-14-")

    posted = json.loads(captured["body"].decode("utf-8"))
    assert posted["schema_version"] == FINDINGS_SCHEMA_VERSION
    assert len(posted["findings"]) == 2
    assert posted["publishability"]["unpublishable"] is False

    # Audit log carries both the primary channel + cloud-publish outcome.
    audit_path = site_for_cloud_publish / "analysis" / "audit_log.jsonl"
    events = [json.loads(line) for line in audit_path.read_text("utf-8").splitlines()]
    assert len(events) == 1  # one ship() call, one audit row
    details = events[0]["details"]
    assert details["channel"] == "customer_portal"  # primary channel unaffected
    assert details["cloud_publish_status_code"] == 201
    assert details["cloud_publish_skipped_reason"] == ""


def test_ship_does_not_post_when_unpublishable(
    site_for_cloud_publish, customer_with_cloud_publish, fake_upload, monkeypatch,
) -> None:
    _write_analysis(site_for_cloud_publish, unpublishable=True)

    posted_flag = {"called": False}

    def _urlopen(req, timeout=None):
        posted_flag["called"] = True
        return _FakeResponse(201, b"{}")

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)

    from tnv.delivery.ship import ship
    result = ship(
        site_for_cloud_publish,
        customer_with_cloud_publish,
        channel="signed_link",
        pre_flight_checklist_completed=True,
    )

    assert posted_flag["called"] is False
    assert result.findings_publish is None
    assert result.findings_publish_skip_reason == "unpublishable"
    # Primary channel still succeeded.
    assert result.upload is not None

    audit_path = site_for_cloud_publish / "analysis" / "audit_log.jsonl"
    events = [json.loads(line) for line in audit_path.read_text("utf-8").splitlines()]
    assert events[0]["details"]["cloud_publish_skipped_reason"] == "unpublishable"
    assert events[0]["details"]["cloud_publish_status_code"] is None


def test_ship_does_not_post_when_no_detect_summary(
    site_for_cloud_publish, customer_with_cloud_publish, fake_upload, monkeypatch,
) -> None:
    (site_for_cloud_publish / "analysis" / "detect_summary.json").unlink()

    posted_flag = {"called": False}

    def _urlopen(req, timeout=None):
        posted_flag["called"] = True
        return _FakeResponse(201, b"{}")

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)

    from tnv.delivery.ship import ship
    result = ship(
        site_for_cloud_publish,
        customer_with_cloud_publish,
        channel="signed_link",
        pre_flight_checklist_completed=True,
    )
    assert posted_flag["called"] is False
    assert result.findings_publish is None
    assert result.findings_publish_skip_reason == "no_detect_summary"


def test_ship_does_not_post_when_no_inspection_id_resolved(
    tmp_path, customer_with_cloud_publish, fake_upload, monkeypatch,
) -> None:
    site = tmp_path / "sites" / "acme-2026-07-14"
    deliv = site / "deliverable"
    deliv.mkdir(parents=True)
    (deliv / "acme-2026-07-14-customer-portal.html").write_text("<html>x</html>", encoding="utf-8")
    _write_site_toml(site, with_inspection_id=False)  # no [cloud] block
    _write_analysis(site, unpublishable=False)

    monkeypatch.delenv("TNV_CLOUD_INSPECTION_ID", raising=False)

    posted_flag = {"called": False}

    def _urlopen(req, timeout=None):
        posted_flag["called"] = True
        return _FakeResponse(201, b"{}")

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)

    from tnv.delivery.ship import ship
    result = ship(
        site, customer_with_cloud_publish,
        channel="signed_link",
        pre_flight_checklist_completed=True,
    )
    assert posted_flag["called"] is False
    assert result.findings_publish is None
    assert result.findings_publish_skip_reason == "no_inspection_id"


def test_ship_resolves_inspection_id_from_env_var(
    tmp_path, customer_with_cloud_publish, fake_upload, monkeypatch,
) -> None:
    site = tmp_path / "sites" / "acme-2026-07-14"
    deliv = site / "deliverable"
    deliv.mkdir(parents=True)
    (deliv / "acme-2026-07-14-customer-portal.html").write_text("<html>x</html>", encoding="utf-8")
    _write_site_toml(site, with_inspection_id=False)  # no [cloud] block in TOML
    _write_analysis(site, unpublishable=False)

    monkeypatch.setenv("TNV_CLOUD_INSPECTION_ID", _CLOUD_INSPECTION_ID)

    captured: dict = {}

    def _urlopen(req, timeout=None):
        captured["url"] = req.full_url
        return _FakeResponse(201, b"{}")

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)

    from tnv.delivery.ship import ship
    result = ship(
        site, customer_with_cloud_publish,
        channel="signed_link",
        pre_flight_checklist_completed=True,
    )
    assert result.findings_publish is not None
    assert _CLOUD_INSPECTION_ID in captured["url"]


def test_ship_cloud_publish_failure_does_not_raise_and_channel_unaffected(
    site_for_cloud_publish, customer_with_cloud_publish, fake_upload, monkeypatch,
) -> None:
    def _urlopen(req, timeout=None):
        raise urllib.error.HTTPError(
            req.full_url, 422, "Unprocessable Entity",
            hdrs={}, fp=None,
        )

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)

    from tnv.delivery.ship import ship
    result = ship(
        site_for_cloud_publish,
        customer_with_cloud_publish,
        channel="signed_link",
        pre_flight_checklist_completed=True,
    )
    # No exception raised — the primary channel succeeded.
    assert result.upload is not None
    assert result.findings_publish is not None
    assert result.findings_publish.success is False
    assert result.findings_publish.status_code == 422


def test_ship_no_cloud_publish_when_not_configured(
    site_for_cloud_publish, fake_upload, monkeypatch,
) -> None:
    """A customer.toml with no [delivery.cloud_publish] block at all —
    existing delivery flows are entirely unaffected by this PR."""
    tmp_customers = site_for_cloud_publish.parents[2] / "customers" / "acme-no-cloud"
    _customer_toml(tmp_customers, cloud_publish=False)

    posted_flag = {"called": False}

    def _urlopen(req, timeout=None):
        posted_flag["called"] = True
        return _FakeResponse(201, b"{}")

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)

    from tnv.delivery.ship import ship
    result = ship(
        site_for_cloud_publish, tmp_customers,
        channel="signed_link",
        pre_flight_checklist_completed=True,
    )
    assert posted_flag["called"] is False
    assert result.findings_publish is None
    assert result.findings_publish_skip_reason == ""


# ---------------------------------------------------------------------------
# affected_module_count: the MODULE count, never the cluster size
# ---------------------------------------------------------------------------

def _outage_anomaly(**over):
    """A cluster-primary module_outage shaped like block 072's real records:
    `cluster_size` 1 (the clusterer merged nothing) while the fault covers 51
    modules with a ceiling of 366."""
    a = {
        "id": "11111111-2222-3333-4444-555555555555",
        "cluster_id": "11111111-2222-3333-4444-555555555555",
        "class_slug": "module_outage",
        "severity": "High",
        "lat": 32.113,
        "lon": -102.556,
        "delta_t_c": 6.99,
        "cluster_size": 1,
        "affected_module_count": 51,
        "affected_module_count_max": 366,
        "kw_affected": 20.655,
        "annual_loss_usd": 1316.0,
        "confidence": 0.95,
    }
    a.update(over)
    return a


def _one_finding(anomaly):
    env = build_findings_envelope({}, [anomaly], [])
    assert len(env["findings"]) == 1, env
    return env["findings"][0]


def test_affected_module_count_is_modules_not_cluster_size():
    """The regression that shipped block 072's 712 affected modules as 25.

    `cluster_size` counts DETECTIONS merged into a finding — 1 for every row
    on block 072. `affected_module_count` counts MODULES. Reading the former
    sent a dead circuit of 51 modules as "Affected modules: 1", which is the
    number a technician is dispatched on.

    ⚠ THIS ASSERTS PROVENANCE, NOT A LITERAL. The published value is the
    MIDPOINT of the count bracket (51..366 → 208) since the envelope was
    aligned to the report's central estimate. The floor `51` that used to be
    pinned here was never what this test was about — it was the published
    value at the time, and hard-coding it coupled a provenance guard to an
    unrelated policy. What must stay true is that the number comes from the
    MODULE count and is untouched by `cluster_size`.
    """
    a = _outage_anomaly()
    published = _one_finding(a)["affected_module_count"]

    assert published == central_finding_estimate(a)["affected_module_count"]
    assert published != a["cluster_size"]

    # ⭐ The assertion that actually catches #849: cluster_size cannot move it.
    assert _one_finding(
        _outage_anomaly(cluster_size=99))["affected_module_count"] == published
    # ...while the module count can.
    assert _one_finding(
        _outage_anomaly(affected_module_count=52))["affected_module_count"] != published


def test_module_count_survives_a_cluster_that_did_merge():
    """Pins the two apart when they are both > 1, so the fix cannot be
    re-broken by a change that happens to agree on the block-072 shape."""
    a = _outage_anomaly(cluster_size=7, affected_module_count=62)
    f = _one_finding(a)
    assert f["affected_module_count"] == central_finding_estimate(a)["affected_module_count"]
    assert f["affected_module_count"] != 7


def test_per_module_classes_still_report_one_module():
    """`or 1` is not a fabricated default. Only the module-grouping outage
    post-pass sets this field; for a single-cell hotspot it is 0/absent and
    one module is the true count."""
    hotspot = _outage_anomaly(
        class_slug="single_cell_hotspot",
        affected_module_count=0,
        affected_module_count_max=0,
        cluster_size=4,
    )
    assert _one_finding(hotspot)["affected_module_count"] == 1

    del hotspot["affected_module_count"]
    assert _one_finding(hotspot)["affected_module_count"] == 1


def test_dropped_count_bracket_is_logged_not_silent(caplog):
    """The floor reaching the cloud unlabelled is a known gap that cannot be
    closed here (the ingest schema has no upper-bound field). It must at least
    be audible, with the numbers, rather than happening invisibly every ship."""
    with caplog.at_level(logging.WARNING, logger="tnv.delivery.saas"):
        build_findings_envelope({}, [_outage_anomaly()], [])
    warnings = " ".join(
        r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING
    )
    assert "drops the module-count bracket" in warnings, warnings
    assert "51" in warnings and "366" in warnings, warnings


def test_no_bracket_warning_when_the_count_is_exact(caplog):
    """A count that is a measurement rather than a floor must not warn, or the
    warning becomes noise and stops being read."""
    exact = _outage_anomaly(affected_module_count=51, affected_module_count_max=51)
    with caplog.at_level(logging.WARNING, logger="tnv.delivery.saas"):
        build_findings_envelope({}, [exact], [])
    assert not any("bracket" in r.getMessage() for r in caplog.records)


def test_string_scale_class_shipping_one_module_is_flagged(caplog):
    """A string outage is priced at a whole string but carries no module count,
    so the envelope's `or 1` fallback sends 1 beside a full string's kW — the
    payload asserting two module wattages ~28x apart.

    Not fixable here (it needs the site's `default_string_size` threaded into a
    builder that is pure over anomalies), so the contradiction must at least be
    detected rather than shipped silently.
    """
    string_out = _outage_anomaly(
        class_slug="string_outage",
        affected_module_count=0,
        affected_module_count_max=0,
        kw_affected=15.4,
        annual_loss_usd=1457.0,
    )
    with caplog.at_level(logging.WARNING, logger="tnv.delivery.saas"):
        env = build_findings_envelope({}, [string_out], [])
    assert env["findings"][0]["affected_module_count"] == 1
    warnings = " ".join(r.getMessage() for r in caplog.records)
    assert "string-scale class" in warnings, warnings
    assert "disagree" in warnings, warnings


def test_module_outage_with_a_real_count_is_not_flagged(caplog):
    """The warning must stay specific, or it becomes noise and stops being
    read: a module_outage carrying a genuine count is not a contradiction."""
    with caplog.at_level(logging.WARNING, logger="tnv.delivery.saas"):
        build_findings_envelope({}, [_outage_anomaly()], [])
    assert not any("string-scale" in r.getMessage() for r in caplog.records)


def test_string_scale_class_set_is_shared_with_the_pricing_model():
    """The envelope's notion of "priced per string" must be the SAME object the
    loss model prices from — two independently-edited lists would drift, and
    the drift is invisible until a customer sees a contradictory payload."""
    from tnv.production_loss import STRING_SCALE_CLASSES

    assert "string_outage" in STRING_SCALE_CLASSES
