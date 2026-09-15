from __future__ import annotations

"""Edge->cloud "publish to our own SaaS" sender (ADR-0033 PR-4).

Builds the analyzed-findings envelope (:func:`build_findings_envelope`) that
the cloud receiver ``POST /inspections/{id}/detection-findings`` (ADR-0033
PR-3, ``terranova/backend/app/api/v1/inspections.py::ingest_detection_findings``)
consumes, and reuses :mod:`tnv.delivery.cmms`'s HTTP/idempotency machinery
(:func:`~tnv.delivery.cmms.post_to_webhook`) to deliver it.

The analyzed<->provenance join
-------------------------------
``analysis/anomalies.json`` (post-cluster, post-classify ``ClassifiedAnomaly``
dicts) and ``analysis/solar_detections.json`` (pre-cluster ``SolarDetection``
audit records, one row per raw detection) are joined on a **real, traced**
key — not invented for this module:

* ``ml.inference.solar.thermal.record.SolarDetection.to_raw_anomaly`` sets
  ``RawAnomaly.id = str(self.detection_id)``.
* ``tnv/detect.py`` writes ``raw_anomalies.json`` from exactly those
  ``to_raw_anomaly()`` projections (one row per ``SolarDetection``, same
  order, same ``id``).
* ``tnv/classify.py::_classify_one`` carries ``raw.id`` through unchanged
  into ``ClassifiedAnomaly.id`` (see the three ``id=raw.id`` call sites).
* ``tnv/cluster.py::cluster_anomalies`` sets a cluster's ``cluster_id`` to
  its **primary member's own** ``id`` (``cluster_id=primary.id``); the
  primary's ``id`` field is never rewritten. So for any cluster-primary
  anomaly (the only anomalies this module emits a finding for — see
  ``_is_cluster_primary`` below, mirroring ``tnv.delivery.cmms``),
  ``anomaly["id"]`` is *itself* the originating ``SolarDetection``'s
  ``detection_id`` (stringified UUID).

Net effect: ``solar_detections_by_id[anomaly["id"]]`` (keyed on
``SolarDetection.to_dict()["detection_id"]``) is the provenance record for
that finding. No id is fabricated; a lookup miss (e.g. a hand-crafted/legacy
``raw_anomalies.json`` whose ``id`` isn't a real detection UUID) degrades to
an empty ``model_version`` on that one finding rather than raising — the
cloud receiver's per-row error collection surfaces it (ADR-0033 PR-3), it
does not crash the batch.

Auth note (updated for ADR-0033 PR-4a — read from the real receiver)
-----------------------------------------------------------------------
As shipped in PR-4, the PR-3 receiver (``ingest_detection_findings``) was
gated *only* by the platform's own ``require_role("admin", "analyst")`` ->
``get_current_user`` dependency (a Bearer token), and did not verify the
``X-Terranova-Signature`` this module always computes + sends via
``post_to_webhook`` — a real gap from the ADR's "service token" framing at
the time, flagged in the original PR-4 report.

**PR-4a (2026-07-26) closed that gap**: the receiver now also accepts a
valid HMAC signature (``app.middleware.auth.require_role_or_service``,
verified against ``settings.edge_ingest_shared_secret`` with a
constant-time compare), in addition to the human Bearer path. This module
needed **no code change** for that — the signature it always sent is now
actually checked. The secret the operator configures — in the
machine-local ``~/.tnv/delivery.toml``, resolved by
:func:`tnv.delivery.credentials.resolve_cloud_publish_secret` — therefore
has two valid uses, mutually exclusive at runtime depending on how the
*cloud* is configured:

* If the cloud's ``EDGE_INGEST_SHARED_SECRET`` is set to the same value,
  the ``X-Terranova-Signature`` this module computes is what authenticates
  — a true machine-to-machine service token, matching the ADR's original
  intent. The ``Authorization: Bearer <token>`` header below is sent too
  but ignored by the receiver in this mode.
* If the cloud hasn't set that env var (the service-token path is
  opt-in / off by default), the same configured value falls back to being
  a **Bearer token for a role-appropriate platform user** (or a
  ``dev-<email>`` token in dev) via the ``Authorization`` header, exactly
  as before PR-4a.

No edge-side config change is required to move from one mode to the other
— only the cloud's env var. See ADR-0033's PR-4a addendum for the full
reconciliation, including why the accepted design is a *single*
platform-wide secret (org resolved from the target ``inspection_id``
instead of a per-tenant token) rather than a new per-org credential table.
"""

import logging
from typing import Any

from tnv.production_loss import central_estimate, central_finding_estimate

logger = logging.getLogger(__name__)


#: Mirrors ``terranova/backend/app/schemas/inspection_findings.py::FINDINGS_SCHEMA_VERSION``.
#: Bumped only on a BREAKING envelope change (adding an optional field is
#: not breaking). Keep the two constants in sync by hand — ``tnv`` cannot
#: import ``terranova.backend`` (see module docstring + ADR-0033).
FINDINGS_SCHEMA_VERSION = 1

#: Severity string (IEC TS 62446-3 vocabulary, ``config/iec_thresholds.toml``)
#: -> the 1-5 int the ``DetectionFindingIngestItem.severity`` field requires.
#: Ordered low->high; "Reject" (the reflection-artifact false-positive class)
#: is the floor, "High" the ceiling. An unrecognized/missing severity string
#: defaults to the mid-tier "Medium" value (3) rather than raising — this
#: function is pure and must never crash the ship() step over a malformed
#: upstream record; a bad severity is a data-quality problem for the
#: operator to notice in the review queue, not a delivery-blocking crash.
_SEVERITY_STR_TO_INT: dict[str, int] = {
    "Reject": 1,
    "Low": 2,
    "Medium": 3,
    "Medium-High": 4,
    "High": 5,
}
_DEFAULT_SEVERITY_INT = 3


def build_findings_envelope(
    detect_summary: dict,
    anomalies: list[dict],
    solar_detections: list[dict],
    *,
    idempotency_key: str = "",
    generated_at_utc: str = "",
    include_thumbnails: bool = False,
    default_string_size: "int | None" = None,
) -> dict:
    """Assemble the ``DetectionFindingsBatchIngest``-shaped dict (ADR-0033).

    Pure function; no IO; never raises. Mirrors
    :func:`tnv.delivery.cmms.build_tir_payload`'s missing-field posture:
    absent/malformed inputs fall through to safe defaults rather than
    crashing the ship() step.

    Parameters
    ----------
    detect_summary:
        Parsed ``analysis/detect_summary.json`` dict — carries the
        publishability verdict (``unpublishable`` / ``unpublishable_reasons``
        / ``model_versions``) at the envelope level.
    anomalies:
        List of ``ClassifiedAnomaly`` dicts from ``analysis/anomalies.json``
        (post-cluster, post-classify, post-production_loss). One finding is
        emitted per cluster-primary anomaly — the same de-dup
        :func:`tnv.delivery.cmms.build_tir_payload` applies, so the SaaS
        finding set mirrors the customer-facing punchlist 1:1.
    solar_detections:
        List of ``SolarDetection.to_dict()`` dicts from
        ``analysis/solar_detections.json`` — the provenance join target (see
        module docstring for the exact join key).
    idempotency_key:
        Unique identifier for this ship — typically
        ``<short_id>-<unix_ts>``. Sent as both the payload field and (by the
        caller, via ``post_to_webhook``) the ``Idempotency-Key`` header.
    generated_at_utc:
        ISO 8601 UTC timestamp string.
    include_thumbnails:
        ADR-0033 decision D2: solar imagery crossing the wire is opt-in per
        tenant (via the DPA). Default ``False`` — omit
        ``thermal_image_url``/``rgb_image_url``. The caller (``ship.py``)
        threads this from ``[delivery.cloud_publish].include_thumbnails``.
    default_string_size:
        The site's ``[loss_model].default_string_size``. A ``string_outage``
        carries no measured module count while its kW was priced at a whole
        string, so without this the envelope ships ``affected_module_count: 1``
        beside a full string's power -- asserting 15.4 kW for ONE module on both
        fixtures in this repo, a 28x overstatement of the per-module wattage in
        the same payload that carries the correct money. ``ship.py`` threads it
        from the site's own config; omitted, the count stays 1 and
        :func:`_warn_on_string_scale_count_of_one` says so.
    """
    detect_summary = detect_summary if isinstance(detect_summary, dict) else {}
    anomalies = anomalies if isinstance(anomalies, list) else []
    solar_detections = solar_detections if isinstance(solar_detections, list) else []

    detections_by_id = _index_solar_detections(solar_detections)

    findings: list[dict] = []
    for a in anomalies:
        if not isinstance(a, dict):
            continue
        # De-dup to one finding per cluster (mirrors tnv.delivery.cmms) — the
        # SaaS dashboard shows the same physical-defect count as the PDF/XLSX
        # punchlist the customer holds.
        if not _is_cluster_primary(a):
            continue
        findings.append(
            _finding_for_envelope(
                a,
                detections_by_id,
                include_thumbnails=include_thumbnails,
                default_string_size=default_string_size,
            )
        )

    _warn_on_dropped_count_brackets(anomalies)
    _warn_on_string_scale_count_of_one(findings)

    return {
        "schema_version": FINDINGS_SCHEMA_VERSION,
        "idempotency_key": idempotency_key or None,
        "generated_at_utc": generated_at_utc or None,
        "publishability": {
            "unpublishable": bool(detect_summary.get("unpublishable", False)),
            "unpublishable_reasons": _list_of_str(
                detect_summary.get("unpublishable_reasons")
            ),
            "model_versions": _list_of_str(detect_summary.get("model_versions")),
        },
        "findings": findings,
    }


def build_resolve_url(cloud_base_url: str) -> str:
    """``<cloud_base_url>/api/v1/inspections/resolve``.

    Matches the route declared in
    ``terranova/backend/app/api/v1/inspections.py::resolve_inspection``
    (ADR-0033 PR-4b) — the edge->cloud "resolve or create" handshake
    :func:`tnv.delivery.ship._resolve_and_cache_inspection_id` calls
    before the cloud-publish step whenever ``site.toml``'s
    ``[cloud].inspection_id`` isn't cached yet.
    """
    base = (cloud_base_url or "").strip().rstrip("/")
    return f"{base}/api/v1/inspections/resolve"


def build_findings_url(cloud_base_url: str, inspection_id: str) -> str:
    """``<cloud_base_url>/api/v1/inspections/<inspection_id>/detection-findings``.

    Matches the mount path in ``terranova/backend/app/main.py``
    (``app.include_router(api_router, prefix="/api/v1")``) + the route
    declared in ``terranova/backend/app/api/v1/inspections.py``
    (``@router.post("/{inspection_id}/detection-findings", ...)`` on a
    router mounted at ``/inspections``).
    """
    base = (cloud_base_url or "").strip().rstrip("/")
    insp = (inspection_id or "").strip()
    return f"{base}/api/v1/inspections/{insp}/detection-findings"


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _index_solar_detections(solar_detections: list[dict]) -> dict[str, dict]:
    """``detection_id`` (str) -> ``SolarDetection.to_dict()`` row."""
    index: dict[str, dict] = {}
    for d in solar_detections:
        if not isinstance(d, dict):
            continue
        det_id = d.get("detection_id")
        if isinstance(det_id, str) and det_id:
            index[det_id] = d
    return index


def _finding_for_envelope(
    a: dict,
    detections_by_id: dict[str, dict],
    *,
    include_thumbnails: bool,
    default_string_size: "int | None" = None,
) -> dict:
    """Project one cluster-primary anomaly + its joined ``SolarDetection``
    (see module docstring for the join) to the
    ``DetectionFindingIngestItem`` shape."""
    anomaly_id = _str_or_empty(a.get("id"))
    detection = detections_by_id.get(anomaly_id) or {}
    central = central_finding_estimate(
        a, default_string_size=default_string_size)

    finding: dict[str, Any] = {
        "source_detection_id": anomaly_id,
        "defect_type_code": _str_or_empty(a.get("class_slug")) or "unclassified",
        "severity": _severity_to_int(a.get("severity")),
        "model_version": _str_or_empty(detection.get("model_version")),
        "location": _location_for(a),
        "asset_external_id": None,  # solar uses spatial match (ADR-0033 D5); substation would set this.
        "delta_temp_c": _float_or_none(a.get("delta_t_c")),
        # ⛔ NOT `cluster_size`. That is how many DETECTIONS the clusterer
        # merged into this finding — on block 072 it is 1 for every row,
        # because the clusterer merged nothing. `affected_module_count` is how
        # many MODULES the fault covers, set by the module-grouping outage
        # post-pass (tnv/classify.py, consumed by tnv/production_loss.py).
        # Reading the wrong key shipped block 072's 712 affected modules to
        # the cloud as 25: a dead circuit of 51 modules arrived as "Affected
        # modules: 1", and that number is what dispatches a technician.
        #
        # `or 1` is correct and is NOT a fabricated default — the field is
        # populated only for faults that span modules and is 0/absent for the
        # per-module classes, where 1 is the true count (a single-cell hotspot
        # affects exactly one module). Verified across every anomalies.json in
        # the repo: only `module_outage` carries a non-zero value.
        #
        # ⭐ WHAT SHIPS IS THE MIDPOINT, NOT THE FLOOR. On the RECORD,
        # `affected_module_count` is a floor whenever `affected_module_count_max`
        # is set — the fault is bigger than one frame can resolve — and the PDF
        # report has published the midpoint of that bracket since #821. This
        # sent the floor, so the same site read ~2.9x lower on the dashboard
        # than in the customer's own report.
        #
        # All three values come from ONE call, because a count and its money
        # are each other's test (#849). See
        # `tnv.production_loss.central_finding_estimate` for why the count is
        # primary and why it refuses to scale without a genuine bracket.
        #
        # ⚠️ The bracket itself still does not survive: the cloud schema has
        # no upper-bound field, so `build_findings_envelope` warns instead.
        "affected_module_count": central["affected_module_count"],
        "estimated_power_loss_kw": _float_or_none(central["kw_affected"]),
        "estimated_annual_loss_usd": _float_or_none(central["annual_loss_usd"]),
        "confidence": _float_or_none(a.get("confidence")),
        "recommended_action": _str_or_empty(a.get("recommended_action")) or None,
        "thermal_image_url": None,
        "rgb_image_url": None,
        "nerc_cip_classification": None,  # solar-only path; null per ADR-0033 field contract.
    }
    if include_thumbnails:
        finding["thermal_image_url"] = a.get("thermal_thumbnail") or None
        finding["rgb_image_url"] = a.get("rgb_thumbnail") or None
    return finding


def _warn_on_string_scale_count_of_one(findings: list[dict]) -> None:
    """Catch a module count that contradicts the loss beside it.

    ``tnv.production_loss._module_count_for`` prices a ``string_outage`` at the
    site's ``default_string_size`` (28 by default) because the class has no
    module-grouping post-pass — so ``affected_module_count`` is never populated
    for it and this envelope's ``or 1`` fallback sends **1**. The kW and USD in
    the same finding were computed from 28 modules. The payload then asserts
    two module wattages ~28x apart, and a technician reads "Affected modules:
    1" beside a whole string's power loss.

    Fixing it properly means threading the site's ``default_string_size`` into
    this builder, which is currently a pure function over anomalies alone —
    deliberately out of scope here. Until then the contradiction is DETECTED
    and logged rather than shipped silently.

    ⚠️ Latent, not live: no real run in this repo emits ``string_outage`` (only
    two hand-authored fixtures), but ``tnv/classify.py`` maps the
    ``string_uniform`` pattern hint to it, so shipping real pattern weights
    arms this.
    """
    from tnv.production_loss import STRING_SCALE_CLASSES

    bad = [
        f
        for f in findings
        if f.get("defect_type_code") in STRING_SCALE_CLASSES
        and _int_or_zero(f.get("affected_module_count")) <= 1
    ]
    if not bad:
        return
    logger.warning(
        "%d finding(s) of a string-scale class ship affected_module_count=1 "
        "while their loss was priced at a full string (%s). The count and the "
        "kW/USD in the same finding disagree; the count is the understated one.",
        len(bad),
        ", ".join(sorted(STRING_SCALE_CLASSES)),
    )


def _warn_on_dropped_count_brackets(anomalies: list[dict]) -> None:
    """Say out loud that a count bracket did not survive the wire.

    ⚠ WHAT THIS WARNS ABOUT CHANGED. The envelope now publishes the MIDPOINT
    of the bracket (`tnv.production_loss.central_finding_estimate`), matching
    the PDF report, so the number on the dashboard is no longer a floor
    masquerading as a count. But `DetectionFindingIngestItem` still carries one
    integer and no upper bound, so what ships is now a POINT ESTIMATE
    masquerading as a count — the same shape of loss, one step less wrong.

    That still matters: the report prints the bracket beside the estimate
    precisely because n=2 on the ground truth behind it, and the dashboard
    cannot. Fixing it needs a field on the cloud schema, the `Defect` model and
    a migration, so until then the dropped range is at least logged with its
    numbers rather than disappearing on every ship.
    """
    bracketed = [
        (
            _int_or_zero(a.get("affected_module_count")),
            _int_or_zero(a.get("affected_module_count_max")),
        )
        for a in anomalies
        if isinstance(a, dict)
        and _is_cluster_primary(a)
        and _int_or_zero(a.get("affected_module_count_max"))
        > _int_or_zero(a.get("affected_module_count"))
    ]
    if not bracketed:
        return
    widest = max(bracketed, key=lambda p: p[1] - p[0])
    logger.warning(
        "cloud envelope drops the module-count bracket on %d finding(s): the "
        "published count is the MIDPOINT and the cloud schema has no upper "
        "bound field, so the dashboard shows an estimate as an exact count. "
        "Widest: %d to %d, published as %d.",
        len(bracketed),
        widest[0],
        widest[1],
        int(round(central_estimate(widest[0], widest[1]))),
    )


def _location_for(a: dict) -> dict | None:
    """``{"lat": ..., "lng": ...}`` or ``None`` when either coordinate is
    missing — the schema's ``GeoPoint`` requires both, so a partial
    coordinate must not be sent as a malformed location block."""
    lat = _float_or_none(a.get("lat"))
    lon = _float_or_none(a.get("lon"))
    if lat is None or lon is None:
        return None
    return {"lat": lat, "lng": lon}


def _severity_to_int(value: Any) -> int:
    if isinstance(value, bool):
        return _DEFAULT_SEVERITY_INT
    if isinstance(value, int) and 1 <= value <= 5:
        return value
    if isinstance(value, str):
        mapped = _SEVERITY_STR_TO_INT.get(value)
        if mapped is not None:
            return mapped
    return _DEFAULT_SEVERITY_INT


def _is_cluster_primary(a: dict) -> bool:
    """Mirror of :func:`tnv.cluster.is_cluster_primary_dict` /
    ``tnv.delivery.cmms._is_cluster_primary`` — kept local (not imported) so
    this module stays importable without :mod:`tnv.cluster`, same rationale
    as ``cmms.py``."""
    cluster_id = a.get("cluster_id")
    if cluster_id is None:
        return True
    return cluster_id == a.get("id")


def _list_of_str(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [v for v in value if isinstance(v, str)]


def _str_or_empty(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _int_or_zero(value: Any) -> int:
    if value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


__all__ = [
    "FINDINGS_SCHEMA_VERSION",
    "build_findings_envelope",
    "build_findings_url",
    "build_resolve_url",
]
