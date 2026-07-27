# Audit log & record retention — TerranovaDrones Inspection Platform

Audit date: 2026-05-22
Owner: `compliance` agent
Status: scaffold reference. Numbers below are platform defaults; per-tenant
overrides via the Tenant Annex to the DPA.

This document is what a utility / operator legal team will want when they
ask "show me your audit trail". It is also the cross-reference for every
domain's model-card "Regulatory note" section.

**Operator-side monitoring posture**: see
`compliance/frameworks/monitoring_activities.md` (v1.0, 2026-05-23) for
the per-event-class routing matrix (one row per
`KNOWN_EVENT_TYPES` member), the operator-side ingestion procedure
(file-tailing agent → operator IT team's chosen monitoring backend),
the seven-row acceptable monitoring-tool inventory (Splunk / Datadog /
Microsoft Sentinel / Elastic Stack / Grafana Loki / Wazuh / Sumo
Logic), and the six-rule alert-rule starter library. The retention
classes documented in this file (10 years for audit-log entries;
≥3 years for `data.destroyed` per CIP-011-3 R2; life-of-platform for
the seven lifecycle-bound events) are the SOURCE-SIDE retention floor;
the SIEM-side retention MUST NOT be shorter than the source per the
monitoring framework's Section 3.6 retention alignment.

## Implementation status — as-shipped vs. planned (read this first)

> **Accuracy note (2026-07-26, gap-review C7).** This document describes
> the platform's *target* audit-log design. Two audit surfaces ship
> today; a third set of controls is **planned but NOT yet implemented**.
> Do not represent the planned controls to a customer as current fact.
>
> **What ships today:**
> - **Platform-local structured log** — `<site_dir>/analysis/audit_log.jsonl`,
>   written by `tnv/audit_log.py::emit()`. Genuinely **append-only**
>   (opened in `"a"` mode, one atomic `write()` per line, `flush()` after
>   every event, never seeked/overwritten; contract locked by
>   `tests/test_invariants.py`). See "Structured audit log" below. This
>   log is **NOT cryptographically signed** — its tamper-evidence is
>   append-only-file + git-history + operator-SIEM ingestion, not an HMAC
>   chain.
> - **SaaS mutation audit table** — the Postgres `audit_log` table
>   (`terranova/backend/app/db/models.py::AuditLog`), populated by
>   `AuditMiddleware` on authenticated **POST/PATCH/DELETE** to
>   `/api/v1/…`. Columns: timestamp, organization_id, user_id,
>   actor_type/label, method, path, resource_type/id, action,
>   status_code, request_id, and a JSONB `extra` (currently written
>   empty `{}`). Reads (GET) are **not** audited; the table has **no
>   signature, no data_classification, and no before/after-state
>   columns**, and append-only is **not** enforced at the schema level
>   (no trigger / no `REVOKE UPDATE,DELETE`).
>
> **Planned — NOT yet implemented (tracked follow-up):** the `signature`
> (HMAC / hash-chain) field; `data_classification`, `resource_class`,
> `before_state`/`after_state` on the SaaS table; the `access` /
> `classification_change` event taxonomy on the SaaS table; per-access
> (read/GET) logging for BCSI/CEII resources; schema-level write-once
> enforcement; and the daily WORM snapshot to an S3 Object Lock bucket +
> Glacier archive. Rows and prose below that mention these are the
> **target state**; they are flagged inline as *(planned)* where they
> assert a specific capability.

## What gets logged

The *target* audit-log entry (planned schema — see the status note above
for which fields ship today) records, for every operation that touches
Tenant data:

- `event_id` (UUID v4)
- `event_timestamp_utc` (ISO 8601 UTC)
- `tenant_id`
- `site_id`
- `mission_id` (when applicable)
- `actor_principal` (user / service account / sub-vendor)
- `actor_ip` (when applicable)
- `event_type` (one of `access` / `mutate` / `export` / `delete` /
  `classification_change` / `model_promote` / `incident`)
- `resource_class` (one of: `mission_record`, `detection_record`,
  `model_artifact`, `extraction_artifact`, `classification_label`,
  `provenance_record`, `customer_pii`)
- `data_classification` (the classification of the touched resource:
  `public` / `internal` / `client-confidential` / `BCSI` / `CEII` /
  `farmer_confidential` / `aggregated_anonymized`)
- `before_state` and `after_state` (for mutating events, JSON-diff) —
  *(planned; the shipped SaaS table stores an empty JSONB `extra`)*
- `signature` (HMAC / hash-chain tag over the entry, for cryptographic
  tamper-evidence) — *(planned; no signature is computed or stored on
  either audit surface today)*

The audit log lives in a dedicated database/table (`audit_log`). The
**append-only** intent — no row updated in place; corrections emitted as
new entries — is honoured **by convention** in the application code
today (the middleware only ever INSERTs). Schema-level write-once
enforcement (a trigger or `REVOKE UPDATE,DELETE`) is *(planned)*, not yet
in place. The platform-local `audit_log.jsonl` (see below) is
append-only by file semantics.

## What gets retained, and for how long

| Record type                                  | Minimum retention | Citation / driver |
|----------------------------------------------|-------------------|-------------------|
| FAA Part 107 mission record (flight log, LAANC ref, waiver refs) | **3 years** | Platform policy; aligns with operational practice for FAA airspace-review records (Part 107 does not codify a single retention duration) |
| Drone maintenance / airworthiness records    | **Aircraft service life** | Platform policy; mirrors manned-aviation 14 CFR Part 91 maintenance recordkeeping practice |
| Remote Pilot Certificate, recurrent training | **As long as the pilot operates** | Platform policy |
| Substation imagery classified BCSI / CEII (detection records, extraction artifacts) | **Per Tenant CIP-011 / CIP-008 schedule; platform default = 3 years minimum** | NERC CIP-011-3; 18 CFR § 388.113 |
| Substation imagery access log entries        | **6 years** | NERC CMEP audit cycle (6-year lookback) |
| EPA OOOOb methane detection records (supporting evidence for any third-party notification) | **5 years minimum, recommend 7** | 40 CFR 60.5420b operator recordkeeping requires ≥ 5 years; platform retains for the longest of operator's policy and 7 years |
| EPA OOOOb super-emitter notification supporting evidence | **7 years** | Platform policy; covers OOOOb 5-year recordkeeping plus a safety margin for enforcement statute of limitations |
| PHMSA 49 CFR 192 leak survey records         | **5 years** | 49 CFR 192.709 (records of tests and inspections, varies by record type 5 years - life of pipeline) |
| Solar PV thermal inspection records (warranty evidence) | **Module warranty period (typ. 25-30 years)** | Module manufacturer warranty terms; tenant-specific |
| Agriculture `farmer_confidential` data       | **12 months operational; 7 years where USDA RMA crop insurance references** | Tenant DPA; USDA RMA recordkeeping handbook practice |
| Agriculture `aggregated_anonymized` data     | **Per tenant agreement, indefinite by default** | Platform policy |
| Model version provenance (model card + training-data manifest + eval metrics) | **Aircraft-style: life of every detection backed by that model** | Platform policy; cv-ml agent working agreement #4 (model version + CRS recorded with every artifact) |
| Detection records (cross-domain)             | **7 years minimum** | Platform policy; supports any of the regulator-side retention horizons above |
| `data_classification_change` audit entries   | **10 years** | Platform policy; classification changes are high-sensitivity events that need a long lookback |
| Incident response records                    | **7 years** | Platform policy; aligns with ISO/IEC 27001 A.16 recommendations |
| Audit log entries themselves                 | **10 years**; append-only *(cryptographic immutability / tamper-evidence is planned — see status note)* | Platform policy; supports any of the regulator-side retention horizons |

## Where the records live

- **Audit log (`audit_log` table)**: PostgreSQL. Today rows are
  INSERT-only by application convention (the middleware never updates or
  deletes). *(Planned:* schema-level write-once enforcement; a daily WORM
  (write-once-read-many) snapshot to an S3 Object Lock bucket in the
  Tenant's data-residency region; Glacier deep-archive after 1 year hot
  retention. None of these are implemented yet — the table is a standard
  PostgreSQL table with no Object Lock / Glacier tier behind it.)*
- **Detection records (`detection` table)**: PostGIS. Per-tenant
  schema isolation. Soft-delete only; hard-delete only on tenant
  termination per DPA §9.
- **Model artifacts**: S3 with versioned object keys; each model card
  references the exact S3 key set used for training + eval.
- **Mission records**: per-mission directory under `missions/<site>/`;
  see `flight-ops` agent.

## Structured audit log (audit_log.jsonl)

Added 2026-05-22 (fourth follow-up to the regulatory threshold audit).
This section describes the **platform-local** structured audit log that
runs alongside (not as a replacement for) the database-tier `audit_log`
table described above.

### File location

```
<site_dir>/analysis/audit_log.jsonl
```

Where `<site_dir>` is the tenant-scoped site directory (e.g.
`sites/<slug>-<YYYY-MM-DD>/`). The file is under `analysis/`, which the
orchestrator (`tnv/<domain>.py::run()`) creates at the start of every
pipeline run. The JSONL file inherits the tenant-scoped path, so no
cross-tenant audit log is possible by construction.

### Schema (per event, one JSON object per line)

```json
{
    "schema_version": 1,
    "timestamp_utc": "<ISO 8601 with timezone offset>",
    "event_type": "<dotted.name from KNOWN_EVENT_TYPES>",
    "severity": "<info|notice|warning|error|critical>",
    "tenant_id": "<str>",
    "site_id": "<str>",
    "mission_id": "<str>",
    "domain": "<methane|solar|substation|agriculture|frontend|platform>",
    "actor": "<who-or-what triggered the event>",
    "details": { "...event-specific payload..." }
}
```

No PII, no geometry bytes, no image bytes, no full detection records are
permitted in `details`. Allowed: detection IDs, model_versions,
classification strings, file paths, counts, flag names.

### Append-only semantics

The file is opened in `"a"` (append) mode for every `emit()` call.
Each event is serialised to a single JSON string before writing; the
entire `(serialised + "\\n")` is written in one `write()` call.
`flush()` is called immediately after every write. The file is NEVER
seeked, compacted, or overwritten by the logger module. Rotation (if
needed) must be performed by a separate function that itself emits an
audit-log entry recording the rotation.

### Retention

Mirrors the existing per-domain detection-JSON retention policy since
the file lives in the same tenant-scoped `analysis/` directory:

- Minimum **10 years** (same as the `audit_log` table entries above).
- The `nerc_cip.classification_change` events inherit the
  **10-year** classification-change retention.
- The `review.state_changed` events inherit the **7-year** detection-
  record retention minimum.

### Registered event types

The 11 compliance-approved event types are listed in
`tnv/audit_log.py::KNOWN_EVENT_TYPES`. New event types may be emitted
by future code paths; the logger writes them with a `logger.warning`
but does not reject them (forward-compatible).

The 11th event type — `data.masked` — was added on 2026-05-22 by the
A.8.11 data-masking module (`tnv/masking.py`). It is emitted once per
output file (XLSX, KML, GeoJSON, HTML report, review-state sidecar copy)
whenever a non-noop masking policy is applied at export time. Retention
class: **same as `deliverable.written`** (deliverable artefacts), because
the `data.masked` event describes what was done to a deliverable at the
moment of its creation. Minimum **10 years** alongside the audit-log
itself (the `data.masked` event is part of the audit log).

The 12th event type — `ingest.exif_scrubbed` — was added on 2026-05-22
by the EXIF deny-list scrub module (`tnv/ingest_scrub.py`). It is emitted
once per raw JPEG file processed by `scrub_directory()`, recording which
deny-list tags were found and stripped, the SHA-256 of the source and
scrubbed output files, and the file sizes before/after. Retention class:
**same as `data.masked`** (preventive control audit witness). The
`ingest.exif_scrubbed` event is the forensic record that allows a reviewer
to replay the audit log and verify the EXIF scrub occurred before the
file entered the platform's working scope. Minimum **10 years** alongside
the audit-log itself.

The 13th event type — `audit_log.exported_masked` — was added on 2026-05-22
by the audit-log export masker (`tnv/masking.py::mask_audit_log_file`). It is
emitted once per `mask_audit_log_file()` call from
`frontend/app.py::_do_generate_report`, recording that the audit log was
bundled into a customer-deliverable as a masked copy. The `details` payload
carries the counts of lines read, lines masked, and lines skipped due to
parse errors, plus a `policy_summary` with the witness hash of the delivery
salt (the clear-text salt is never logged). Retention class: **same as
`data.masked`** (10 years). The source `audit_log.jsonl` is NEVER modified
by this operation — it remains the platform's permanent, append-only audit
trail per working agreement #6 and ISO A.5.28.

The 14th event type — `data.destroyed` — was added on 2026-05-22 by the
A.8.10 destruction-certificate + operator scheduled-deletion procedure
deliverable (`compliance/agreements/destruction_certificate_template.md` +
`compliance/runbooks/operator_scheduled_deletion_procedure.md`). It is
emitted **once per artefact destroyed** by the operator-side procedure
(the platform records via the audit log; the operator executes the
destruction on the underlying media). Severity = `notice`. The `details`
payload carries `artefact_path`, `sha256_before_destruction`, `bytes`,
`medium` (one of `magnetic_hdd` / `ssd_nand` / `removable_media` /
`optical_media` / `cloud_backup` / `operator_laptop_inplace`), `method`
(one of `clear` / `purge` / `destroy` per NIST SP 800-88 Rev 1 Section 2),
`method_specific` (the actual tool/command invoked), `verification_method`,
`destruction_trigger` (e.g., `contract_termination`, `ccpa_request`,
`gdpr_erasure`, `retention_expiry`, `breach_mitigation`, `cip_011_r2`), and
`certificate_id_pending`. **Retention class: ≥3 years per CIP-011-3 R2
evidence floor**, retained alongside the audit log's 10-year retention
class (`data.destroyed` events for substation BCSI follow the longer
CIP-011-3 R2 + CMEP 6-year clock).

The 15th event type — `data.destruction_certificate_issued` — was added
on 2026-05-22 by the same deliverable. It is emitted **once per signed +
audit-log-corroborated Destruction Certificate**. Severity = `notice`.
The `details` payload carries `certificate_id`, `recipient`,
`scope_summary` (short summary of the destroyed scope), `audit_event_count`
(the number of `data.destroyed` events the certificate covers — this
field is the structural integrity check between Annex A of the
certificate and the audit log), `issued_at_utc`,
`operator_signature_name`, `witness_signature_name`, and
`recipient_acknowledgement_received` (bool). **Retention class:
life-of-platform per regulator-audit-trail floor** — every destruction
certificate must be replayable by a regulator inquiry for the life of
the platform. The certificate file itself follows the 7-year
incident-record retention class as a paired artefact, OR longer if any
Section 6.3 retention exception applies.

The platform's role in `data.destroyed` and
`data.destruction_certificate_issued` is **recording, not executing** —
the operator runs the sanitization commands per NIST SP 800-88 Rev 1
and emits the event after each artefact is verified destroyed. The
append-only audit log is the structural integrity contract: a
regulator can later ask "was this destruction performed?" and
reconstruct the answer from the audit log without needing access to
the destroyed data itself.

The 16th event type — `cloud_service.enabled` — was added on 2026-05-22
by the cloud-service governance framework
(`compliance/frameworks/cloud_service_governance.md`). It is emitted
**once per per-tenant enablement** of a cloud sub-service (today: W&B
or Managed/self-hosted MLflow). Severity = `notice`. The `details`
payload carries `cfg_flag_name` (one of `use_wandb` / `use_mlflow` /
`wandb_project` / `mlflow_uri` — the actual code-side flag name
verified against the relevant training script per
`compliance/frameworks/cloud_service_governance.md` Section 2.1),
`vendor` (one of `weights_and_biases` / `databricks_managed_mlflow` /
`self_hosted_mlflow`), `tenant_id`, `opt_in_form_reference` (the
counter-signed per-tenant opt-in form number — `OPT-IN-YYYY-MM-DD-<seq>`),
`vendor_attestation_summary` (witness statement; the full attestation
text is NOT logged — only a summary referencing the
`compliance/audit/cloud_service_vendor_attestations.md` row), and
`effective_date`. **Retention class: life-of-platform per regulator-
audit-trail floor**, matching `data.destruction_certificate_issued`.
The enablement event together with the corresponding
`cloud_service.disabled` event bounds the window during which data
flowed to the vendor; both must be replayable by a regulator inquiry
for the life of the platform.

The 17th event type — `cloud_service.disabled` — was added on
2026-05-22 by the same framework. It is emitted **once per per-tenant
disablement**. Severity = `notice`. The `details` payload carries
`cfg_flag_name`, `vendor`, `tenant_id`, `disablement_trigger` (one of
`contract_terminated` / `attestation_expired` / `vendor_breach` /
`tenant_request`), `vendor_deletion_attestation_reference` (the
vendor-supplied attestation that data was deleted — number or
email-thread ID), and `effective_disable_date`. **Retention class:
life-of-platform per regulator-audit-trail floor** — paired with the
`cloud_service.enabled` event as the audit-trail evidence that the
sub-service was active during the period bounded by the two events'
timestamps.

The platform's role in `cloud_service.enabled` and
`cloud_service.disabled` is **recording, not flipping the cfg flag**.
The operator counter-signs the opt-in form, obtains vendor attestation
refresh, emits the audit event, AND THEN flips the cfg flag. The
audit log is the structural integrity contract: a regulator can later
ask "did the platform transmit data to W&B during this window?" and
reconstruct the answer from the audit log without needing access to
the vendor side.

The 18th event type — `external_review.finding_remediated` — was
added on 2026-05-22 by the A.18.2.1 (2013) / A.5.35 (2022)
independent-security-review roadmap deliverable
(`compliance/frameworks/independent_security_review_roadmap.md`). It
is emitted **once per remediated external-review finding** under
the roadmap's Section 5 (findings management procedure). Severity =
`notice`. The `details` payload carries `finding_id` (vendor-assigned,
e.g. `PEN-2026-Q3-014`), `cvss_v4_score` (numeric CVSS v4 score per
roadmap Section 4 criterion 5), `severity_tier` (one of `P1` / `P2`
/ `P3` per the roadmap Section 5 step 2 triage — P1 = CVSS ≥9.0
OR auth-bypass / tenant-isolation breach / data-leak / RCE, fix
within 30 days; P2 = CVSS 7.0-8.9 OR regulator-relevant finding,
fix within 90 days; P3 = CVSS <7.0, next scheduled release),
`remediation_commit_sha` (the git commit SHA(s) that landed the
fix — for P1 the fix MUST include a new pytest invariant case),
`retest_letter_reference` (the vendor's retest-letter file
reference, filed to `compliance/audit/external_reviews/<year>/`),
and `effective_date` (the date the retest letter confirmed clean
status). **Retention class: life-of-platform per regulator-audit-
trail floor**, matching `data.destruction_certificate_issued` and
`cloud_service.enabled` / `cloud_service.disabled`. External-review
findings and their remediation are the kind of artefact a regulator
may ask to replay for the life of the platform; the redacted
executive summary per roadmap Section 5 step 6 is the customer-
facing copy of the same data.

The platform's role in `external_review.finding_remediated` is
**recording the remediation event, not conducting the external
review itself**. The vendor delivers the findings report; the
platform owner triages and routes through the IR runbook severity
tiers; the engineering work lands as git commits + reviewer-agent
approval + pytest invariant passing; the vendor retests; the clean
retest letter is filed; THEN the audit event is emitted. The
audit log is the structural integrity contract: a regulator can
later ask "was finding X remediated per the roadmap's findings
procedure?" and reconstruct the answer from the audit log without
needing access to the vendor's full report.

The 19th event type — `deliverable.egressed` — was added on
2026-05-23 by the A.8.12 Data Leakage Prevention framework
(`compliance/frameworks/data_leakage_prevention.md`). It is emitted
**once per operator-executed egress** of a prepared deliverable under
the framework's Section 4 (eight-item pre-flight egress checklist).
Severity = `notice`. The `details` payload carries `deliverable_path`
(the artefact path under `<site_dir>/deliverable/`), `channel` (one
of eight: `email` / `sftp` / `customer_portal` / `cloud_storage_link`
/ `physical_media` / `cloud_subservice` / `api_webhook` /
`regulator_portal` per DLP framework Section 2), `sensitivity_class`
(one of: `public` / `farmer_confidential` / `BCSI` / `CEII` /
`pseudonymised` per DLP framework Section 3 — `BCSI` and `CEII` are
listed separately even though they share a Section 3 matrix row
because incident-response clocks under IR runbook §C.1 vs §C.2
differ), `recipient_id` (per-tenant authorised-recipient list
reference per access-control policy §2 Tenant row), `masking_policy_summary`
(witness; same shape as existing `data.masked` events — the clear-
text salt is NEVER logged), `egress_timestamp_utc`, and
`pre_flight_checklist_completed` (bool — corroborated by the
operator's completed paper / digital checklist per DLP framework
Section 4.3). **Retention class: life-of-platform per regulator-
audit-trail floor** — matching `deliverable.written` for the
deliverable-side audit trail, and matching `cloud_service.enabled` /
`cloud_service.disabled` / `external_review.finding_remediated` for
the regulator-audit-trail floor. Every egress event must be
replayable by a regulator inquiry for the life of the platform.

The platform's role in `deliverable.egressed` is **recording the
operator's egress decision, not executing the egress itself**. The
operator's IT-team-chosen tooling (M365 / Workspace email DLP / the
operator's SFTP server / the customer portal upload tool / the
operator's cloud-vendor link-sharing UI / the operator's physical-
media chain-of-custody workflow / the operator's cloud-sub-service
opt-in cfg-flag-flip / the operator's API client / the regulator
portal upload) executes the egress; the operator runs the
eight-item pre-flight checklist; THEN the operator triggers the
`deliverable.egressed` audit event via tooling (the platform does
not auto-emit). The audit log is the structural integrity contract:
a regulator can later ask "did the platform deliver artefact X to
recipient Y via channel Z?" and reconstruct the answer from the
audit log without needing access to the channel's vendor-side log.

The 20th event type — `dependency.cve_found` — was added on
2026-05-23 by the A.12.6.1 (2013) / A.8.8 (2022) Vulnerability
Management Framework (`compliance/frameworks/vulnerability_management.md`).
It is emitted **once per CVE finding** when `bin/tnv-sca-scan.ps1`
is run with the `-EmitAuditEvent` flag. Severity = `warning` for open
findings (the runner uses `warning` for all new findings; the operator
uses `notice` for `status=remediated` events emitted manually after
an upgrade). The `details` payload carries `cve_id` (CVE or OSV ID,
e.g. `CVE-2025-12345` or `GHSA-xxxx-xxxx-xxxx`), `package_name` (pip
package name, e.g. `Pillow`), `vulnerable_version` (the pinned version
in `requirements.txt` at scan time), `fix_version` (fix version(s)
reported by pip-audit; comma-separated string), `cvss_v4_score` (numeric
CVSS v4.0 score, or `None` if not yet published; operator resolves from
the OSV link), `severity_tier` (one of: `critical` / `high` / `medium`
/ `low` / `na` / `unknown` — `unknown` is the runner default when CVSS
score is unavailable in the pip-audit JSON output), `osv_id` (OSV.dev
advisory ID; same as `cve_id` when pip-audit only returns an OSV
identifier), `status` (one of: `open` / `suppressed` / `remediated`),
and `scan_id` (the date-stamped scan JSON filename, e.g.
`scan-2026-05-23.json` — ties the audit event to the scan output
under `<repo_root>/.sca/`). **Retention class: life-of-platform per
regulator-audit-trail floor**, matching `external_review.finding_remediated`
and `cloud_service.enabled` / `cloud_service.disabled`. CVE findings
and their remediation are the kind of evidence a utility-client
regulator may request for the life of the platform; both the `open`
and `remediated` events must be replayable together to reconstruct
the vulnerability history for any pinned package.

The platform does **NOT auto-emit** `dependency.cve_found` on every
scan run regardless of findings — it fires ONLY when a real scan finds
a real CVE AND the operator passes `-EmitAuditEvent` to the runner.
This is intentional: a clean scan produces no audit events, keeping
the audit log signal-to-noise ratio high. The operator is responsible
for emitting a `status=remediated` event after upgrading the affected
package and re-running a clean scan.

The 21st event type — `change.merged` — was added on 2026-05-23 by the
A.12.1.2 + A.14.2.2 (2013) / A.8.32 (2022) Change Management
Procedure (`compliance/runbooks/change_management_procedure.md` v1.0,
2026-05-23). It is emitted **once per merged PR** (or equivalent merge
commit when no forge PR is used) by the operator after the change is
merged. **Operator-emitted, NOT auto-emitted by the platform** — the
platform has no post-commit hook today; a Git post-commit hook OR a CI
job emitting on merge is a future TODO build item documented in the
procedure §8.3. Severity = `notice`. The `details` payload carries
`commit_sha` (the merged commit's SHA — the primary audit anchor),
`pr_number` (the forge PR number if a forge is in use; `None` for
local-only repos), `change_category` (one of the twelve documented
categories per the procedure Section 2: `source_code` /
`pinned_dependency` / `model_version` / `compliance_document` /
`audit_log_event` / `adr` / `vendor_optin` / `vendor_disable` /
`pentest_remediation` / `emergency_ir` / `masking_policy` /
`per_tenant_config`), `risk_tier` (one of: `routine` / `standard` /
`high_risk` / `critical_emergency` / `per_tenant` per the procedure
Section 3 rubric), `approval_actors` (list of actor names — at minimum
the reviewer-agent name and the operator's `$env:USERNAME`-derived
actor; additional entries for IT lead and per-tenant DPA per the §5
approval matrix), `adr_reference` (file path to the ADR file if the
change introduced or referenced an ADR; `None` otherwise),
`audit_doc_follow_up_section` (name of the follow-up section in
`docs/compliance/regulatory-threshold-audit-2026-05-22.md` if the
change adds a follow-up; `None` otherwise), `rollback` (bool; `True`
if this change is reverting a prior change), and `prior_commit_sha`
(the original commit SHA being rolled back, only when
`rollback=True`). **Retention class: life-of-platform per regulator-
audit-trail floor**, matching `external_review.finding_remediated`,
`cloud_service.enabled` / `cloud_service.disabled`, and
`dependency.cve_found`. Change records are the kind of artefact a
regulator or tenant auditor may request to replay for the life of the
platform; the `change.merged` event is the unifying audit anchor
across the twelve categories. The git history is the companion
artefact — commit messages + PR descriptions ARE the platform's
"ticket" under the documented no-formal-ticketing baseline (procedure
§1.2 + §8.1).

The platform does **NOT auto-emit** `change.merged` on every commit.
Most commits to a working branch are not "changes" in the
change-management sense (an in-progress branch's intermediate commits
are not standalone change records — only the merge commit is). The
operator emits the event manually once the PR is merged. A future
post-commit hook OR CI job emitting on merge would close this manual
step; today the manual emission is honestly documented as the
platform's posture.

## Platform-meta audit log

Added 2026-05-23 (thirtieth follow-up to the regulatory threshold audit;
closes the "operator-emitted, not auto-emitted" gap in the change-management
procedure §6).

### Purpose

The platform-meta audit log records **platform-level events** that are NOT
bound to any specific tenant. Today the only event class it carries is
`change.merged` — one event per merged git commit. Unlike the per-site
audit log (which lives under `<site_dir>/analysis/` and is tenant-scoped
by construction), the platform-meta log covers changes that affect all
tenants simultaneously (a source-code change, a dependency bump, a model
promotion, a compliance-document update).

### File location

```
<repo_root>/compliance/audit/platform_meta_audit_log.jsonl
```

The file lives inside the `compliance/` tree (which is already git-tracked),
giving it the same git-history auditability as the compliance documents it
complements.

### Schema

Identical to the per-site audit log schema (`schema_version=1`, same
`KNOWN_EVENT_TYPES` registry). The **synthetic identifiers** are:

| Field | Value | Rationale |
|---|---|---|
| `tenant_id` | `"platform"` | Event is cross-tenant; no single tenant owns it |
| `site_id` | `"platform"` | Idem |
| `mission_id` | `"platform"` | Idem |
| `domain` | `"platform"` | Matches the `"platform"` literal in `_VALID_DOMAINS` |

### Append-only semantics and atomic writes

Same contract as the per-site log: append-only, atomic per-line (read +
write-to-tmp + `os.replace`), flush-on-write, UTF-8. Implemented in
`tnv/post_commit_hook.py::_emit_to_platform_meta`.

### Emission source

Auto-emitted by the git post-commit hook (`scripts/git_hooks/post-commit`
installed via `bin/install-git-hooks.ps1`). Manual fallback via
`bin/tnv-emit-change.ps1` for operators merging via a UI.

### Retention

**Life-of-platform per regulator-audit-trail floor** — same class as
`change.merged` per this document's "Registered event types" section
(21st event). Rationale: change records are the kind of artefact a
regulator or tenant auditor may request to replay for the life of the
platform; the `change.merged` event is the unifying audit anchor across
the twelve change categories (change-management procedure §2). The
platform-meta log is the ONLY location for these events; per-site logs
do not carry platform-level changes.

### Relationship to per-site audit logs

| Dimension | Per-site log | Platform-meta log |
|---|---|---|
| Location | `<site_dir>/analysis/audit_log.jsonl` | `compliance/audit/platform_meta_audit_log.jsonl` |
| Scope | Tenant-scoped (one file per tenant/site) | Platform-scoped (one file; all tenants) |
| Event classes | 20 of 21 `KNOWN_EVENT_TYPES` members (pipeline, detection, review, masking, CVE, egress, cloud-service, IR) | `change.merged` (plus any future platform-level events) |
| Emission trigger | Pipeline runs, review actions, deliverable generation | Git commits (post-commit hook) |
| Synthetic IDs | Real `tenant_id` / `site_id` / `mission_id` | `"platform"` literals |
| Retention | 10 years (base); life-of-platform for the seven lifecycle-bound events | Life-of-platform |

The two logs are **complementary, not overlapping**. A tenant-auditor replay
exercise starts at the per-site log (tenant-scoped) and reaches the
platform-meta log for cross-cutting platform changes (all tenants).

## Audit-log export masking

Added 2026-05-22 (ninth follow-up to the regulatory threshold audit).
This section describes the **masked-export path** for the audit log when
the audit log is bundled into a customer-deliverable (e.g. for a regulator
inquiry or a tenant's internal audit).

### Purpose

The audit log at `<site_dir>/analysis/audit_log.jsonl` is the platform's
permanent, append-only per-tenant audit trail. When bundled into a deliverable,
it may expose operator names via the `actor` field (which defaults from
`$env:USERNAME`), via `details.reviewer`, via `details.notes` (free-text
breadcrumbs), and via `details.deliverable_path` (file paths that may embed
operator-name path segments).

The `mask_audit_log_file()` function (`tnv/masking.py`) reads the source
JSONL and writes a NEW, redacted copy to the deliverable directory. The
source is NEVER modified.

### Policy fields that apply

The following `MaskingPolicy` fields govern audit-log export masking:

| Field | Effect on the masked copy |
|---|---|
| `pseudonymise_audit_actor` | Pseudonymises every event's `actor` field via SHA-256 prefix hash (`px-<12 hex>`). |
| `pseudonymise_reviewer` | Pseudonymises `details.reviewer` when present. |
| `redact_audit_notes` | Replaces `details.notes` with `"<redacted>"`. |
| `pseudonymise_tenant_id` | Pseudonymises the top-level `tenant_id` field. |
| `redact_path_segments` | Applies a literal find-and-replace for each listed segment across all string fields, including `details.deliverable_path`. |
| `salt` | Per-delivery salt rotated for unlinkability; never logged in clear text (witness hash only). |

### Wire-in

`frontend/app.py::_do_generate_report` calls `mask_audit_log_file()` after
writing the HTML report and sidecar copies. If `<site_dir>/analysis/audit_log.jsonl`
exists, a masked copy is written to `<deliverable_dir>/audit_log.jsonl` using the
same `MaskingPolicy` that governs the rest of the deliverable. On success, one
`audit_log.exported_masked` event is emitted to the SOURCE audit log (adding
to its append-only record). On failure, an error is logged and a
`audit_log.MASK_FAILED.txt` sentinel file is written to the deliverable
directory so the operator sees the failure without the report generation crashing.

If `<site_dir>/analysis/audit_log.jsonl` does not exist (some sites have no
audit log because the pipeline never ran), the step is silently skipped.

### Retention

The masked copy in the deliverable directory follows the same retention class
as the deliverable itself. The source `audit_log.jsonl` retains its
**10-year** retention class regardless.

### Best-effort contract

A write failure logs at `logger.error` but does not crash the calling
pipeline. `tests/test_invariants.py::test_audit_log_emit_does_not_raise`
locks this contract. This is intentional: the audit log MUST NOT be
able to take down a flight workflow.

### Operator tool

`bin/tnv-audit-tail.ps1` — PowerShell helper that tails the JSONL file
for an operator. Supports optional `-EventType <name>` filter.

## Cross-references

- `compliance/jurisdictions/us_federal.md` for the regulator-side
  basis of each retention period.
- `compliance/jurisdictions/us_state_examples.md` for state-level
  retention specifics where applicable.
- `compliance/agreements/data_processing_addendum_template.md` §7 for
  the Tenant-facing retention summary.
- `clearances/<site>.yaml` for per-mission entry-clearance records
  (which themselves go into the audit log at mission start).

## Deltas the audit identified between scaffold defaults and authoritative sources

This audit (2026-05-22) found NO material divergence between the
platform's scaffold defaults and authoritative published guidance.
Specific notes:

- **Methane 100 kg/hr super-emitter**: matches 40 CFR 60.5371b text
  exactly. No delta.
- **Methane 10 / 1 / 0.1 kg/hr sub-tiers**: NOT regulator-anchored;
  platform-internal. Flagged TODO in `config.py` — see config inline
  comments.
- **NETA Table 100.18 cross-frame fusion**: scaffold uses a 4-tier
  encoding that does NOT directly quote NETA. NETA defines phase
  comparison as 3-tier (1-3 / 4-15 / >15 °C) and ambient comparison
  as 4-tier (1-10 / 11-20 / 21-40 / >40 °C). The scaffold's `minor`
  upper edge of 14 °C vs NETA's phase "4-15" inclusive boundary is a
  potential off-by-one. **Flagged TODO in `substation/config.py`**.
  Requires NETA-side reviewer sign-off.
- **IEC TS 62446-3 acquisition gates (600 W/m², 4 m/s, 30°)**: match
  the standard. The platform's 4 m/s ceiling is TIGHTER than the
  standard's nominal 28 km/h (~7.8 m/s) — defensible as a quantitative
  cell-level tightening; documented in `iec_thresholds.toml`.
- **NDVI bins (0.40 / 0.65)**: no regulator equivalent; platform-
  internal advisory bins. Flagged TODO for per-crop / per-BBCH stage
  agronomy confirmation.
- **Corona thresholds (1000 / 10000 / 50000 photons/min)**: NETA does
  not define these. Vendor-empirical. Flagged TODO for per-utility
  calibration.

## Customer security questionnaire / framework alignment

> **Note (2026-05-22 follow-up):** The ISO/IEC 27001 partial mapping
> below (A.5 / A.8 / A.12 / A.16) has been **consolidated and extended**
> into the full A.5-A.18 mapping at
> `compliance/frameworks/iso_27001_control_map.md`. That file is now
> authoritative; the rows below are kept as a quick-reference summary.

| Customer questionnaire framework | Audit-log capability that answers it |
|----------------------------------|--------------------------------------|
| SOC 2 Type II — CC7 (System Operations) | `audit_log` table (INSERT-only by convention) + append-only `audit_log.jsonl`. *(Planned: schema-level write-once + daily S3 Object Lock snapshot.)* |
| SOC 2 Type II — CC8 (Change Management) | `model_promote` event type + ADR cross-reference; SOC 2 trust principles → Processing Integrity |
| SOC 2 Type II — CC9 (Risk Mitigation) | Incident response runbook (TODO author) + `incident` event type |
| ISO/IEC 27001:2013 A.5 (policies) | This document + DPA template — see `iso_27001_control_map.md` §A.5 |
| ISO/IEC 27001:2013 A.8 (asset / data classification) | Classification fields on every extraction + `classification_change` audit events — see `iso_27001_control_map.md` §A.8 |
| ISO/IEC 27001:2013 A.9 (access control) | Tenant isolation contract + operator IdP — see `iso_27001_control_map.md` §A.9 |
| ISO/IEC 27001:2013 A.12.4 (logging) | `audit_log` table (INSERT-only) + append-only `audit_log.jsonl` — see `iso_27001_control_map.md` §A.12. *(HMAC-signed entries are planned, not yet implemented.)* |
| ISO/IEC 27001:2013 A.13 (communications security) | No platform auto-transmit; DPA §5 — see `iso_27001_control_map.md` §A.13 |
| ISO/IEC 27001:2013 A.14 (system acquisition / dev) | pytest invariants + reviewer + model-version stage gate — see `iso_27001_control_map.md` §A.14 |
| ISO/IEC 27001:2013 A.16 (incident management) | Incident response runbook + `incident` event type + 7-year retention — see `iso_27001_control_map.md` §A.16 |
| ISO/IEC 27001:2013 A.18 (compliance) | Per-domain model-card citations + publishability gate — see `iso_27001_control_map.md` §A.18 |
| NERC CIP-004-7 R6 (BCSI access) | *(Planned.)* Today the `audit_log` table records **mutations** (POST/PATCH/DELETE) only — read/GET access is **not** logged, and audit rows carry **no** `data_classification`. Per-access logging of BCSI/CEII reads with a classification tag is a tracked follow-up. BCSI classification lives on the resource (`defects.nerc_cip_classification`), not on the audit row. |
| NERC CIP-011-3 R1 (information protection) | Data classification taxonomy + encryption at rest / in transit + access controls |
| NERC CIP-011-3 R2 (information reuse and disposal) | DPA §9 termination clause + destruction certificate procedure |
| CIPSEA / 7 U.S.C. § 2276 (NASS data) | Platform does not submit to NASS automatically; tenant-isolation is the platform-side control. Audit log records every export. |
