# `tnv.delivery`

Last-mile shipping for the customer-facing artifacts produced by
`tnv.report` (the inspection-report PDF) and `tnv.customer_portal`
(the single-file self-contained HTML).

Closes the gap the 2026-06-04 technician assessment flagged as the
single biggest missing surface — *"You generate a beautiful
self-contained `customer-portal.html` and then… what?"*

## Two channels (v1)

| Channel | What it does |
|---------|--------------|
| `signed_link` | Upload artifacts to S3, generate a pre-signed GET URL with TTL from `customer.toml`'s `[delivery].secure_link_ttl_days`. Returns the URL on stdout for the operator to drop into their reply. |
| `email` | SMTP send. *Link mode* if the customer has `[delivery].customer_s3_bucket` set — uploads to S3 first and pastes the URL in the body. *Attachment mode* if not — attaches the HTML directly (10 MB cap). |

SFTP and a real OIDC-authenticated customer portal are still
deferred — that's a follow-up arc when there's a real customer ask.

## Credentials

Never logged, never written to disk, never reflected in audit log
details.

* **AWS** — boto3's default credential chain: env vars
  (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` / `AWS_SESSION_TOKEN`),
  `~/.aws/credentials`, `AWS_PROFILE`, instance profile.
* **SMTP** — env vars only:
  * `TNV_SMTP_HOST` — e.g. `smtp.office365.com`
  * `TNV_SMTP_PORT` — 587 (STARTTLS) or 465 (SMTPS)
  * `TNV_SMTP_USER`
  * `TNV_SMTP_PASSWORD`
  * `TNV_SMTP_FROM` — the `From:` header

## Audit

Every successful shipment writes one `deliverable.egressed` event
to the site's audit log at `<site>/analysis/audit_log.jsonl`. This
is the existing DLP-framework event type — same retention class as
`cloud_service.enabled` / `external_review.finding_remediated` /
`dependency.cve_found` / `change.merged` (life-of-platform per
regulator-audit-trail floor).

Details captured:

* `deliverable_path` — local path to the primary artifact
* `channel` — `customer_portal` (S3 signed link) or `email`
* `sensitivity_class` — `farmer_confidential` default; override per
  vertical (`BCSI` for substation, `CEII` for utility)
* `recipient_id` — S3 bucket name for signed-link, customer email
  for email channel
* `masking_policy_summary` — provenance discipline note (customer
  vs own-inspection findings stay labelled)
* `egress_timestamp_utc`
* `pre_flight_checklist_completed` — operator confirms the eight-
  item DLP-framework pre-flight egress checklist before shipping
* `signed_url_expires_at_utc` / `s3_bucket` / `s3_region` for
  signed-link runs

## Strict-mode failures

Unlike `tnv.audit_log.emit` (which never raises so the platform
can't take down a pipeline), delivery is strict — a real send
failure raises so the operator sees it. The asymmetric risk: a
missing audit entry is recoverable; a silent send failure means
the customer doesn't get the report and we don't know.

## CLI

```
python -m tnv.delivery ship \
    --site     sites/acme-block-a-2026-06-15/ \
    --customer customers/acme/ \
    --channel  email \
    --pre-flight-checklist-completed
```

The `--pre-flight-checklist-completed` flag is the audit witness
that the operator ran the eight-item DLP-framework checklist
(`compliance/frameworks/data_leakage_prevention.md` §4) before
shipping. Without the flag, the audit entry records the egress as
un-checklisted — useful as evidence of the gap, but not the
posture you want for a real shipment.

## Pinning

* `boto3==1.35.36` — Apache 2.0, MIT-style usage permitted.
* No SMTP dep — stdlib `smtplib` + `email`.
