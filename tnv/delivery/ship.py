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
* The shared value that authenticates this ship() call to the cloud —
  resolved by :func:`tnv.delivery.credentials.resolve_cloud_publish_secret`
  from the machine-local ``~/.tnv/delivery.toml`` (``customers/`` is
  version-controlled, so the secret must NOT live in ``customer.toml``;
  a value there still works but warns). As of ADR-0033 PR-4a this is the
  intended **HMAC service-token secret** (matches the cloud's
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
  — the target cloud ``Inspection`` id. **ADR-0033 PR-4b**: when neither is
  set, the edge now auto-resolves it via
  ``POST /api/v1/inspections/resolve`` (using ``site.toml``'s
  ``[detect].site_id`` + ``[detect].mission_id`` as the
  ``(site_id, external_ref)`` idempotency key the cloud DB enforces) and
  caches the result back into ``site.toml``'s ``[cloud]`` block — an
  operator no longer has to populate it by hand. See
  ``_resolve_and_cache_inspection_id`` below.

Gated on publishability (ADR-0033 D1): skipped, not sent, when
``analysis/detect_summary.json`` says ``unpublishable``. Never raises —
a cloud-publish failure surfaces on ``ShipResult.findings_publish`` /
the audit log but does not fail the primary channel's delivery.
"""

import json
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
from tnv.delivery.credentials import resolve_cloud_publish_secret
from tnv.delivery.email import EmailResult, send_email
from tnv.delivery.s3_link import UploadResult, upload_and_sign
from tnv.delivery.sensitivity import (
    infer_vertical_from_structure,
    resolve_domain_for_site,
    resolve_sensitivity_class_for_site,
)
from tnv.delivery.saas import (
    build_findings_envelope, build_findings_url, build_resolve_url,
)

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


#: Classes that permit routing to the cloud API (`tnv.ai.client`). An explicit
#: override may not move a site INTO this set.
_CLOUD_ELIGIBLE_CLASSES = frozenset({"public", "farmer_confidential"})

#: Classes carrying a regulatory handling duty - BCSI (NERC CIP-011) and CEII.
_RESTRICTED_CLASSES = frozenset({"BCSI", "CEII"})



#: The operator GUI stores a delivery PREFERENCE per customer
#: (`terranova_operator.services.customer_write.DELIVERY_METHOD_CHOICES`); this
#: maps it to the channel `ship()` actually performs.
#:
#: 🔴 UNTIL 2026-09-09 NOTHING READ THAT PREFERENCE. `[delivery].method` was
#: written by the GUI, displayed back, and never consulted at ship time — the
#: channel came only from `--channel`. So a customer configured for
#: `secure-link` would be emailed if the operator typed `--channel email`, and
#: the stored setting was decorative. Same shape as `[masking]` being inert
#: (#808/#809) and `--sensitivity` defaulting past the site (#810).
#:
#: ⚠️ The two vocabularies were never the same words: the GUI says
#: `secure-link`, the shipper says `signed_link`. A mapping is therefore
#: REQUIRED, not a convenience — and it must be TOTAL, which
#: `test_delivery_method_mapping.py` enforces against the GUI's own list.
_METHOD_TO_CHANNEL: dict[str, str] = {
    # Our bucket, our signed URL.
    "secure-link": "signed_link",
    # The CUSTOMER's bucket — same code path; `[delivery].customer_s3_bucket`
    # is what differs, not the mechanism.
    "customer-s3": "signed_link",
    "email": "email",
}

#: ⛔ Methods the platform CANNOT perform, mapped explicitly rather than left to
#: fall through. `usb` is a physical handover: there is no channel, and
#: silently picking one would send a customer's data over the network when the
#: operator's recorded intent was to hand them a drive.
_METHODS_NOT_SHIPPABLE: dict[str, str] = {
    "usb": (
        "physical handover on removable media. The platform cannot perform "
        "this; copy the deliverable to the drive and record the handover. "
        "Pass --channel explicitly if you intend to send it over the network "
        "instead."
    ),
}


def resolve_channel(customer: dict, explicit: "str | None" = None) -> str:
    """The channel to ship on: the operator's explicit choice, else the
    customer's stored preference.

    ⛔ FAILS CLOSED. An unrecognised or unshippable method RAISES rather than
    defaulting to anything — picking a channel on a customer's behalf is
    choosing how their data leaves the building.
    """
    if explicit:
        return explicit
    method = str((customer.get("delivery", {}) or {}).get("method") or "").strip()
    if not method:
        raise ValueError(
            "ship: no --channel given and customer.toml has no "
            "[delivery].method to fall back on"
        )
    if method in _METHODS_NOT_SHIPPABLE:
        raise ValueError(
            "ship: this customer's delivery method is %r — %s"
            % (method, _METHODS_NOT_SHIPPABLE[method])
        )
    try:
        return _METHOD_TO_CHANNEL[method]
    except KeyError:
        raise ValueError(
            "ship: customer.toml [delivery].method=%r has no channel mapping. "
            "Known methods: %s. Pass --channel explicitly to override."
            % (method, ", ".join(sorted(
                list(_METHOD_TO_CHANNEL) + list(_METHODS_NOT_SHIPPABLE))))
        ) from None


def ship(
    site_dir: Path,
    customer_dir: Path,
    *,
    channel: "str | None" = None,
    pre_flight_checklist_completed: bool,
    sensitivity_class: str | None = None,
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
        🔴 ``None`` means RESOLVE IT FROM THE SITE, and that is the
        default because "override at the call site" was the previous
        instruction and **no call site ever did**. The only caller,
        ``tnv/delivery/cli.py``, defaulted the flag to
        ``"farmer_confidential"``, so every substation egress was recorded as
        non-BCSI and every methane egress as non-CEII - in the audit log that
        is the NERC CIP evidence trail. A safe default that depends on every
        caller remembering to change it is not a default.

        An explicit value still wins, EXCEPT that a cloud-eligible class
        (``public`` / ``farmer_confidential``) is REFUSED on a site that
        resolves to ``BCSI`` or ``CEII``. Overriding upward is the operator's
        call; overriding downward reinstates the exact defect.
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
    # Resolve BEFORE anything else touches the artefacts: choosing the
    # channel decides how a customer's data leaves, so it must fail
    # before an upload or a send is attempted, not during one.
    channel = resolve_channel(customer, channel)
    site = _read_site_toml(site_dir)

    customer_slug = (
        (site.get("customer", {}) or {}).get("slug")
        or (customer.get("identity", {}) or {}).get("slug")
        or customer_dir.name
    )
    site_id = (site.get("site", {}) or {}).get("short_id", site_dir.name)
    mission_id = (site.get("flight", {}) or {}).get("date", "")
    # 🔴 `[identity].vertical` IS ABSENT FROM EVERY site.toml THE GUI HAS
    # EVER WRITTEN (checked: all 20 in `sites/`, `example-substation`
    # included), so this fell to "solar" and stamped `domain: solar` on a
    # SUBSTATION egress. Same missing key, same wrong direction, one field
    # over from the sensitivity class below - fixing only one of the two
    # labels on a single audit record would leave the record wrong.
    vertical = (site.get("identity", {}).get("vertical")
                or infer_vertical_from_structure(site)
                or "solar")

    resolved_class = resolve_sensitivity_class_for_site(site)
    if sensitivity_class is None:
        sensitivity_class = resolved_class
    elif (resolved_class in _RESTRICTED_CLASSES
            and sensitivity_class in _CLOUD_ELIGIBLE_CLASSES):
        # ⛔ HARD REFUSAL, not a warning. The audit log is the compliance
        # record; writing a downgraded class into it is the failure this
        # function exists to stop.
        raise ValueError(
            "refusing to ship: site resolves to sensitivity_class %r but %r "
            "was requested, which is cloud-eligible. Overriding upward is "
            "allowed; overriding downward is not."
            % (resolved_class, sensitivity_class))

    delivery = customer.get("delivery", {}) or {}
    bucket = (delivery.get("customer_s3_bucket") or "").strip()
    key_prefix = (delivery.get("customer_s3_path") or "").strip()
    ttl_days = int(delivery.get("secure_link_ttl_days") or 7)

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    upload: UploadResult | None = None
    email_result: EmailResult | None = None
    webhook_result: WebhookResult | None = None

    # 🔴 SAY SO WHEN THE CUSTOMER RECORD NAMES NOBODY REACHABLE.
    #
    # `_extract_recipient` raises on a missing `[contacts.primary].email` — but
    # ONLY on the `email` channel. A `secure_link` or `cmms_webhook` ship never
    # calls it, so a customer with no contact address at all is invisible on
    # those paths.
    #
    # ⚠️ Measured 2026-09-08 on `customers/permian/`: both contacts present
    # BY NAME with every email field empty, on the customer who has received
    # the only deliverable in the platform's history. The `deliverable.egressed`
    # record for a secure-link ship then carries the S3 BUCKET as its
    # `recipient_id` — so the compliance trail cannot say which human received
    # a customer's data.
    #
    # ⛔ A WARNING, NOT A REFUSAL. A secure-link ship genuinely does not need
    # an address to function: the operator sends the link themselves. Blocking
    # it would stop a working delivery over a record-keeping gap. But the gap
    # is real and must not be silent.
    if not (((customer.get("contacts", {}) or {}).get("primary", {}) or {})
            .get("email") or "").strip():
        logger.warning(
            "customer %r has no [contacts.primary].email — this ship will "
            "record %r as its recipient in the audit trail rather than a "
            "person. Add the address to customers/%s/customer.toml.",
            customer_slug, channel, customer_slug,
        )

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
        # 🔴 PUBLISHABILITY GATE. Owner decision 2026-08-30.
        #
        # This channel reads `analysis/` directly and POSTs, so it is the one
        # delivery path that never touches `deliverable/` and therefore never
        # inherited the directory routing that protects the others: after the
        # portal fix an unpublishable run leaves `deliverable/` empty and the
        # email and signed_link channels fail at `_HTML_GLOB`. This one sailed
        # past, raising a work order per anomaly in the customer's maintenance
        # system for a run the platform had classified as undeliverable.
        #
        # ⚠️ It RAISES rather than skipping, unlike `_publish_to_cloud`, and the
        # difference is deliberate: that step is best-effort and runs ALONGSIDE
        # the primary channel, while this IS the primary channel -- a
        # customer-chosen path that must succeed for `ship()` to report success.
        # A silent skip here would return success having delivered nothing,
        # which is the failure path producing the value that means fine.
        _ds = _load_detect_summary(site_dir)
        if bool(_ds.get("unpublishable")):
            raise ValueError(
                "ship: run is unpublishable, so the CMMS webhook is refused - "
                "it would raise work orders in the customer's maintenance "
                "system for findings the platform will not stand behind. "
                "Reasons: %s"
                % (_ds.get("unpublishable_reasons") or "unrecorded",))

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
        # ⛔ ONE RESOLVER, shared with `tnv screening --package`. This was an
        # inline expression and the second egress path grew its own, subtly
        # different, copy. See `resolve_domain_for_site`.
        domain=resolve_domain_for_site(site),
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
    """The site's declared identity, for the delivery record.

    🔴 SWALLOWING THE PARSE ERROR MISATTRIBUTED THE SHIPMENT. This returned
    ``{}`` on a decode error, and the caller then falls back to DIRECTORY NAMES
    for ``customer_slug``, ``site_id`` and ``mission_id``. Those look like real
    values, so a delivery to a customer would be audited against identifiers the
    site never declared — silently, on the one record that says who received
    what. On a BCSI/CEII job that is a compliance artifact, not a cosmetic one.

    Absent still returns ``{}``: the caller has documented fallbacks for a site
    with no site.toml, and that is a different situation from one whose site.toml
    cannot be read.
    """
    path = site_dir / "site.toml"
    if not path.is_file():
        return {}
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(
            f"ship: {path} could not be parsed, so this site's customer, site "
            f"and mission identifiers cannot be established: {exc}. Refusing to "
            f"ship rather than record the delivery against directory names. "
            f"(A BOM written by PowerShell is the usual cause.)"
        ) from exc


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
    """Best-effort anomalies.json read, WITHHELD FINDINGS EXCLUDED.

    Empty list on any failure so an empty-inspection webhook still POSTs
    cleanly.

    🔴 The filter was missing here until 2026-08-30, and this is an OUTBOUND
    PUSH into the customer's maintenance system -- a work order per anomaly, not
    a file sitting in a directory. On block 087 it would have posted all 5,837
    records where the deliverable reports 3, including 4,286 monitor-tier
    findings the platform explicitly does not consider reportable.

    `tnv.report`, `tnv.customer_portal` and the YoY panel all filter; this was
    the fourth reader of the same file and the only one whose output leaves the
    building automatically.

    ⚠️ The publishability gate is SEPARATE and lives at the channel, not here:
    an unpublishable run refuses the whole webhook rather than posting a
    filtered subset of it (owner decision 2026-08-30). This filter still matters
    on a PUBLISHABLE run that legitimately withheld some findings -- mixed
    stages have been possible since 2026-08-06.
    """
    import json
    path = site_dir / "analysis" / "anomalies.json"
    if not path.is_file():
        return []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    return [a for a in data
            if isinstance(a, dict) and not a.get("withheld_from_deliverable")]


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
    """The already-known cloud-side ``Inspection`` id this site's findings
    publish against — the cheap, no-network lookup tried FIRST.

    Resolution order: ``site.toml``'s ``[cloud].inspection_id`` (populated
    either by hand, or — as of ADR-0033 PR-4b — automatically cached there
    by :func:`_resolve_and_cache_inspection_id` after a successful resolve
    handshake), falling back to the ``$TNV_CLOUD_INSPECTION_ID`` env var
    (useful for a script driving many sites against one inspection, or for
    an operator who hasn't wired the per-site TOML value yet).

    Returns ``""`` when neither is set — the caller
    (``_publish_findings_to_cloud``) then falls through to the PR-4b
    resolve handshake before giving up.
    """
    cloud_block = site.get("cloud") if isinstance(site.get("cloud"), dict) else {}
    from_toml = str(cloud_block.get("inspection_id") or "").strip()
    if from_toml:
        return from_toml
    return os.environ.get(_ENV_CLOUD_INSPECTION_ID, "").strip()


# ---------------------------------------------------------------------------
# ADR-0033 PR-4b: edge->cloud inspection handshake
# ---------------------------------------------------------------------------


def _build_resolve_payload(site: dict) -> dict | None:
    """Build the ``POST /inspections/resolve`` request body from
    ``site.toml``, or ``None`` when the required ``[detect]`` fields
    aren't present (an older site.toml, or a site that was never run
    through ``tnv detect``) — the caller treats ``None`` as "can't attempt
    the handshake at all," not a failure worth logging loudly.

    ``[detect].site_id`` is the cloud ``Site`` UUID (assigned when the
    site was onboarded); ``[detect].mission_id`` is the edge's own stable
    idempotency key for this flight — together they're the
    ``(site_id, external_ref)`` pair the cloud DB uniquely enforces
    (``uq_inspections_site_external_ref``), so re-resolving the same
    mission always lands on the same cloud Inspection row.
    """
    detect = site.get("detect") if isinstance(site.get("detect"), dict) else {}
    site_id = str(detect.get("site_id") or "").strip()
    mission_id = str(detect.get("mission_id") or "").strip()
    if not site_id or not mission_id:
        return None

    payload: dict = {"site_id": site_id, "external_ref": mission_id}
    flight = site.get("flight") if isinstance(site.get("flight"), dict) else {}
    pilot = str(flight.get("pilot") or "").strip()
    if pilot:
        payload["pilot_name"] = pilot
    aircraft = str(flight.get("aircraft") or "").strip()
    if aircraft:
        payload["drone_model"] = aircraft
    flight_date = str(flight.get("date") or "").strip()
    if flight_date:
        # site.toml stores a bare date (e.g. "2026-07-14"); the cloud
        # schema wants a full ISO 8601 datetime — midnight UTC is a
        # reasonable placeholder (the cloud record's `inspection_date`
        # is a rollup label, not used for anything time-of-day-sensitive).
        payload["inspection_date"] = f"{flight_date}T00:00:00Z"
    return payload


def _cache_cloud_inspection_id(site_dir: Path, inspection_id: str) -> None:
    """Persist the resolved id into ``site.toml``'s ``[cloud]`` block so
    future ``ship()`` calls for this site skip the resolve round-trip
    (``_resolve_cloud_inspection_id`` finds it there first next time).

    Best-effort + never raises: a failed write only means the NEXT
    ``ship()`` call re-resolves — idempotent on the cloud side via the DB
    unique constraint, so this is a performance optimization, not a
    correctness requirement. Atomic write (temp file + replace), matching
    the ``tnv.wizard`` convention (``tomli_w.dump`` into a sibling temp
    file, then ``Path.replace``) so a crash mid-write can't corrupt
    ``site.toml``.
    """
    path = site_dir / "site.toml"
    try:
        with open(path, "rb") as f:
            doc = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        logger.warning(
            "ship: could not read %s to cache the resolved inspection_id "
            "(next ship() will just re-resolve)", path,
        )
        return

    cloud_block = doc.get("cloud")
    if not isinstance(cloud_block, dict):
        cloud_block = {}
    cloud_block["inspection_id"] = inspection_id
    doc["cloud"] = cloud_block

    try:
        import tomli_w

        tmp_path = path.with_name(path.name + ".tmp")
        with open(tmp_path, "wb") as f:
            tomli_w.dump(doc, f)
        tmp_path.replace(path)
    except Exception:
        logger.exception(
            "ship: failed to write the resolved inspection_id back to %s "
            "(next ship() will just re-resolve)", path,
        )


def _resolve_and_cache_inspection_id(
    *, site_dir: Path, site: dict, cloud_cfg: dict, cloud_url: str,
) -> str:
    """The edge->cloud "resolve or create" handshake (ADR-0033 PR-4b):
    ``POST /api/v1/inspections/resolve`` with this site's
    ``(site_id, external_ref)`` pair, returning the cloud ``Inspection``
    id the cloud DB-uniquely resolved (create-or-get — never a duplicate,
    regardless of how many times this runs for the same mission).

    Returns ``""`` (never raises) when the handshake can't be attempted
    (missing ``[detect]`` fields) or fails (network error, non-2xx,
    unparseable body) — mirrors ``_publish_findings_to_cloud``'s posture
    end-to-end: a dashboard-sync problem must never block the customer's
    primary deliverable. On success, caches the id into ``site.toml``
    via :func:`_cache_cloud_inspection_id` so this only runs once per
    mission in the common case.

    Reuses the exact same transport + auth as the findings POST
    (``tnv.delivery.cmms.post_to_webhook``, the shared secret from
    :func:`~tnv.delivery.credentials.resolve_cloud_publish_secret`, and
    the ``[delivery.cloud_publish]``
    ``timeout_seconds``/``extra_headers`` config) — the cloud
    receiver accepts either the HMAC service-token signature this always
    sends, or the same ``Authorization: Bearer`` fallback, per
    ``require_role_or_service``.
    """
    resolve_payload = _build_resolve_payload(site)
    if resolve_payload is None:
        logger.info(
            "ship: site.toml [detect].site_id/mission_id not both set — "
            "cannot auto-resolve a cloud inspection_id this run",
        )
        return ""

    token = resolve_cloud_publish_secret(cloud_cfg)
    extra_headers = cloud_cfg.get("extra_headers")
    extra_headers = dict(extra_headers) if isinstance(extra_headers, dict) else {}
    if token and "Authorization" not in extra_headers:
        extra_headers["Authorization"] = f"Bearer {token}"
    timeout_seconds = float(cloud_cfg.get("timeout_seconds") or DEFAULT_TIMEOUT_SECONDS)

    url = build_resolve_url(cloud_url)
    result = post_to_webhook(
        url,
        resolve_payload,
        secret=token,
        timeout_seconds=timeout_seconds,
        extra_headers=extra_headers or None,
    )
    if not result.success:
        logger.warning(
            "ship: inspection-resolve handshake POST to %s failed "
            "(status=%s error=%r); skipping cloud publish this run",
            url, result.status_code, result.error,
        )
        return ""

    try:
        body = json.loads(result.body_excerpt) if result.body_excerpt else {}
    except json.JSONDecodeError:
        body = {}
    inspection_id = str(body.get("id") or "").strip() if isinstance(body, dict) else ""
    if not inspection_id:
        logger.warning(
            "ship: inspection-resolve handshake returned status=%s but no "
            "usable 'id' in the response body — skipping cloud publish "
            "this run",
            result.status_code,
        )
        return ""

    _cache_cloud_inspection_id(site_dir, inspection_id)
    return inspection_id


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
        # ADR-0033 PR-4b: no cached id (TOML or env var) — try the
        # edge->cloud handshake before giving up. Best-effort: any
        # failure here (missing [detect] fields, network error, bad
        # response) degrades to the same "no_inspection_id" skip the
        # pre-PR-4b code path always had; it never raises.
        inspection_id = _resolve_and_cache_inspection_id(
            site_dir=site_dir, site=site, cloud_cfg=cloud_cfg, cloud_url=cloud_url,
        )
    if not inspection_id:
        logger.warning(
            "ship: [delivery.cloud_publish].url is configured but no "
            "inspection_id resolved (site.toml [cloud].inspection_id, "
            "$%s, or the resolve handshake) — skipping cloud publish",
            _ENV_CLOUD_INSPECTION_ID,
        )
        return None, "no_inspection_id"

    anomalies = _load_cmms_anomalies(site_dir)
    solar_detections = _load_solar_detections(site_dir)

    findings_idempotency_key = make_idempotency_key(site_id, timestamp)
    # The site's own string size, so a `string_outage`'s module count matches
    # the kW it was priced at. Without it the envelope ships "1 affected
    # module" beside a whole string's power -- see
    # `tnv.delivery.saas.build_findings_envelope`.
    _loss_cfg = site.get("loss_model") if isinstance(
        site.get("loss_model"), dict) else {}
    envelope = build_findings_envelope(
        detect_summary,
        anomalies,
        solar_detections,
        idempotency_key=findings_idempotency_key,
        generated_at_utc=timestamp,
        include_thumbnails=bool(cloud_cfg.get("include_thumbnails", False)),
        default_string_size=_loss_cfg.get("default_string_size"),
    )

    # Auth note (see tnv/delivery/saas.py module docstring, ADR-0033
    # PR-4a): post_to_webhook always signs the body — as of PR-4a that
    # X-Terranova-Signature is what the receiver verifies when the cloud's
    # EDGE_INGEST_SHARED_SECRET is configured (the true service-token
    # path). The Authorization header below is also sent, unconditionally,
    # so a cloud that hasn't opted into the service-token path still
    # authenticates this call via the pre-existing Bearer path (a
    # role-appropriate platform user's token, or dev-<email> in dev).
    token = resolve_cloud_publish_secret(cloud_cfg)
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
