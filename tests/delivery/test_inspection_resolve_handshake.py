from __future__ import annotations

"""Tests for the ADR-0033 PR-4b edge->cloud inspection handshake:
``tnv.delivery.ship``'s auto-resolve-and-cache step, plus the pure helpers
it's built from (``_build_resolve_payload`` / ``_cache_cloud_inspection_id``)
and ``tnv.delivery.saas.build_resolve_url``.

Covers:
* ``_build_resolve_payload`` — builds the request body from
  ``site.toml``'s ``[detect]`` + ``[flight]`` blocks; ``None`` when the
  required ``[detect]`` fields are absent.
* ``_cache_cloud_inspection_id`` — atomically writes ``[cloud].inspection_id``
  into ``site.toml`` without disturbing the rest of the document.
* ``ship()`` end-to-end: no cached id + a configured ``[detect]`` block ->
  the resolve handshake fires, the returned id is cached to disk, and the
  detection-findings POST proceeds against that id (the "no longer inert"
  behavior this PR-4b ADR calls for) instead of skipping with
  ``no_inspection_id``.
* Failure modes of the handshake itself (bad status, malformed body) never
  raise — they degrade to the pre-existing ``no_inspection_id`` skip.

No network IO beyond the monkeypatched ``urlopen``. No new dependencies.
"""

import json
import textwrap
import tomllib
from pathlib import Path

import pytest

from tnv.delivery.saas import build_resolve_url
from tnv.delivery.ship import _build_resolve_payload, _cache_cloud_inspection_id


# ---------------------------------------------------------------------------
# build_resolve_url
# ---------------------------------------------------------------------------


def test_build_resolve_url() -> None:
    assert build_resolve_url("https://api.terranovadronesplatform.com") == (
        "https://api.terranovadronesplatform.com/api/v1/inspections/resolve"
    )


def test_build_resolve_url_strips_trailing_slash() -> None:
    assert build_resolve_url("https://api.example.com/") == (
        "https://api.example.com/api/v1/inspections/resolve"
    )


# ---------------------------------------------------------------------------
# _build_resolve_payload — pure function
# ---------------------------------------------------------------------------


def _site_with_detect(**detect_overrides) -> dict:
    detect = {
        "source_type": "rjpeg_frame",
        "site_id": "3c1550d7-aa5e-40e3-901c-8dece500b500",
        "mission_id": "2w-permian-block001-half-2026-07-14",
    }
    detect.update(detect_overrides)
    return {
        "detect": detect,
        "flight": {
            "date": "2026-07-14",
            "pilot": "TerranovaDrones",
            "aircraft": "M3T",
        },
    }


def test_build_resolve_payload_shape() -> None:
    payload = _build_resolve_payload(_site_with_detect())
    assert payload == {
        "site_id": "3c1550d7-aa5e-40e3-901c-8dece500b500",
        "external_ref": "2w-permian-block001-half-2026-07-14",
        "pilot_name": "TerranovaDrones",
        "drone_model": "M3T",
        "inspection_date": "2026-07-14T00:00:00Z",
    }


def test_build_resolve_payload_none_when_site_id_missing() -> None:
    site = _site_with_detect(site_id="")
    assert _build_resolve_payload(site) is None


def test_build_resolve_payload_none_when_mission_id_missing() -> None:
    site = _site_with_detect(mission_id="")
    assert _build_resolve_payload(site) is None


def test_build_resolve_payload_none_when_no_detect_block() -> None:
    assert _build_resolve_payload({}) is None


def test_build_resolve_payload_tolerates_missing_flight_block() -> None:
    site = {
        "detect": {
            "site_id": "3c1550d7-aa5e-40e3-901c-8dece500b500",
            "mission_id": "mission-x",
        },
    }
    payload = _build_resolve_payload(site)
    assert payload == {
        "site_id": "3c1550d7-aa5e-40e3-901c-8dece500b500",
        "external_ref": "mission-x",
    }


# ---------------------------------------------------------------------------
# _cache_cloud_inspection_id — atomic write, preserves the rest of the doc
# ---------------------------------------------------------------------------


def _write(path: Path, contents: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(contents).lstrip(), encoding="utf-8")


def test_cache_cloud_inspection_id_writes_new_cloud_block(tmp_path: Path) -> None:
    site_dir = tmp_path / "sites" / "acme-2026-07-14"
    _write(
        site_dir / "site.toml",
        """
        [site]
        short_id = "acme-2026-07-14"

        [detect]
        site_id = "3c1550d7-aa5e-40e3-901c-8dece500b500"
        mission_id = "mission-x"
        """,
    )
    _cache_cloud_inspection_id(site_dir, "5a6b7c8d-0000-0000-0000-000000000001")

    with open(site_dir / "site.toml", "rb") as f:
        doc = tomllib.load(f)
    assert doc["cloud"]["inspection_id"] == "5a6b7c8d-0000-0000-0000-000000000001"
    # Untouched.
    assert doc["site"]["short_id"] == "acme-2026-07-14"
    assert doc["detect"]["mission_id"] == "mission-x"


def test_cache_cloud_inspection_id_overwrites_existing_value(tmp_path: Path) -> None:
    site_dir = tmp_path / "sites" / "acme-2026-07-14"
    _write(
        site_dir / "site.toml",
        """
        [cloud]
        inspection_id = "stale-id"
        """,
    )
    _cache_cloud_inspection_id(site_dir, "fresh-id")
    with open(site_dir / "site.toml", "rb") as f:
        doc = tomllib.load(f)
    assert doc["cloud"]["inspection_id"] == "fresh-id"


def test_cache_cloud_inspection_id_never_raises_on_missing_file(tmp_path: Path) -> None:
    site_dir = tmp_path / "sites" / "does-not-exist"
    # No site.toml written at all — must be a silent no-op, not a crash.
    _cache_cloud_inspection_id(site_dir, "some-id")
    assert not (site_dir / "site.toml").exists()


def test_cache_cloud_inspection_id_leaves_no_tmp_file_behind(tmp_path: Path) -> None:
    site_dir = tmp_path / "sites" / "acme-2026-07-14"
    _write(site_dir / "site.toml", "[site]\nshort_id = \"acme\"\n")
    _cache_cloud_inspection_id(site_dir, "abc")
    assert not (site_dir / "site.toml.tmp").exists()


# ---------------------------------------------------------------------------
# ship() end-to-end — the handshake actually unblocks the publish
# ---------------------------------------------------------------------------


_RESOLVED_INSPECTION_ID = "5a6b7c8d-0000-0000-0000-000000000099"


def _detect_summary() -> dict:
    return {
        "unpublishable": False,
        "unpublishable_reasons": [],
        "model_versions": ["hotspot:0.4.0-prod"],
    }


def _anomalies() -> list[dict]:
    return [{
        "id": "92f4f2ec-1249-4582-a845-7ac0a63a3450",
        "class_slug": "string_outage", "severity": "High",
        "lat": 32.1, "lon": -102.5, "kw_affected": 5.0,
        "annual_loss_usd": 100.0, "confidence": 0.9,
    }]


def _write_analysis(site_dir: Path) -> None:
    analysis = site_dir / "analysis"
    analysis.mkdir(parents=True, exist_ok=True)
    (analysis / "detect_summary.json").write_text(
        json.dumps(_detect_summary()), encoding="utf-8",
    )
    (analysis / "anomalies.json").write_text(
        json.dumps(_anomalies()), encoding="utf-8",
    )
    (analysis / "solar_detections.json").write_text("[]", encoding="utf-8")


@pytest.fixture
def site_with_detect_no_cached_id(tmp_path: Path) -> Path:
    site = tmp_path / "sites" / "permian-r1-full"
    deliv = site / "deliverable"
    deliv.mkdir(parents=True)
    (deliv / "permian-r1-full-customer-portal.html").write_text(
        "<html>x</html>", encoding="utf-8",
    )
    _write(
        site / "site.toml",
        """
        [identity]
        vertical = "solar"

        [site]
        short_id = "permian-r1-full"

        [customer]
        slug = "permian"

        [flight]
        date = "2026-07-14"
        pilot = "TerranovaDrones"
        aircraft = "M3T"

        [detect]
        source_type = "rjpeg_frame"
        site_id = "3c1550d7-aa5e-40e3-901c-8dece500b500"
        mission_id = "2w-permian-block001-half-2026-07-14"
        """,
    )
    _write_analysis(site)
    return site


@pytest.fixture
def customer_cloud_publish(tmp_path: Path) -> Path:
    cust = tmp_path / "customers" / "permian"
    _write(
        cust / "customer.toml",
        """
        [identity]
        slug = "permian"

        [contacts.primary]
        email = "ops@permian.example"

        [delivery]
        method = "secure-link"
        customer_s3_bucket = "permian-deliverables"

        [delivery.cloud_publish]
        url = "https://api.terranovadronesplatform.com"
        secret = "edge-shared-secret"
        timeout_seconds = 5
        """,
    )
    return cust


@pytest.fixture
def fake_upload(monkeypatch):
    import tnv.delivery.ship as ship_module
    from tnv.delivery.s3_link import UploadResult

    def _fake_upload(artifacts, *, bucket, key_prefix, ttl_days):
        return UploadResult(
            bucket=bucket,
            keys=tuple(f"{key_prefix}/{p.name}" for p in artifacts),
            signed_url="https://signed.example/abc",
            expires_at_utc="2026-08-01T00:00:00Z",
            region="us-east-1",
        )

    monkeypatch.setattr(ship_module, "upload_and_sign", _fake_upload)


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


def test_ship_resolves_and_caches_then_publishes(
    site_with_detect_no_cached_id, customer_cloud_publish, fake_upload, monkeypatch,
):
    calls: list[str] = []

    def _urlopen(req, timeout=None):
        url = req.full_url
        calls.append(url)
        if url.endswith("/inspections/resolve"):
            body_in = json.loads(req.data.decode("utf-8"))
            assert body_in["site_id"] == "3c1550d7-aa5e-40e3-901c-8dece500b500"
            assert body_in["external_ref"] == "2w-permian-block001-half-2026-07-14"
            assert body_in["pilot_name"] == "TerranovaDrones"
            assert body_in["drone_model"] == "M3T"
            return _FakeResponse(
                200,
                json.dumps({"id": _RESOLVED_INSPECTION_ID, "created": True}).encode(),
            )
        assert _RESOLVED_INSPECTION_ID in url
        return _FakeResponse(201, b'{"inserted":1,"skipped_duplicate":0}')

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)

    from tnv.delivery.ship import ship
    result = ship(
        site_with_detect_no_cached_id,
        customer_cloud_publish,
        channel="signed_link",
        pre_flight_checklist_completed=True,
    )

    # The resolve call happened before the findings call.
    assert calls[0].endswith("/inspections/resolve")
    assert calls[1].endswith(f"/inspections/{_RESOLVED_INSPECTION_ID}/detection-findings")

    # The publish actually proceeded — no longer inert.
    assert result.findings_publish is not None
    assert result.findings_publish.success is True
    assert result.findings_publish_skip_reason == ""

    # The resolved id is now cached on disk for next time.
    with open(site_with_detect_no_cached_id / "site.toml", "rb") as f:
        doc = tomllib.load(f)
    assert doc["cloud"]["inspection_id"] == _RESOLVED_INSPECTION_ID

    # Primary channel is unaffected.
    assert result.upload is not None


def test_machine_local_secret_signs_both_calls_not_the_customer_toml_one(
    site_with_detect_no_cached_id,
    customer_cloud_publish,
    fake_upload,
    isolated_delivery_credentials,
    monkeypatch,
):
    """The secret that actually authenticates the wire comes from
    ``~/.tnv/delivery.toml``, not from the tracked ``customer.toml``.

    ``customer_cloud_publish`` writes ``secret = "edge-shared-secret"``, so
    this also pins the precedence end-to-end: if the machine-local file
    stopped winning, the signature below would be the customer.toml one and
    the cloud's constant-time compare against ``EDGE_INGEST_SHARED_SECRET``
    would reject the publish in production.
    """
    from tnv.delivery.cmms import compute_hmac_signature

    machine_secret = "machine-local-secret"
    isolated_delivery_credentials.parent.mkdir(parents=True, exist_ok=True)
    isolated_delivery_credentials.write_text(
        f'[cloud_publish]\nsecret = "{machine_secret}"\n', encoding="utf-8",
    )

    seen: list[tuple[str, bytes, str, str]] = []

    def _urlopen(req, timeout=None):
        seen.append((
            req.full_url,
            req.data,
            req.headers.get("X-terranova-signature", ""),
            req.headers.get("Authorization", ""),
        ))
        if req.full_url.endswith("/inspections/resolve"):
            return _FakeResponse(
                200,
                json.dumps({"id": _RESOLVED_INSPECTION_ID, "created": True}).encode(),
            )
        return _FakeResponse(201, b'{"inserted":1,"skipped_duplicate":0}')

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)

    from tnv.delivery.ship import ship
    result = ship(
        site_with_detect_no_cached_id,
        customer_cloud_publish,
        channel="signed_link",
        pre_flight_checklist_completed=True,
    )
    assert result.findings_publish is not None
    assert result.findings_publish.success is True

    # Both the resolve handshake and the findings publish — the two call
    # sites that used to read cloud_cfg["secret"] independently.
    assert len(seen) == 2
    assert seen[0][0].endswith("/inspections/resolve")
    assert seen[1][0].endswith(f"/inspections/{_RESOLVED_INSPECTION_ID}/detection-findings")

    for url, body, signature, authorization in seen:
        assert signature == compute_hmac_signature(body, machine_secret), url
        assert signature != compute_hmac_signature(body, "edge-shared-secret"), (
            f"{url} was signed with the customer.toml secret — the "
            "machine-local credential must win"
        )
        assert authorization == f"Bearer {machine_secret}", url


def test_ship_second_run_skips_the_resolve_call_using_the_cache(
    site_with_detect_no_cached_id, customer_cloud_publish, fake_upload, monkeypatch,
):
    """Once cached, a second ship() call for the same site goes straight to
    the findings POST — the resolve handshake only runs once per mission
    in the common case."""
    calls: list[str] = []

    def _urlopen(req, timeout=None):
        calls.append(req.full_url)
        if req.full_url.endswith("/inspections/resolve"):
            return _FakeResponse(
                200,
                json.dumps({"id": _RESOLVED_INSPECTION_ID, "created": True}).encode(),
            )
        return _FakeResponse(201, b'{"inserted":1,"skipped_duplicate":0}')

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)

    from tnv.delivery.ship import ship
    ship(
        site_with_detect_no_cached_id, customer_cloud_publish,
        channel="signed_link", pre_flight_checklist_completed=True,
    )
    assert any(u.endswith("/inspections/resolve") for u in calls)

    calls.clear()
    ship(
        site_with_detect_no_cached_id, customer_cloud_publish,
        channel="signed_link", pre_flight_checklist_completed=True,
    )
    assert not any(u.endswith("/inspections/resolve") for u in calls)
    assert any(
        u.endswith(f"/inspections/{_RESOLVED_INSPECTION_ID}/detection-findings")
        for u in calls
    )


def test_ship_resolve_handshake_failure_skips_without_raising(
    site_with_detect_no_cached_id, customer_cloud_publish, fake_upload, monkeypatch,
):
    import urllib.error

    findings_posted = {"called": False}

    def _urlopen(req, timeout=None):
        if req.full_url.endswith("/inspections/resolve"):
            raise urllib.error.HTTPError(
                req.full_url, 500, "Internal Server Error", hdrs={}, fp=None,
            )
        findings_posted["called"] = True
        return _FakeResponse(201, b"{}")

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)

    from tnv.delivery.ship import ship
    result = ship(
        site_with_detect_no_cached_id, customer_cloud_publish,
        channel="signed_link", pre_flight_checklist_completed=True,
    )
    assert findings_posted["called"] is False
    assert result.findings_publish is None
    assert result.findings_publish_skip_reason == "no_inspection_id"
    # Primary channel unaffected — never raises.
    assert result.upload is not None

    # Nothing cached — a bad handshake mustn't poison site.toml with a
    # made-up id.
    with open(site_with_detect_no_cached_id / "site.toml", "rb") as f:
        doc = tomllib.load(f)
    assert "cloud" not in doc


def test_ship_resolve_handshake_malformed_body_skips_without_raising(
    site_with_detect_no_cached_id, customer_cloud_publish, fake_upload, monkeypatch,
):
    findings_posted = {"called": False}

    def _urlopen(req, timeout=None):
        if req.full_url.endswith("/inspections/resolve"):
            return _FakeResponse(200, b"not json at all")
        findings_posted["called"] = True
        return _FakeResponse(201, b"{}")

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _urlopen)

    from tnv.delivery.ship import ship
    result = ship(
        site_with_detect_no_cached_id, customer_cloud_publish,
        channel="signed_link", pre_flight_checklist_completed=True,
    )
    assert findings_posted["called"] is False
    assert result.findings_publish_skip_reason == "no_inspection_id"
