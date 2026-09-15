"""CMMS webhook delivery channel (unscoped customer-value item from
the 2026-06-05 three-perspective evaluation).

**The use case**: customer's CMMS (ServiceNow / Maximo / Salesforce
FSM / etc.) accepts inbound webhooks for work-order creation. The
platform posts a canonical Terra Inspection Result (TIR) envelope
per ship() call; the customer maps it to their CMMS work-order
schema once + the integration runs without per-tenant code on our
side.

**The TIR envelope** is documented + versioned so customers can
build against a stable schema. Same SaaS-vendor pattern as Stripe
webhooks (versioned event payload + HMAC signature).

Wire format (POST body):

.. code-block:: json

    {
        "schema": "tnv.cmms.inspection_result",
        "schema_version": 1,
        "idempotency_key": "<short_id>-<unix_ts>",
        "shipped_at_utc": "2026-06-06T20:00:00Z",
        "site": {
            "short_id": "...",
            "location_id": "...",
            "name": "...",
            "capacity_mw": 75.0,
            "customer_slug": "..."
        },
        "summary": {
            "anomaly_count": 16,
            "high_severity_count": 7,
            "affected_kw": 16.9,
            "p1_recoverable_annual_usd": 1288.0
        },
        // affected_kw, p1_recoverable_annual_usd, annual_revenue_loss_usd
        // and the per-finding kw_affected / annual_loss_usd are NULLABLE:
        // null means the figure was never computed for this inspection,
        // which is NOT the same as zero. See "Absent is not zero" below.
        "findings": [
            {
                "id": "A-001",
                "class_slug": "string_outage",
                "class_name": "...",
                "severity": "High",
                "priority": "P0",
                "lat": 32.105498,
                "lon": -102.589123,
                "kw_affected": 12.3,
                "annual_loss_usd": 524.0,
                "recommended_action": "...",
                "address": "INV-03 / STR-12",
                "cluster_id": "A-001",
                "cluster_size": 6,
                "qr_geo_uri": "geo:...",
                "is_repeat": false,
                "prior_inspection_short_id": null
            },
            ...
        ]
    }

**Absent is not zero.** Every money and capacity figure in this
envelope is nullable, and a consumer must treat ``null`` as "not
computed" rather than coercing it to 0. These fields used to be
emitted as ``0.0`` whenever they were missing, which made a site
whose recoverable loss was never worked out indistinguishable from
one measured at zero -- and ``p1_recoverable_annual_usd`` is the
field a CMMS uses to decide whether a work order is worth raising.
Two real inspections carry 16 anomalies and 7 high-severity findings
with that field absent, and shipped "$0 recoverable" beside those
counts.

``anomaly_count`` and ``high_severity_count`` are the corroborating
signal: zero loss beside zero findings is a measurement, zero loss
beside sixteen findings never was.

**Authentication**: HMAC-SHA256 signature in
``X-Terranova-Signature`` header, computed over the request body
(same Stripe / GitHub webhook pattern). Customer shares the secret
with the operator out-of-band; secret is stored in
``customer.toml`` under ``[delivery.cmms_webhook].secret``.

**Idempotency**: ``Idempotency-Key`` header + ``idempotency_key``
field on the payload (``<short_id>-<unix_ts>``). CMMS systems
deduplicate on the key — re-shipping the same inspection within
the CMMS retention window is a no-op.

**Failure mode**: fail loud + return the response detail in the
:class:`WebhookResult`. Operator sees the HTTP status / error +
can re-ship; no automatic retry in v1.

Stdlib-only: ``urllib.request`` for POST; ``hmac`` + ``hashlib``
for the signature. Zero new dependencies.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from tnv.production_loss import central_finding_estimate

logger = logging.getLogger(__name__)


#: Schema name for the TIR envelope. Customers should branch on this
#: string when consuming so a future v2 doesn't silently break their
#: parsing (the v1 surface stays append-only forever).
TIR_SCHEMA_NAME = "tnv.cmms.inspection_result"

#: Schema version. Bumped on any breaking change to the envelope
#: shape (adding fields is NOT breaking; removing or renaming is).
TIR_SCHEMA_VERSION = 1

#: Default HTTP timeout in seconds. Webhook endpoints typically
#: respond < 1 s for the simple "queue this work order" case; 30 s
#: is a generous upper bound that still surfaces a hung endpoint
#: quickly.
DEFAULT_TIMEOUT_SECONDS = 30

#: Cap on the response body excerpt stored in :class:`WebhookResult`.
#: Audit-log payloads stay metadata-only — we capture enough to
#: diagnose a 4xx/5xx (the typical "missing field" error message)
#: without storing a full SSO redirect page.
_BODY_EXCERPT_MAX_CHARS = 512


@dataclass
class WebhookResult:
    """Outcome of one webhook POST.

    ``success`` is the operator-visible bool the CLI surfaces;
    ``status_code`` + ``error`` are diagnostic; ``body_excerpt``
    captures the first 512 chars of the response body (truncated)
    so a customer's "missing field" 4xx is debuggable from the
    audit log without round-tripping back to the customer.
    """

    url: str
    status_code: int | None = None
    success: bool = False
    error: str = ""
    body_excerpt: str = ""
    latency_ms: float | None = None
    idempotency_key: str = ""


def build_tir_payload(
    site_cfg: dict,
    summary: dict,
    anomalies: list[dict],
    *,
    idempotency_key: str,
    shipped_at_utc: str,
) -> dict:
    """Assemble the canonical TIR envelope.

    Pure function; no IO; never raises. Missing fields fall through
    to ``None`` / empty defaults so a malformed input doesn't crash
    the build — the customer's CMMS-side parser flags missing
    fields per the schema documentation.

    Parameters
    ----------
    site_cfg
        Parsed ``site.toml`` dict. ``[site]`` / ``[customer]`` /
        ``[identity]`` blocks read.
    summary
        Parsed ``analysis/summary.json`` dict. The top-level
        rollup metrics (anomaly_count / high_severity_count /
        affected_kw / p1_recoverable_annual_usd) feed the summary
        block.
    anomalies
        List of anomaly dicts from ``analysis/anomalies.json``.
        The de-dup-by-cluster filter is applied here so the
        webhook payload mirrors the XLSX punchlist surface (one
        finding per physical defect).
    idempotency_key
        Unique identifier for this ship — typically
        ``<short_id>-<unix_ts>``. Replayed against the customer's
        CMMS for deduplication.
    shipped_at_utc
        ISO 8601 UTC timestamp string. The operator's "when we
        sent it" anchor for the audit-log + the customer's CMMS
        timeline.
    """
    site_block = site_cfg.get("site") if isinstance(site_cfg.get("site"), dict) else {}
    customer_block = site_cfg.get("customer") if isinstance(site_cfg.get("customer"), dict) else {}

    findings: list[dict] = []
    for a in anomalies:
        if not isinstance(a, dict):
            continue
        # De-dup to one finding per cluster — the cmms webhook
        # mirrors the XLSX punchlist surface (one row per physical
        # defect). Pre-cluster anomalies.json records flow through
        # as singletons (is_cluster_primary_dict in tnv.cluster
        # treats missing cluster_id as primary).
        if not _is_cluster_primary(a):
            continue
        findings.append(_finding_for_tir(a))

    return {
        "schema": TIR_SCHEMA_NAME,
        "schema_version": TIR_SCHEMA_VERSION,
        "idempotency_key": idempotency_key,
        "shipped_at_utc": shipped_at_utc,
        "site": {
            "short_id": _str_or_empty(site_block.get("short_id")),
            "location_id": _str_or_empty(site_block.get("location_id")),
            "name": _str_or_empty(site_block.get("name")),
            "capacity_mw": _float_or_none(site_block.get("capacity_mw")),
            "location": _str_or_empty(site_block.get("location")),
            "customer_slug": _str_or_empty(customer_block.get("slug")),
        },
        "summary": {
            "anomaly_count": _int_or_zero(summary.get("anomaly_count")),
            "high_severity_count": _int_or_zero(summary.get("high_severity_count")),
            # 🔴 null, NOT 0.0, WHEN THE FIGURE WAS NEVER COMPUTED. These
            # were `_float_or_zero`, which collapses "measured, and it is zero"
            # into "we never worked it out". Two real sites
            # (acme-energy crescent-1 and mojave-3) carry 16 anomalies and 7
            # high-severity findings with no `p1_recoverable_annual_usd` -- they
            # were analysed before the field existed -- and shipped
            # `p1_recoverable_annual_usd: 0.0` beside those counts. That is the
            # field a CMMS uses to decide whether a work order is worth raising:
            # "$0 recoverable" next to 7 high-severity findings, contradictory
            # inside one payload.
            #
            # ⚠ A GENUINE ZERO STILL SHIPS AS 0.0 -- permian-block087 has 0
            # anomalies and $0, and that is a measurement. `anomaly_count` and
            # `high_severity_count` beside these fields are what let a consumer
            # tell the two apart.
            "affected_kw": _float_or_none(summary.get("affected_kw")),
            "p1_recoverable_annual_usd": _float_or_none(
                summary.get("p1_recoverable_annual_usd")
            ),
            "annual_revenue_loss_usd": _float_or_none(
                summary.get("annual_revenue_loss_usd")
            ),
        },
        "findings": findings,
    }


def compute_hmac_signature(payload_bytes: bytes, secret: str) -> str:
    """Return the ``sha256=<hex>`` signature string for the POST body.

    Matches the Stripe + GitHub webhook signature format. The
    header value on the wire is the full ``sha256=...`` string so
    a future v2 can introduce a different hash family without
    breaking parsers.

    Pure function; no IO; never raises. An empty secret returns
    ``sha256=`` (no hex digest) so the caller can surface a
    "missing-secret" misconfiguration without the URI scheme
    silently sending unsigned requests.
    """
    if not secret:
        return "sha256="
    digest = hmac.new(
        secret.encode("utf-8"), payload_bytes, hashlib.sha256
    ).hexdigest()
    return f"sha256={digest}"


def post_to_webhook(
    url: str,
    payload: dict,
    *,
    secret: str,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    extra_headers: dict[str, str] | None = None,
    idempotency_key: str = "",
) -> WebhookResult:
    """POST *payload* to *url* with HMAC signature + idempotency
    headers. Returns :class:`WebhookResult` describing the outcome.

    Best-effort: catches HTTP / URL / timeout errors + populates
    the result's ``error`` field. Never raises. Operator sees the
    error via the CLI; the audit emit captures status_code +
    body_excerpt so compliance can audit who got what.

    Headers set:

    * ``Content-Type: application/json``
    * ``X-Terranova-Signature: sha256=<hex>``
    * ``Idempotency-Key: <key>`` (when *idempotency_key* is set)
    * ``User-Agent: tnv-delivery-cmms/1``
    * Any *extra_headers* the operator configured per-customer.
    """
    body = json.dumps(payload, sort_keys=True).encode("utf-8")
    signature = compute_hmac_signature(body, secret)

    headers = {
        "Content-Type": "application/json",
        "User-Agent": "tnv-delivery-cmms/1",
        "X-Terranova-Signature": signature,
    }
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    if extra_headers:
        # Operator-supplied headers (e.g. tenant ID, API version)
        # override the defaults — explicit customer integration
        # requirements win.
        for k, v in extra_headers.items():
            if isinstance(k, str) and isinstance(v, str):
                headers[k] = v

    result = WebhookResult(url=url, idempotency_key=idempotency_key)
    request = urllib.request.Request(
        url, data=body, headers=headers, method="POST",
    )

    started = time.monotonic()
    try:
        with urllib.request.urlopen(
            request, timeout=timeout_seconds,
        ) as response:
            status_code = response.status
            body_excerpt = _read_excerpt(response)
    except urllib.error.HTTPError as exc:
        # The customer endpoint returned 4xx/5xx — capture the
        # status + body for diagnostics.
        status_code = exc.code
        body_excerpt = _read_excerpt(exc)
        result.error = f"HTTP {exc.code}: {exc.reason}"
    except urllib.error.URLError as exc:
        result.error = f"URL error: {exc.reason}"
        result.latency_ms = (time.monotonic() - started) * 1000.0
        return result
    except (TimeoutError, OSError) as exc:
        # urlopen raises socket.timeout / TimeoutError on timeout;
        # OSError catches anything else from the stdlib's transport.
        result.error = f"transport error: {exc}"
        result.latency_ms = (time.monotonic() - started) * 1000.0
        return result

    result.status_code = status_code
    result.body_excerpt = body_excerpt
    result.latency_ms = (time.monotonic() - started) * 1000.0
    # 2xx is success; everything else is failure. The operator can
    # re-ship after diagnosing the body_excerpt.
    result.success = 200 <= status_code < 300
    return result


def make_idempotency_key(short_id: str, shipped_at_utc: str = "") -> str:
    """Build the deterministic idempotency key for one ship call.

    Format: ``<short_id>-<unix_ts>`` where ``unix_ts`` is the
    POSIX timestamp of *shipped_at_utc* (or now() when omitted).
    Replayed against the customer's CMMS for deduplication.
    """
    if shipped_at_utc:
        try:
            ts = datetime.fromisoformat(shipped_at_utc.replace("Z", "+00:00"))
            unix = int(ts.timestamp())
        except (ValueError, TypeError):
            unix = int(datetime.now(timezone.utc).timestamp())
    else:
        unix = int(datetime.now(timezone.utc).timestamp())
    return f"{short_id}-{unix}"


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _finding_for_tir(a: dict) -> dict:
    """Project an anomaly dict to the canonical finding shape."""
    central = central_finding_estimate(a)
    return {
        "id": _str_or_empty(a.get("id")),
        "class_slug": _str_or_empty(a.get("class_slug")),
        "class_name": _str_or_empty(a.get("class_name")),
        "severity": _str_or_empty(a.get("severity")),
        "priority": _str_or_empty(a.get("priority")),
        "lat": _float_or_none(a.get("lat")),
        "lon": _float_or_none(a.get("lon")),
        "delta_t_c": _float_or_none(a.get("delta_t_c")),
        # ⭐ MIDPOINT, NOT FLOOR -- the same central estimate the PDF report
        # publishes, from the same function. A work order that quotes a third
        # of the loss the customer's own report quotes is us disagreeing with
        # ourselves on the customer's desk.
        # null, not 0.0, when the finding carries no costed loss -- same
        # reasoning as the summary block above. Unreachable across all 41,745
        # anomalies on disk today; that is a property of today's data, not of
        # this projection.
        "kw_affected": _float_or_none(central["kw_affected"]),
        "annual_loss_usd": _float_or_none(central["annual_loss_usd"]),
        "recommended_action": _str_or_empty(a.get("recommended_action")),
        "address": _str_or_empty(a.get("address")),
        "cluster_id": a.get("cluster_id"),
        "cluster_size": _int_or_zero(a.get("cluster_size")) or 1,
        "qr_geo_uri": _qr_geo_uri_for(a),
        "is_repeat": bool(a.get("prior_run_match")),
        "prior_inspection_short_id": _prior_short_id(a.get("prior_run_match")),
    }


def _qr_geo_uri_for(a: dict) -> str:
    """Compute the ``geo:`` URI for the finding. Lazy import to
    keep this module importable without :mod:`tnv.qr` (the customer-
    value QR item is unrelated; the CMMS payload can carry the URI
    without the QR PNG)."""
    try:
        from tnv.qr import geo_uri_for_anomaly
    except ImportError:  # pragma: no cover — in-repo
        return ""
    return geo_uri_for_anomaly(a)


def _prior_short_id(prior_run_match: Any) -> str | None:
    if not isinstance(prior_run_match, dict):
        return None
    val = prior_run_match.get("prior_short_id")
    return val if isinstance(val, str) and val else None


def _is_cluster_primary(a: dict) -> bool:
    """Mirror of :func:`tnv.cluster.is_cluster_primary_dict`; kept
    local so this module is importable without tnv.cluster (the
    anomaly-clustering item is also unrelated; CMMS-only customers
    don't need it loaded just to dispatch the webhook).
    """
    cluster_id = a.get("cluster_id")
    if cluster_id is None:
        return True
    return cluster_id == a.get("id")


def _read_excerpt(response) -> str:
    """Read the first :data:`_BODY_EXCERPT_MAX_CHARS` chars of the
    response body. Best-effort; returns "" on any failure."""
    try:
        raw = response.read(_BODY_EXCERPT_MAX_CHARS + 1)
    except Exception:  # pragma: no cover — defensive
        return ""
    if not raw:
        return ""
    try:
        text = raw.decode("utf-8", errors="replace")
    except Exception:  # pragma: no cover
        return ""
    if len(text) > _BODY_EXCERPT_MAX_CHARS:
        return text[:_BODY_EXCERPT_MAX_CHARS] + "…"
    return text


def _str_or_empty(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _int_or_zero(value: Any) -> int:
    if value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _float_or_zero(value: Any) -> float:
    if value is None:
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


__all__ = [
    "DEFAULT_TIMEOUT_SECONDS",
    "TIR_SCHEMA_NAME",
    "TIR_SCHEMA_VERSION",
    "WebhookResult",
    "build_tir_payload",
    "compute_hmac_signature",
    "make_idempotency_key",
    "post_to_webhook",
]
