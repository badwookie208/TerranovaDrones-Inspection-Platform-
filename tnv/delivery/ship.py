from __future__ import annotations

"""High-level ship orchestrator.

Combines :mod:`tnv.delivery.s3_link` and :mod:`tnv.delivery.email`
with the customer-record + audit-log layers. The CLI is a thin
wrapper around :func:`ship`.

Reads ``customer.toml`` for the delivery preferences:

* ``[delivery].method`` — one of ``secure-link`` / ``email`` /
  ``customer-s3``. (``usb`` is a no-op for this layer.)
* ``[delivery].customer_s3_bucket`` / ``customer_s3_path``
* ``[delivery].secure_link_ttl_days``
* ``[contacts.primary].email`` — used as the email recipient.

Reads ``site.toml`` for ``[customer].slug`` so the audit log entry
ties the egress back to a customer record.

Emits ``deliverable.egressed`` to the site's audit log on every
successful shipment. The event is the existing DLP-framework event
type — same retention class as the other regulator-replayable
records.

**ADR-0033 PR-4** adds a "publish to our own SaaS" step (see
:mod:`tnv.delivery.saas`) that runs *alongside* whichever ``channel``
above was chosen, whenever ``customer.toml``'s
``[delivery.cloud_publish]`` block has a ``url``:

* ``[delivery.cloud_publish].url`` — the Terranova cloud base URL.
* ``[delivery.cloud_publish].secret`` — the shared value that
  authenticates this ship() call to the cloud. As of ADR-0033 PR-4a this
  is the intended **HMAC service-token secret** (matches the cloud's
  ``EDGE_INGEST_SHARED_SECRET``) — the ``X-Terranova-Signature`` this
  module already sends is what the receiver actually verifies in that
  mode. If the cloud hasn't set that env var (service-token path off by
  default), the same value falls back to being read as a Bearer token
  for a role-appropriate platform user (or a ``dev-<email>`` token in
  dev) via the ``Authorization`` header. See ``tnv/delivery/saas.py``'s
  module docstring for the full detail.
* ``[delivery.cloud_publish].timeout_seconds`` / ``.include_thumbnails``
  / ``.extra_headers`` — optional.
* ``site.toml``'s ``[cloud].inspection_id`` (or ``$TNV_CLOUD_INSPECTION_ID``)
  — the target cloud ``Inspection`` id. No automated way to obtain this
  exists yet; an operator populates it by hand.

Gated on publishability (ADR-0033 D1): skipped, not sent, when
``analysis/detect_summary.json`` says ``unpublishable``. Never raises —
a cloud-publish failure surfaces on ``ShipResult.findings_publish`` /
the audit log but does not fail the primary channel's delivery.
"""

import logging
import os
import tomllib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from tnv.audit_log import emit as audit_emit
from tnv.delivery.cmms import (
    DEFAULT_TIMEOUT_SECONDS,
    WebhookResult,
    build_tir_payload,
    make_idempotency_key,
    post_to_webhook,
)
from tnv.delivery.email import EmailResult, send_email
from tnv.delivery.s3_link import UploadResult, upload_and_sign
from tnv.delivery.saas import build_findings_envelope, build_findings_url

logger = logging.getLogger(__name__)

#: Env var override for the cloud-side ``Inspection`` id this site's
#: findings publish against, when ``site.toml`` doesn't carry one yet
#: (``[cloud].inspection_id``). No prior convention exists for this on the
#: edge — this is net-new plumbing for ADR-0033 PR-4.
_ENV_CLOUD_INSPECTION_ID = "TNV_CLOUD_INSPECTION_ID"


_HTML_GLOB = "*-customer-portal.html"
_PDF_GLOB = "*-inspection-report.pdf"


@dataclass(frozen=True)
class ShipResult:
    """What :func:`ship` did. Carries enough context for the
    operator-facing summary + the audit-log entry.

    Attributes
    ----------
    channel:
        ``"signed_link"`` or ``"email"``. (Future: ``"sftp"``.)
    upload:
        Populated for ``signed_link`` and for ``email`` runs that
        first uploaded to S3 (link mode); ``None`` for attachment-
        mode emails.
    email:
        Populated for ``email`` runs; ``None`` for pure ``signed_link``.
    artifacts:
        Local paths to the deliverables that were shipped.
    customer_slug:
        Customer slug from ``site.toml``; used as the audit-log
        tenant id.
    sensitivity_class:
        DLP-framework sensitivity class (default ``"farmer_confidential"``).
    egress_timestamp_utc:
        ISO 8601 UTC string captured at ship time.
    """

    channel: str
    upload: UploadResult | None
    email: EmailResult | None
    artifacts: tuple[str, ...]
    customer_slug: str
    sensitivity_class: str
    egress_timestamp_utc: str
    webhook: WebhookResult | None = None
    """Populated for ``cmms_webhook`` runs; ``None`` for the
    file-based channels. The CMMS webhook delivery channel
    (unscoped customer-value item) POSTs a canonical Terra
    Inspection Result envelope to the customer's CMMS endpoint —
    the webhook result carries the status code + body excerpt for
    operator diagnostics + audit trail."""
    findings_publish: WebhookResult | None = None
    """ADR-0033 PR-4: the "publish to our own SaaS" step. Populated
    whenever ``[delivery.cloud_publish].url`` is configured in
    ``customer.toml`` AND the step actually attempted a POST; ``None``
    when cloud publish isn't configured, OR when it was configured but
    skipped (unpublishable run / no ``inspection_id`` resolved — see
    ``findings_publish_skip_reason``). This step runs *alongside*
    whichever ``channel`` was chosen and never raises: a dashboard-sync
    failure must not block the customer's primary delivery."""
    findings_publish_skip_reason: str = ""
    """Non-empty when ``[delivery.cloud_publish]`` is configured but the
    step was skipped: ``"unpublishable"``, ``"no_detect_summary"``, or
    ``"no_inspection_id"``. Empty string when cloud publish wasn't
    configured at all, or when it was attempted (regardless of the HTTP
    outcome, which lives on ``findings_publish``)."""


def ship(
    site_dir: Path,
    customer_dir: Path,
    *,
    channel: str,
    pre_flight_checklist_completed: bool,
    sensitivity_class: str = "farmer_confidential",
    actor: str = "operator",
) -> ShipResult:
    """Ship the site's deliverables to the customer via ``channel``.

    Parameters
    ----------
    site_dir:
        Site directory; expected to contain ``deliverable/`` with
        a customer-portal HTML and (optionally) an inspection-report
        PDF.
    customer_dir:
        ``customers/<slug>/`` — ``customer.toml`` is read for the
        delivery preferences + recipient.
    channel:
        ``"signed_link"`` — upload to S3 + return the signed URL.
        ``"email"``      — link mode if the customer has an S3 bucket
                           configured, attachment mode otherwise.
    pre_flight_checklist_completed:
        Must be ``True`` for the audit-log emit to happen with the
        ``pre_flight_checklist_completed`` field set accordingly. The
        operator confirms the eight-item DLP-framework checklist
        before shipping; this argument is the audit witness.
    sensitivity_class:
        Default ``"farmer_confidential"`` per the DLP framework.
        Override at the call site for substation (``"BCSI"``) or
        utility (``"CEII"``).
    actor:
        Recorded into the audit log entry. Defaults to ``"operator"``;
        wire to ``$env:USERNAME`` from a CLI entry point.

    Returns
    -------
    ShipResult

    Raises
    ------
    ValueError, RuntimeError
        On missing artifacts, missing customer config, or shipping-
        side failures (strict mode — the operator must see send
        failures).
    """
    site_dir = Path(site_dir)
    customer_dir = Path(customer_dir)
    artifacts = _resolve_artifacts(site_dir)
    customer = _read_customer_toml(customer_dir)
    site = _read_site_toml(site_dir)

    customer_slug = (
        (site.get("customer", {}) or {}).get("slug")
        or (customer.get("identity", {}) or {}).get("slug")
        or customer_dir.name
    )
    site_id = (site.get("site", {}) or {}).get("short_id", site_dir.name)
    mission_id = (site.get("flight", {}) or {}).get("date", "")
    vertical = site.get("identity", {}).get("vertical", "solar")

    delivery = customer.get("delivery", {}) or {}
    bucket = (delivery.get("customer_s3_bucket") or "").strip()
    key_prefix = (delivery.get("customer_s3_path") or "").strip()
    ttl_days = int(delivery.get("secure_link_ttl_days") or 7)

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    upload: UploadResult | None = None
    email_result: EmailResult | None = None
    webhook_result: WebhookResult | None = None

    if channel == "signed_link":
        if not bucket:
            raise ValueError(
                "ship: signed_link channel requires "
                "[delivery].customer_s3_bucket in customer.toml"
            )
        upload = upload_and_sign(
            artifacts,
            bucket=bucket,
            key_prefix=key_prefix or customer_slug,
            ttl_days=ttl_days,
        )
    elif channel == "email":
        recipient = _extract_recipient(customer)
        if bucket:
            # Link mode: upload first, then email the URL.
            upload = upload_and_sign(
                artifacts,
                bucket=bucket,
                key_prefix=key_prefix or customer_slug,
                ttl_days=ttl_days,
            )
            email_result = send_email(
                recipient=recipient,
                subject=f"Inspection report ready — {site_id}",
                body=(
                    f"Hello,\n\n"
                    f"Your {site_id} inspection report is ready. Open the "
                    f"link below; it expires {upload.expires_at_utc}.\n\n"
                    f"{upload.signed_url}\n\n"
                    f"— Terra Nova Drones\n"
                ),
            )
        else:
            # Attachment mode: no S3 bucket configured.
            email_result = send_email(
                recipient=recipient,
                subject=f"Inspection report — {site_id}",
                body=(
                    f"Hello,\n\n"
                    f"Your {site_id} inspection report is attached.\n\n"
                    f"— Terra Nova Drones\n"
                ),
                attachments=artifacts,
            )
    elif channel == "cmms_webhook":
        # CMMS webhook delivery (unscoped customer-value item).
        # POSTs a canonical Terra Inspection Result envelope to the
        # customer's CMMS endpoint with an HMAC signature. The
        # on-disk artifacts (PDF + XLSX + GeoJSON + KML) remain
        # available for replay; the webhook is the wire-side
        # surface that drives customer-CMMS work-order creation.
        webhook_cfg = delivery.get("cmms_webhook") if isinstance(
            delivery.get("cmms_webhook"), dict
        ) else {}
        webhook_url = (webhook_cfg.get("url") or "").strip()
        if not webhook_url:
            raise ValueError(
                "ship: cmms_webhook channel requires "
                "[delivery.cmms_webhook].url in customer.toml"
            )
        webhook_secret = str(webhook_cfg.get("secret") or "")
        webhook_timeout = float(
            webhook_cfg.get("timeout_seconds") or DEFAULT_TIMEOUT_SECONDS
        )
        webhook_extra_headers = webhook_cfg.get("extra_headers")
        if not isinstance(webhook_extra_headers, dict):
            webhook_extra_headers = None
        webhook_summary = _load_cmms_summary(site_dir)
        webhook_anomalies = _load_cmms_anomalies(site_dir)
        idempotency_key = make_idempotency_key(site_id, timestamp)
        payload = build_tir_payload(
            site_cfg=site,
            summary=webhook_summary,
            anomalies=webhook_anomalies,
            idempotency_key=idempotency_key,
            shipped_at_utc=timestamp,
        )
        webhook_result = post_to_webhook(
            webhook_url,
            payload,
            secret=webhook_secret,
            timeout_seconds=webhook_timeout,
            extra_headers=webhook_extra_headers,
            idempotency_key=idempotency_key,
        )
        if not webhook_result.success:
            raise RuntimeError(
                f"ship: cmms_webhook POST to {webhook_url} failed "
                f"(status={webhook_result.status_code}, "
                f"error={webhook_result.error!r}); "
                f"body excerpt: {webhook_result.body_excerpt[:160]!r}"
            )
    else:
        raise ValueError(
            f"ship: unknown channel {channel!r} "
            "(supported: 'signed_link', 'email', 'cmms_webhook')"
        )

    # --- ADR-0033 PR-4: "publish to our own SaaS" step ---------------------
    # Runs alongside whichever channel above was chosen (it is not itself a
    # channel) whenever [delivery.cloud_publish].url is configured. Gated on
    # publishability (ADR-0033 D1): a non-publishable run is never sent.
    findings_publish_result: WebhookResult | None = None
    findings_publish_skip_reason = ""
    cloud_publish_cfg = delivery.get("cloud_publish") if isinstance(
        delivery.get("cloud_publish"), dict
    ) else {}
    cloud_publish_url = (cloud_publish_cfg.get("url") or "").strip()
    if cloud_publish_url:
        findings_publish_result, findings_publish_skip_reason = _publish_findings_to_cloud(
            site_dir=site_dir,
            site=site,
            cloud_cfg=cloud_publish_cfg,
            cloud_url=cloud_publish_url,
            site_id=site_id,
            timestamp=timestamp,
        )

    # Audit log — write through the existing DLP-framework event type.
    # Channel mapping per DLP-framework Section 2 enumeration:
    #   signed_link    → customer_portal
    #   email          → email
    #   cmms_webhook   → api_webhook
    primary_artifact = artifacts[0]
    if channel == "signed_link":
        audit_channel = "customer_portal"
        recipient_id = upload.bucket if upload else ""
    elif channel == "cmms_webhook":
        audit_channel = "api_webhook"
        recipient_id = webhook_result.url if webhook_result else ""
    else:
        audit_channel = channel
        recipient_id = email_result.recipient if email_result else ""
    audit_emit(
        site_dir,
        event_type="deliverable.egressed",
        severity="notice",
        tenant_id=customer_slug,
        site_id=site_id,
        mission_id=mission_id,
        domain=vertical if vertical in {"methane", "solar", "substation", "agriculture"} else "platform",
        actor=actor,
        details={
            "deliverable_path": str(primary_artifact),
            "channel": audit_channel,
            "sensitivity_class": sensitivity_class,
            "recipient_id": recipient_id,
            "masking_policy_summary": (
                "platform default — customer-supplied + own-inspection "
                "findings labelled by source field"
            ),
            "egress_timestamp_utc": timestamp,
            "pre_flight_checklist_completed": bool(pre_flight_checklist_completed),
            "signed_url_expires_at_utc": upload.expires_at_utc if upload else "",
            "s3_bucket": upload.bucket if upload else "",
            "s3_region": upload.region if upload else "",
            "webhook_status_code": (
                webhook_result.status_code if webhook_result else None
            ),
            "webhook_idempotency_key": (
                webhook_result.idempotency_key if webhook_result else ""
            ),
            "cloud_publish_status_code": (
                findings_publish_result.status_code
                if findings_publish_result else None
            ),
            "cloud_publish_idempotency_key": (
                findings_publish_result.idempotency_key
                if findings_publish_result else ""
            ),
            "cloud_publish_skipped_reason": findings_publish_skip_reason,
        },
    )

    return ShipResult(
        channel=channel,
        upload=upload,
        email=email_result,
        artifacts=tuple(str(p) for p in artifacts),
        customer_slug=customer_slug,
        sensitivity_class=sensitivity_class,
        egress_timestamp_utc=timestamp,
        webhook=webhook_result,
        findings_publish=findings_publish_result,
        findings_publish_skip_reason=findings_publish_skip_reason,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _resolve_artifacts(site_dir: Path) -> list[Path]:
    """Return [customer-portal.html, inspection-report.pdf] — HTML
    required, PDF best-effort."""
    deliverable_dir = site_dir / "deliverable"
    if not deliverable_dir.is_dir():
        raise ValueError(
            f"ship: no deliverable/ directory under {site_dir} — "
            "run tnv.report + tnv.customer_portal first"
        )
    htmls = sorted(deliverable_dir.glob(_HTML_GLOB))
    if not htmls:
        raise ValueError(
            f"ship: no {_HTML_GLOB} in {deliverable_dir}"
        )
    out: list[Path] = [htmls[0]]
    pdfs = sorted(deliverable_dir.glob(_PDF_GLOB))
    if pdfs:
        out.append(pdfs[0])
    return out


def _read_customer_toml(customer_dir: Path) -> dict:
    path = customer_dir / "customer.toml"
    if not path.is_file():
        raise ValueError(f"ship: customer.toml not found at {path}")
    with open(path, "rb") as f:
        return tomllib.load(f)


def _read_site_toml(site_dir: Path) -> dict:
    path = site_dir / "site.toml"
    if not path.is_file():
        return {}
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError:
        return {}


def _extract_recipient(customer: dict) -> str:
    contacts = customer.get("contacts", {}) or {}
    primary = contacts.get("primary", {}) or {}
    email = (primary.get("email") or "").strip()
    if not email:
        raise ValueError(
            "ship: customer.toml [contacts.primary].email is required for "
            "the email channel"
        )
    return email


def _load_cmms_summary(site_dir: Path) -> dict:
    """Best-effort summary.json read for the CMMS webhook payload.

    Empty dict on any failure — the webhook still POSTs with
    zero-valued summary metrics so the customer's CMMS work order
    is created (and the operator sees a clear "no findings on this
    inspection" payload, which is itself a useful signal).
    """
    import json
    path = site_dir / "analysis" / "summary.json"
    if not path.is_file():
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _load_cmms_anomalies(site_dir: Path) -> list[dict]:
    """Best-effort anomalies.json read. Empty list on any failure
    so an empty-inspection webhook still POSTs cleanly."""
    import json
    path = site_dir / "analysis" / "anomalies.json"
    if not path.is_file():
        return []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


# ---------------------------------------------------------------------------
# ADR-0033 PR-4: "publish to our own SaaS" step
# ---------------------------------------------------------------------------


def _load_detect_summary(site_dir: Path) -> dict:
    """Best-effort ``analysis/detect_summary.json`` read — the publishability
    verdict for the run. Empty dict when missing/unreadable; the caller
    treats an empty dict as "cannot verify publishability" and skips cloud
    publish rather than guessing."""
    import json
    path = site_dir / "analysis" / "detect_summary.json"
    if not path.is_file():
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _load_solar_detections(site_dir: Path) -> list[dict]:
    """Best-effort ``analysis/solar_detections.json`` read — the
    per-detection provenance (``detection_id`` / ``model_version`` / ...)
    joined against ``anomalies.json`` in :func:`tnv.delivery.saas.build_findings_envelope`.
    Empty list on any failure; a join that finds nothing just yields findings
    with an empty ``model_version`` (see ``tnv/delivery/saas.py`` docstring),
    not a crash."""
    import json
    path = site_dir / "analysis" / "solar_detections.json"
    if not path.is_file():
        return []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


def _resolve_cloud_inspection_id(site: dict) -> str:
    """The cloud-side ``Inspection`` id this site's findings publish
    against.

    Resolution order: ``site.toml``'s ``[cloud].inspection_id`` (a NEW
    block — no prior site.toml on this repo carries one; ADR-0033 PR-4
    introduces it), falling back to the ``$TNV_CLOUD_INSPECTION_ID`` env var
    (useful for a script driving many sites against one inspection, or for
    an operator who hasn't wired the per-site TOML value yet).

    There is currently no automated way for the edge to *learn* this id
    (e.g. by calling a cloud "create inspection" endpoint first) — an
    operator must populate it by hand today. Flagged as a gap in the PR-4
    report; ``ship()`` treats an unresolved id as a skip, not an error, so
    existing delivery flows are unaffected until an operator opts in.
    """
    cloud_block = site.get("cloud") if isinstance(site.get("cloud"), dict) else {}
    from_toml = str(cloud_block.get("inspection_id") or "").strip()
    if from_toml:
        return from_toml
    return os.environ.get(_ENV_CLOUD_INSPECTION_ID, "").strip()


def _publish_findings_to_cloud(
    *,
    site_dir: Path,
    site: dict,
    cloud_cfg: dict,
    cloud_url: str,
    site_id: str,
    timestamp: str,
) -> tuple[WebhookResult | None, str]:
    """Best-effort "publish to our own SaaS" step (ADR-0033 D4).

    Returns ``(result, skip_reason)``. ``result`` is ``None`` when the step
    was skipped before any POST was attempted (unpublishable run / missing
    detect_summary / no inspection_id resolved); ``skip_reason`` is a short
    machine-readable string in that case, else ``""``.

    Unlike the ``cmms_webhook`` channel (a customer-chosen delivery path
    that must succeed for ``ship()`` to report success), this step runs
    *alongside* whichever channel is primary and never raises on a failed
    POST — a dashboard-sync failure must not block the customer's
    PDF/link/webhook delivery. The failure is still visible: it's returned
    on ``ShipResult.findings_publish`` (``success=False`` +
    ``status_code``/``error``) and folded into the audit log entry, so the
    operator can see + re-run it without the primary channel having failed.
    """
    detect_summary = _load_detect_summary(site_dir)
    if not detect_summary:
        logger.info(
            "ship: no analysis/detect_summary.json found under %s; "
            "skipping cloud publish", site_dir,
        )
        return None, "no_detect_summary"

    if bool(detect_summary.get("unpublishable")):
        logger.warning(
            "ship: run is unpublishable (%s); skipping cloud publish",
            detect_summary.get("unpublishable_reasons"),
        )
        return None, "unpublishable"

    inspection_id = _resolve_cloud_inspection_id(site)
    if not inspection_id:
        logger.warning(
            "ship: [delivery.cloud_publish].url is configured but no "
            "inspection_id resolved (site.toml [cloud].inspection_id or "
            "$%s) — skipping cloud publish", _ENV_CLOUD_INSPECTION_ID,
        )
        return None, "no_inspection_id"

    anomalies = _load_cmms_anomalies(site_dir)
    solar_detections = _load_solar_detections(site_dir)

    findings_idempotency_key = make_idempotency_key(site_id, timestamp)
    envelope = build_findings_envelope(
        detect_summary,
        anomalies,
        solar_detections,
        idempotency_key=findings_idempotency_key,
        generated_at_utc=timestamp,
        include_thumbnails=bool(cloud_cfg.get("include_thumbnails", False)),
    )

    # Auth note (see tnv/delivery/saas.py module docstring, ADR-0033
    # PR-4a): post_to_webhook always signs the body — as of PR-4a that
    # X-Terranova-Signature is what the receiver verifies when the cloud's
    # EDGE_INGEST_SHARED_SECRET is configured (the true service-token
    # path). The Authorization header below is also sent, unconditionally,
    # so a cloud that hasn't opted into the service-token path still
    # authenticates this call via the pre-existing Bearer path (a
    # role-appropriate platform user's token, or dev-<email> in dev).
    token = str(cloud_cfg.get("secret") or "")
    extra_headers = cloud_cfg.get("extra_headers")
    extra_headers = dict(extra_headers) if isinstance(extra_headers, dict) else {}
    if token and "Authorization" not in extra_headers:
        extra_headers["Authorization"] = f"Bearer {token}"
    timeout_seconds = float(cloud_cfg.get("timeout_seconds") or DEFAULT_TIMEOUT_SECONDS)

    url = build_findings_url(cloud_url, inspection_id)
    result = post_to_webhook(
        url,
        envelope,
        secret=token,
        timeout_seconds=timeout_seconds,
        extra_headers=extra_headers or None,
        idempotency_key=findings_idempotency_key,
    )
    if not result.success:
        logger.error(
            "ship: cloud publish POST to %s failed (status=%s error=%r); "
            "primary delivery channel is unaffected",
            url, result.status_code, result.error,
        )
    return result, ""
