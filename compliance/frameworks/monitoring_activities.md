# Monitoring Activities — Operator Capability Framework

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-23 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead; per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` Section 2.4 A.8.16 ("Monitoring activities" — closed from **Gap** to **Implemented (basic)** by this framework); twenty-first follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. The A.8.16 verdict was the LAST remaining **Gap** in the ISO/IEC 27001:2022 A.8 Technological theme as of the close of the twentieth follow-up (change-management procedure); this framework closes it. |
| Companion artefacts | `compliance/frameworks/data_leakage_prevention.md` (sibling framework; same authoring shape — egress-channel inventory + per-classification matrix + pre-flight checklist + audit event + IR cross-references; this framework mirrors that shape for monitoring-activity routing); `compliance/frameworks/access_control_policy.md` §5.2 (quarterly access review — Section 6 of this framework aligns the SIEM-side tenant-isolation review with the same cadence); `compliance/frameworks/cloud_service_governance.md` (vendor-attestation pattern for the monitoring-tool inventory in Section 4); `compliance/audit_log_retention.md` (per-event retention class anchor for the Section 2 routing matrix); `compliance/runbooks/incident_response.md` §2 + §C.1 / §C.2 / §C.6 / §E.5 (escalation target rows in Section 2 + alert rule library in Section 5); `compliance/runbooks/threat_intelligence_consumption.md` §3 + §4 (threat-intel ingestion is the human-feed monitoring path; this framework documents the machine-event monitoring path — cross-reference, no duplication); `compliance/frameworks/vulnerability_management.md` §3 (`dependency.cve_found` driving alert rule #2); `compliance/frameworks/independent_security_review_roadmap.md` §5 (`external_review.finding_remediated` routing per `severity_tier`). |
| Review cadence | Annual minimum (Section 7); sooner on any of: a new `KNOWN_EVENT_TYPES` member registered in `tnv/audit_log.py` (the Section 2 matrix must grow by one row), a new monitoring tool added to or removed from the Section 4 acceptable inventory, an alert-rule false-positive rate exceeding 30% in the Section 6 quarterly review, a vendor-breach bulletin (per threat-intel runbook §4) affecting a Section 4 monitoring vendor, a regulator-customer DPA amendment requiring centralised log aggregation. |
| Standards referenced | ISO/IEC 27001:2013 A.12.4 (Logging and monitoring — preserved in the 2013 cross-walk); ISO/IEC 27001:2022 A.8.16 (Monitoring activities — primary anchor); ISO/IEC 27001:2022 A.8.15 (Logging — companion control already Implemented per the structured audit log); NIST SP 800-92 Rev 1 (Guide to Computer Security Log Management); NIST SP 800-137 (Information Security Continuous Monitoring); NERC CIP-007-6 R4 (Security event monitoring — controlling for substation BCSI ingestion); NERC CIP-008-6 R4 (Reportable Cyber Security Incident — 1-hour E-ISAC clock that the `nerc_cip.classification_change` alert rule honours); 18 CFR § 388.113 (CEII confidentiality of monitoring data). |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before relying on this framework in a customer-facing
attestation.**

This document is the platform's framework for **operator-side
continuous-monitoring posture** — the routing, alerting, and retention
disciplines the operator IT team configures atop the platform's
structured audit-log emissions. It is the contract-level anchor a
tenant auditor will reach for when a CAIQ LOG-01 / LOG-02 / LOG-03
question, a SIG Lite Section L / M (Logging / Monitoring) question, or
a customer-RFP monitoring section names "SIEM" or "log aggregation" or
"alert routing" by file type.

**Honest opening — what the platform DOES vs. what the operator DOES.**

- The **platform's role in monitoring** is **emitting structured
  events**: every pipeline run, every quality gate, every
  publishability decision, every deliverable write, every review-state
  change, every NERC CIP classification change, every cloud-service
  enable / disable, every external-review finding remediation, every
  CVE finding, every deliverable egress, and every merged change is
  recorded as one JSON object per line in
  `<site_dir>/analysis/audit_log.jsonl`. The platform's commitment is
  to a documented schema (`schema_version=1`; 21 `KNOWN_EVENT_TYPES`
  members as of 2026-05-23) on an append-only, atomic-per-line, flush-
  on-write JSONL file. The platform does **NOT** operate a SIEM, an
  alert router, a notification system, or a centralised log aggregator.
- The **operator's role in monitoring** is **ingesting the events**
  into the operator IT team's chosen monitoring backend (Splunk /
  Datadog / Sentinel / Elastic / Loki / Wazuh / Sumo Logic — see
  Section 4 for the acceptable-tool inventory), configuring the alert
  rules (Section 5 starter library), and retaining the SIEM-side copy
  per the same retention schedule as the source file (Section 6
  retention alignment row). The operator's IT team owns the
  page-able-on-call rotation, the dashboard, and any cross-site
  aggregation.

The framework closes ISO/IEC 27001:2022 A.8.16 from **Gap** to
**Implemented (basic)**. The "basic" definition: documented
event-class severity routing matrix + ingestion procedure + acceptable
monitoring-tool inventory + alert-rule starter library + operator
cadence + retention alignment. **Advanced** (not implemented) would
mean a platform-internal SIEM adapter module that emits directly to a
configured backend (similar in shape to the access-control policy
§3.6 secrets-manager TODO — see Section 7.2 for the honest scope
statement). The platform's commitment is documentation-grade today;
the SIEM adapter is the next-cycle work item.

---

## Section 1 — Purpose & scope

### 1.1 Purpose

This document defines the platform's framework for the operator's
chosen monitoring posture at five levels:

- **Event-class severity + routing matrix** — one row per
  `KNOWN_EVENT_TYPES` member; documents severity tier, default
  routing destination, escalation target, retention class (Section 2).
- **Operator-side ingestion procedure** — the documented path by
  which the operator IT team's chosen tooling tails the JSONL audit
  log and ships events to the backend (Section 3).
- **Acceptable monitoring-tool inventory** — the documented vendor
  list with verified compliance attestations the operator IT team
  may select from (Section 4).
- **Alert-rule starter library** — six concrete rules the operator
  IT team can copy as a starting point and tune per environment
  (Section 5).
- **Operator monitoring cadence** — the per-cadence operator
  obligations (real-time / daily / weekly / quarterly / annual —
  Section 6).

It also documents an explicit honest scope statement (Section 7).

### 1.2 In scope

- **The platform's structured audit-log emissions** —
  `<site_dir>/analysis/audit_log.jsonl`, append-only JSONL, 21
  documented event types as of 2026-05-23 (verified against
  `tnv/audit_log.py::KNOWN_EVENT_TYPES`).
- **The per-event-class severity + escalation routing** — the matrix
  in Section 2 with one row per event type; tied to IR runbook §C.1
  / §C.2 / §C.6 / §E.5 sections by event type + severity tier.
- **The operator-side ingestion procedure** — Section 3 documents the
  recommended file-tailing agent path (Filebeat / Fluent Bit / Vector
  / Datadog Agent / Splunk Universal Forwarder / Microsoft Monitor
  Agent / equivalent) without prescribing a single tool.
- **The alert-rule library starter set** — six rules in Section 5
  covering the highest-leverage event patterns (NERC CIP
  classification change; Critical CVE; rejected detection in
  deliverable; BCSI / CEII via prohibited channel; pipeline failure
  during incident window; cloud sub-service enabled without DPA).
- **Retention alignment** — the SIEM-side copy of each event class
  follows the same retention class as the source per
  `compliance/audit_log_retention.md` (or longer; never shorter).

### 1.3 Out of scope

- **Platform-internal SIEM build** — the platform does not operate a
  SIEM today and is unlikely to grow one under the single-laptop
  posture. A SIEM adapter module (e.g., `tnv/monitoring/splunk.py`,
  `tnv/monitoring/datadog.py`, `tnv/monitoring/sentinel.py`) emitting
  directly to a configured backend is a TODO build item; see Section
  7.2.
- **Customer-side downstream monitoring** of delivered artefacts.
  What the customer does with a deliverable after it has been
  received — including any tenant-side monitoring of the
  deliverable's lineage in their own SIEM — is the customer's
  responsibility per DPA §4 (processing instructions).
- **The operator's broader endpoint-security monitoring** — Defender
  / CrowdStrike / SentinelOne / Carbon Black on the operator's
  Windows laptop, the operator's Intune-managed configuration, the
  operator's EDR posture. This is the operator IT team's scope per
  the BCP and access-control policy §1.3 ("operator's underlying
  Windows laptop OS — out of scope").
- **The operator's network-layer monitoring** — outbound flow
  telemetry, network IDS / IPS, DNS sinkholing, packet capture on the
  operator's laptop interface. Operator IT team scope.
- **Threat-intel feed consumption** — covered by
  `compliance/runbooks/threat_intelligence_consumption.md` §3 (the
  human-feed operator procedure for CISA / ISAC / vendor bulletins).
  This framework documents the **machine-event** monitoring path; the
  threat-intel runbook documents the **human-feed** monitoring path.
  The two are operationally complementary; cross-reference, do not
  duplicate. Section 2 row for `dependency.cve_found` AND Section 5
  alert rule #2 (Critical CVE) jointly anchor the cross-reference
  back to the threat-intel runbook §3 step 4.
- **Incident response execution** — covered by
  `compliance/runbooks/incident_response.md`. This framework's
  Section 2 routing matrix + Section 5 alert rules route TO IR
  runbook sections; the IR runbook handles the procedure once the
  page fires.

---

## Section 2 — Event-class severity + routing matrix

The table below enumerates **all 21 `KNOWN_EVENT_TYPES` members**
(verified against `tnv/audit_log.py::KNOWN_EVENT_TYPES` as of
2026-05-23). Each row documents:

- **Event type** — the dotted name registered in `KNOWN_EVENT_TYPES`.
- **Severity tier** — the matrix severity, NOT the per-event
  `severity` field in the JSONL payload (which is set per-emission by
  `tnv/audit_log.py::emit()`). The matrix severity governs the SIEM
  routing decision; the per-emission `severity` field provides the
  ground truth for finer-grained filtering inside the operator's
  monitoring backend.
- **Default routing destination** — where the SIEM should send the
  event (dashboard / on-call paging / audit-trail-only / tenant
  notification).
- **Escalation target** — the IR runbook section or framework anchor
  for actionable items.
- **Retention class** — drawn from `compliance/audit_log_retention.md`
  (Standard = 10-year audit-log floor; per CIP-011-3 R2 = ≥3 years;
  Life-of-platform = matches `data.destruction_certificate_issued` /
  `cloud_service.enabled` / `cloud_service.disabled` /
  `external_review.finding_remediated` / `dependency.cve_found` /
  `change.merged` regulator-audit-trail floor).

### 2.1 The 21-row routing matrix

| # | Event type | Severity tier | Default routing | Escalation target | Retention class |
|---|---|---|---|---|---|
| 1 | `pipeline.run_started` | info | Operator monitoring dashboard (counts only; not page-able) | — | Standard (10 years per `compliance/audit_log_retention.md` audit-log floor) |
| 2 | `pipeline.run_completed` | info | Operator monitoring dashboard (counts only; not page-able) | — | Standard |
| 3 | `pipeline.run_failed` | warning | Operator on-call notification (operator IT team's chosen on-call tooling — PagerDuty / Opsgenie / Splunk On-Call / email-only per the operator team's posture) | IR runbook §E.5 (vendor SDK breakage) if `details.actor` indicates vendor-SDK origin (DJI Terra / FLIR Tools / Pix4D) | Standard |
| 4 | `extraction.quality_gate_fired` | warning | Operator monitoring dashboard (count + per-tenant breakdown); operator's per-tenant reviewer queue when the gate is `nerc_cip_unclassified` or `methane_uncertainty_high` | Operator (per-tenant) review queue per `compliance/frameworks/access_control_policy.md` §2 Reviewer row | Standard |
| 5 | `detection.emitted` | info | Operator monitoring dashboard (per-tenant counts + per-domain breakdown) | — | Standard |
| 6 | `publishability.gate_fired` | warning | Operator monitoring dashboard + operator review-queue notification (the deliverable is sitting in `<site_dir>/deliverable_unpublishable/` until the upstream issue is resolved) | Operator (review queue) per `compliance/runbooks/incident_response.md` §B (detection-output incidents) | Standard |
| 7 | `deliverable.written` | info | Operator monitoring dashboard (per-tenant deliverable count + per-domain breakdown) | — | Standard |
| 8 | `review.state_changed` | notice | Operator audit-trail (NO real-time alert by default; surface only via weekly digest per Section 6.2) | — | Standard (7 years per detection-record class in `compliance/audit_log_retention.md`) |
| 9 | `nerc_cip.classification_change` | **critical** | Operator on-call + Operator IT lead + tenant CIP-008-6 compliance officer notification (within **15 minutes** of event firing; this is the 1-hour NERC CIP-008-6 R4 E-ISAC clock starting position) | IR runbook §C.1 (BCSI inadvertent disclosure) | Per CIP-011-3 R2 (≥3 years; longer per regulator-audit-trail floor — `compliance/audit_log_retention.md` documents the 10-year classification-change retention class) |
| 10 | `data_classification.default_applied` | info | Operator monitoring dashboard (per-tenant + per-domain; agriculture domain default-applied counts are the leading indicator) | — | Standard |
| 11 | `data.masked` | notice | Operator audit-trail (NO real-time alert by default; surface via weekly digest per Section 6.2; alert on ABSENCE of `data.masked` events when a deliverable is written to `<site_dir>/deliverable/` for a `farmer_confidential` / `BCSI` / `CEII` tenant — see Section 5 alert rule #3) | — | Standard (10 years — masking-trail floor per `compliance/audit_log_retention.md`) |
| 12 | `ingest.exif_scrubbed` | notice | Operator audit-trail (NO real-time alert by default; surface via weekly digest) | — | Standard |
| 13 | `audit_log.exported_masked` | notice | Operator audit-trail (NO real-time alert by default; surface via weekly digest); IT-lead notification on the FIRST exported_masked event per tenant per quarter (sanity check that the masked export path is wired correctly for the tenant) | — | Standard |
| 14 | `data.destroyed` | notice | Operator audit-trail + monthly review summary (Section 6.3 weekly digest aggregates these; the monthly summary in the quarterly review window per Section 6.4 corroborates the `data.destruction_certificate_issued` event below) | — | Per CIP-011-3 R2 (≥3 years) |
| 15 | `data.destruction_certificate_issued` | notice | Operator + tenant compliance notification (the certificate is a counter-signed artefact; the audit event is the structural integrity check between Annex A of the certificate and the audit log — `details.audit_event_count` must match the number of paired `data.destroyed` events) | — | Life-of-platform per regulator-audit-trail floor |
| 16 | `cloud_service.enabled` | notice | Operator IT lead + tenant security notification (the per-tenant opt-in form is now in force; downstream cfg-flag flip follows per cloud-service-governance §4.1) | — | Life-of-platform per regulator-audit-trail floor |
| 17 | `cloud_service.disabled` | notice | Operator IT lead + tenant security notification (the vendor-side data-deletion attestation is the corroborating artefact; emit follows the disable, NOT precedes) | — | Life-of-platform per regulator-audit-trail floor |
| 18 | `external_review.finding_remediated` | notice (escalate per `details.severity_tier`) | Operator IT lead if `details.severity_tier == "P1"`; quarterly review summary otherwise | IR runbook §2.1 if `severity_tier == "P1"` (the same severity tier the IR runbook anchors P1 incident response to) | Life-of-platform per regulator-audit-trail floor |
| 19 | `dependency.cve_found` | warning (escalate to critical per CVSS) | Operator on-call notification if `details.cvss_v4_score >= 9.0` OR `details.severity_tier == "critical"` OR (KEV-class — verified against the CISA KEV catalogue per threat-intel runbook §2 row 3); quarterly review summary otherwise | IR runbook §E.5 (vendor SDK breakage / dependency CVE) + vulnerability-management framework §3B (Critical 48h fix window) | Life-of-platform per regulator-audit-trail floor |
| 20 | `deliverable.egressed` | notice (warning if `details.sensitivity_class IN ("BCSI", "CEII")`) | Operator audit-trail; IT-lead notification for BCSI / CEII sensitivity classes; alert on ANOMALOUS channel choice — see Section 5 alert rule #4 | DLP framework §6 (DLP-violation IR matrix) + IR §C.1 (BCSI) / §C.2 (CEII) / §C.3 (Farmer data) if the egress is via a Prohibited channel per the DLP framework §3 matrix | Standard (the egress event itself is life-of-platform per DLP framework §3.2 retention class footnote — the matrix's "Standard" verdict here refers to the alert routing, NOT the underlying audit event's retention; the underlying event retains for life-of-platform) |
| 21 | `change.merged` | notice (warning if `details.rollback == True`) | Operator audit-trail; quarterly compliance review (the universal change-management audit anchor — every merged PR emits one of these per the change-management procedure §4 step 11; **auto-emitted** via post-commit hook installed by `bin/install-git-hooks.ps1`; manual fallback via `bin/tnv-emit-change.ps1`; written to `compliance/audit/platform_meta_audit_log.jsonl` — the new platform-meta audit log, not a per-site log) | — (no real-time escalation; `details.risk_tier == "critical_emergency"` is the postmortem trigger per change-management procedure §6.10 + postmortem template) | Life-of-platform per regulator-audit-trail floor |

**Synthetic `cve_id` convention for `dependency.cve_found` events
(row 19, added 2026-05-23 thirty-first follow-up):** in addition to
real CVE / OSV identifiers (e.g., `CVE-2025-12345` /
`GHSA-xxxx-xxxx-xxxx`), the `dependency.cve_found` event is also used
to signal **resolution-drift** findings emitted by
`bin/tnv-sca-scan.ps1 -CheckFreshResolution`. Resolution-drift events
carry a `cve_id` prefixed `RESOLUTION-DRIFT-` followed by the first 8
hex characters of `sha256(requirements.txt bytes)` at scan time (e.g.,
`RESOLUTION-DRIFT-a1b2c3d4`). They have `cvss_v4_score=null`,
`osv_id=null`, `fix_version=null`, `package_name="requirements.txt"`,
and `severity_tier="high"` (per vulnerability-management framework §3D
— resolution drift breaks BCP §3 step 3 laptop-loss recovery). The
SIEM operator SHOULD route `dependency.cve_found` events whose `cve_id`
starts with `RESOLUTION-DRIFT-` to the same 30-day remediation track as
High-tier CVE findings (vulnerability-management §3B). The alert-rule
#2 trigger in §5.2 (Critical CVE) does NOT fire for `RESOLUTION-DRIFT-`
events (those have `severity_tier="high"`, not `"critical"`). The
synthetic ID is **stable** across repeated scans of the same
`requirements.txt` content; it changes only when the file content
changes, allowing the SIEM to de-duplicate resolution-drift findings
for the same requirements.txt state.

### 2.2 Routing destination definitions

- **Operator monitoring dashboard** — the SIEM-side visualisation
  surface (Splunk dashboard / Datadog dashboard / Sentinel workbook /
  Kibana visualization / Grafana dashboard per Section 4). Counts +
  trend lines; not page-able. Reviewed daily per Section 6.2.
- **Operator on-call notification** — the operator IT team's chosen
  on-call tooling (PagerDuty / Opsgenie / Splunk On-Call / native
  SIEM alerts; email-only for the smallest operator teams). Page-
  able; first responder is the operator on-call per IR runbook §2.1
  ("on-call capacity — honest statement").
- **Operator IT lead notification** — direct routing to the IT lead
  channel (typically a Slack / Teams channel scoped to IT-lead-only).
  Not page-able by default; the IT lead acknowledges within 1
  business day for the routine cases, faster per the IR runbook for
  the BCSI / CEII / NERC CIP critical paths.
- **Tenant notification** — a per-tenant DPA-named contact (DPA §8
  incident notification clause). Triggered by `nerc_cip.classification_change`
  (within the CIP-008-6 R4 1-hour-to-E-ISAC clock per the tenant's
  procedure) and by `data.destruction_certificate_issued` and by
  `cloud_service.enabled` / `cloud_service.disabled`.
- **Operator audit-trail (no real-time alert)** — the event is
  ingested into the SIEM for retention + queryability but does not
  trigger a notification. Reviewed via the weekly digest (Section
  6.2) and the quarterly compliance review (Section 6.4).

### 2.3 Per-event severity reading rules

- The **matrix severity tier** in column 3 above is the SIEM routing
  decision. It is NOT the same as the per-event `severity` field
  emitted by `tnv/audit_log.py::emit()` (which is one of
  `info` / `notice` / `warning` / `error` / `critical` per
  `_VALID_SEVERITIES`). The two values are USUALLY aligned (e.g.,
  `pipeline.run_failed` emits at `warning` and the matrix routes at
  `warning`), but they may diverge when the matrix routing depends
  on a `details.*` field (e.g., `dependency.cve_found` emits at
  `warning` by default but the matrix escalates to critical when
  `details.cvss_v4_score >= 9.0`).
- **`details.severity_tier` field** — three event types carry a
  `details.severity_tier` field that the matrix uses for sub-event
  routing:
  - `external_review.finding_remediated`: P1 / P2 / P3 per
    `compliance/frameworks/independent_security_review_roadmap.md`
    §5 step 2.
  - `dependency.cve_found`: critical / high / medium / low / na /
    unknown per `compliance/frameworks/vulnerability_management.md`
    §3B.
  - `change.merged` (via `details.risk_tier`): routine / standard /
    high_risk / critical_emergency / per_tenant per the
    change-management procedure §3.
- **Absence of an expected event is itself a signal.** The Section
  5 alert rule library includes one absence-of-event rule
  (`data.masked` absence when a deliverable is written for a
  `farmer_confidential` / `BCSI` / `CEII` tenant — Section 5 alert
  rule #3 captures the more general "rejected detection in
  customer deliverable" framing). The operator IT team's chosen
  SIEM can express absence queries with varying ergonomics; the
  framework documents the EXPECTATION, not the per-tool query
  syntax.

---

## Section 3 — Operator-side ingestion procedure

This section is the **step-by-step recommended ingestion path** the
operator IT team follows to ship the platform's audit-log events into
the operator's chosen monitoring backend (Section 4 inventory).

### 3.1 Audit log location

The platform writes structured events to:

```
<site_dir>/analysis/audit_log.jsonl
```

per-site, append-only, JSONL (one JSON object per line). The file is
opened in `"a"` mode for every `emit()` call; the entire `(serialised
JSON + "\n")` is written in one `write()` call followed by
`f.flush()`; the file is NEVER seeked, compacted, or overwritten by
the logger module. Rotation (if needed) is performed by a separate
function that itself emits an audit-log entry recording the rotation
— see `compliance/audit_log_retention.md` "Append-only semantics" for
the controlling contract.

### 3.2 Ingestion mechanism

The operator IT team configures a **file-tailing agent** on the
operator's laptop to ship JSONL events to the chosen monitoring
backend. Acceptable agents (chosen per Section 4 backend selection):

- **Elastic Filebeat** — for Elastic Stack ingestion.
- **Fluentd / Fluent Bit** — for Loki / Sumo Logic / generic
  Elasticsearch / generic OpenSearch ingestion.
- **Vector** — Rust-based; broad backend support (Datadog / Splunk
  HEC / Loki / Elasticsearch / Kafka).
- **Datadog Agent** — for Datadog ingestion (file-tail mode + JSONL
  parser).
- **Splunk Universal Forwarder** — for Splunk ingestion.
- **Microsoft Monitoring Agent (MMA) / Azure Monitor Agent (AMA)** —
  for Microsoft Sentinel / Log Analytics ingestion.
- **Wazuh agent** — for Wazuh ingestion (file-monitoring decoder).

The operator IT team chooses ONE agent per backend; the framework
does NOT mandate a specific agent. Honest scope: the platform does
NOT bundle, install, or configure any of these agents — the operator
IT team owns the agent choice + the configuration + the credential
provisioning.

### 3.3 Per-event parsing

Each line of `audit_log.jsonl` is a single JSON object with the
documented schema (verified against `tnv/audit_log.py::emit()`):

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

- The parser **MUST respect `schema_version`**. Current value: `1`.
  When the platform increments `schema_version` (a future change),
  the operator IT team is responsible for updating the parser per
  the procedure documented in the change-management procedure §6.5
  (audit-log event registry category).
- The parser **MUST emit one structured event per line**. The
  platform's contract is one JSON object per line; the SIEM-side
  parser must not aggregate lines or split a single line across
  events.
- The parser **MUST handle malformed lines gracefully**. The
  platform's reader (`tnv/audit_log.py::read_events()`) skips
  malformed lines with a `logger.warning`; the SIEM-side parser
  should follow the same posture — flag, do not halt.

### 3.4 Tenant scoping

The audit log is **per-site (per-tenant)** by construction. The
`<site_dir>/analysis/audit_log.jsonl` path inherits the tenant-
scoped path; no cross-tenant audit log is possible by construction
(consistent with working agreement #2 + `tnv/audit_log.py` module
docstring "Tenant-scoped isolation"). Ingestion MUST preserve the
per-tenant boundary:

- **Splunk** — one index per tenant (recommended) OR one index with
  a `tenant_id` field-based ACL on search.
- **Datadog** — tag-based filter using the event's `tenant_id`
  field; per-tenant dashboards and monitors keyed off the tag.
- **Microsoft Sentinel** — one workspace per tenant (recommended for
  hard tenant isolation) OR one workspace with a `tenant_id`-keyed
  Resource-based Access Control (RBAC) overlay.
- **Elastic Stack** — one index per tenant (recommended) OR document-
  level security with a `tenant_id` filter.
- **Grafana Loki** — multi-tenancy via the `X-Scope-OrgID` header;
  one tenant header per platform tenant.
- **Wazuh** — agent group per tenant; rules + alerts scoped per
  group.
- **Sumo Logic** — collector per tenant; per-collector ACL.

**Cross-tenant aggregation in the SIEM is PROHIBITED by default.**
Aggregation across tenants requires per-tenant DPA approval (per the
DPA §5 confidentiality clause + DPA §11 DLP and egress channels
fill-in — the SIEM-side aggregation is itself a data-flow that must
be authorised). When the operator IT team needs cross-tenant
aggregation for legitimate monitoring (e.g., platform-wide
`dependency.cve_found` trend tracking), the aggregation MUST be over
pseudonymised tenant identifiers per `tnv/masking.py::pseudonymise()`
(SHA-256 prefix with per-delivery salt; the salt is held in the
operator's secrets manager per access-control policy §3.6 secrets-
manager-of-record).

### 3.5 Alert routing

Per the Section 2 routing matrix:

- Each `event_type` drives a default routing destination.
- For events that carry `details.severity_tier` (or
  `details.cvss_v4_score`, or `details.risk_tier`, or
  `details.sensitivity_class`), the routing is keyed off the
  combination of `event_type` + the relevant `details.*` field per
  Section 2.3.
- The Section 5 alert-rule starter library codifies the six
  highest-leverage `event_type × details.*` patterns as pseudocode
  the operator IT team can adapt to their SIEM's query language.

### 3.6 Retention alignment

Per `compliance/audit_log_retention.md`:

- The **source `audit_log.jsonl`** retains for **10 years** minimum
  on the operator's laptop / operator IT team's documented backup
  destination.
- The **SIEM-side copy** retains for **at least the same horizon as
  the source** (10 years OR longer per the per-event retention class
  in Section 2). The operator IT team's SIEM retention configuration
  MUST NOT be shorter than the source retention.
- For **life-of-platform events** (events 15-21 in the Section 2.1
  matrix), the SIEM-side retention is **life-of-platform** by
  default. The operator IT team's SIEM configuration carries the
  retention extension via vendor-specific policy (Splunk frozen-data
  archive / Datadog flex storage / Sentinel long-term retention /
  Elasticsearch ILM / Loki object-storage backend / Wazuh archives /
  Sumo Logic Archive).

### 3.7 Honest scope of the ingestion procedure

The procedure documents the **expected steps**; the operator IT
team's tooling executes the steps. The platform does NOT verify the
ingestion is occurring; the platform does NOT detect SIEM-side
backup failures; the platform does NOT alert when the file-tailing
agent stops. A tenant auditor asking "how does the platform verify
that events are being ingested?" gets an honest answer: "the
platform's commitment ends at writing to the JSONL file; the
operator IT team's monitoring of the agent + the backend is the
verification surface." Section 6.4 quarterly review item 3
documents the operator IT team's annual SIEM-side health check
expectation.

---

## Section 4 — Acceptable monitoring-tool inventory

Per the supplier-relationships framework (added 2026-05-23),
monitoring / SIEM backends are Category 5 of 15 supplier categories.
See `compliance/frameworks/supplier_relationships.md` Section 2 for
the cross-category navigation hub.

This section enumerates the **acceptable monitoring backends** the
operator IT team may choose from. The inventory pattern mirrors
`compliance/frameworks/cloud_service_governance.md` Section 2 (cloud
sub-service inventory) — each row carries the vendor identity,
deployment model, cost model, verified compliance attestations, and
tenant-scoping mechanism.

Honest scope statement: **the platform does NOT bundle, install,
configure, or operate any of these tools.** The framework documents
the operator IT team's acceptable choices; per-deployment audit
reviews (per the independent-security-review roadmap §5) verify the
operator's stack against this capability inventory.

### 4.1 The 7-row monitoring-tool inventory

Compliance attestations verified via vendor trust portals on
2026-05-23 (this Section 4 verification is documented in Section
4.2). Where an attestation is paywalled or gated behind a
vendor-account due-diligence package, the row notes "operator must
obtain on request" rather than asserting attestations that cannot
be publicly confirmed.

| # | Tool | Vendor | Deployment | Cost model | Compliance attestations | Tenant scoping |
|---|---|---|---|---|---|---|
| 1 | **Splunk Enterprise / Splunk Cloud** | Splunk Inc. (a Cisco company) | On-prem (Enterprise) or SaaS (Cloud) | Per-GB-ingested + workload-based pricing (paid; multiple SKUs) | SOC 2 Type II + ISO/IEC 27001 + ISO/IEC 27017 + ISO/IEC 27018 + FedRAMP Moderate (Splunk Cloud) + HIPAA + PCI DSS publicly stated on the Splunk Trust portal; full reports gated behind vendor-account due-diligence package (operator must obtain on request from `https://www.splunk.com/en_us/about-us/trust.html`). | Index per tenant (recommended; hard isolation) OR field-based ACL on a shared index. |
| 2 | **Datadog** | Datadog Inc. | SaaS only | Per-host + per-event ingestion + per-GB retention (paid; multiple SKUs) | SOC 2 Type II + ISO/IEC 27001 + ISO/IEC 27017 + ISO/IEC 27018 + HIPAA + FedRAMP Moderate (Datadog Government Cloud) + PCI DSS publicly stated on the Datadog Trust Center; full reports gated behind vendor-account due-diligence package (operator must obtain on request from `https://www.datadoghq.com/trust/`). | Tag-based tenant filter (`tenant_id` as a Datadog tag); per-tenant monitors + dashboards. |
| 3 | **Microsoft Sentinel** | Microsoft | Azure SaaS only | Per-GB-ingested + workspace fees + commitment tiers (paid; multiple SKUs) | SOC 1 + SOC 2 Type II + SOC 3 + ISO/IEC 27001 + ISO/IEC 27017 + ISO/IEC 27018 + ISO/IEC 27701 + FedRAMP High + HIPAA + HITRUST publicly stated on the Microsoft Service Trust Portal; full reports under NDA via the same portal (`https://servicetrust.microsoft.com/`). | Workspace per tenant (recommended; hard isolation) OR Resource-based Access Control (RBAC) within a shared workspace. |
| 4 | **Elastic Stack (Elasticsearch + Kibana + Beats / Logstash)** | Elastic NV | On-prem (open-source + commercial subscription) or SaaS (Elastic Cloud) | Per-resource (on-prem) or per-GB (SaaS); free tier available | SOC 2 Type II + ISO/IEC 27001 publicly stated on the Elastic Trust Center; full reports gated behind vendor-account due-diligence package (operator must obtain on request from `https://www.elastic.co/trust/`). | Index per tenant (recommended) OR Document-Level Security with a `tenant_id`-filtered role. |
| 5 | **Grafana Loki + Grafana** | Grafana Labs | On-prem (open-source) or SaaS (Grafana Cloud Loki) | Free (self-hosted) + paid (Grafana Cloud); per-GB-ingested + active-user pricing for SaaS | SOC 2 Type II + ISO/IEC 27001 publicly stated on the Grafana Trust Center; full reports gated behind vendor-account due-diligence package (operator must obtain on request from `https://grafana.com/trust/`). | Native multi-tenancy via the `X-Scope-OrgID` HTTP header (Loki); one tenant-header value per platform tenant. |
| 6 | **Wazuh** | Wazuh Inc. (open-source community + commercial cloud option) | On-prem (open-source) OR SaaS (Wazuh Cloud, commercial) | Free (self-hosted, fully open-source) + paid (Wazuh Cloud) + commercial support tiers | **Self-hosted: no vendor SOC 2 (the open-source distribution has no vendor-level audit; the operator IT team owns the deployment's attestation if needed via the operator's own SOC 2 scope). Wazuh Cloud (commercial): operator must obtain on request via `https://wazuh.com/cloud/`.** Honest note: Wazuh is the most cost-effective option for operator teams with strong in-house IT capacity, but its self-hosted nature means the platform-vendor attestation chain is shorter than for the other six rows. | Agent group per tenant; rules + alerts + dashboards scoped per group. |
| 7 | **Sumo Logic** | Sumo Logic Inc. | SaaS only | Per-GB-ingested + retention-tier-based pricing (paid; multiple SKUs) | SOC 2 Type II + SOC 3 + ISO/IEC 27001 + FedRAMP Moderate + HIPAA + PCI DSS publicly stated on the Sumo Logic Trust Portal; full reports gated behind vendor-account due-diligence package (operator must obtain on request from `https://www.sumologic.com/trust-portal/`). | Collector per tenant (recommended; hard isolation) OR per-collector ACL within a shared collector. |

### 4.2 Verification trail (2026-05-23)

Each row above lists publicly-stated attestations confirmable via
the vendor's trust portal as of 2026-05-23. Where the trust portal
publishes specific certifications, those are listed. Where the
portal lists certification families but gates the full attestation
text behind an NDA + vendor-account due-diligence package, the row
documents the gate honestly ("operator must obtain on request").

This verification pattern mirrors:
- `compliance/audit/cloud_service_vendor_attestations.md`
  (cloud-service governance vendor row pattern for W&B + Databricks
  Managed MLflow).
- `compliance/frameworks/access_control_policy.md` §3.6.1
  (secrets-manager-of-record table — six vendors with verified
  attestations).
- `compliance/frameworks/access_control_policy.md` §6.5.4
  (PAM-tooling-of-record table — seven vendors with verified
  attestations).

The same posture is preserved here: **publicly-confirmed
attestations only; gated attestations marked "operator must obtain
on request"; no fabricated vendor capabilities.**

### 4.3 Operator IT team choice procedure

The operator IT team selects ONE of the seven tools in Section 4.1
per deployment. Selection criteria (informational, not prescriptive):

- **Tenant-isolation model fit** — substation tenants (BCSI / CEII)
  benefit from hard-isolation patterns (workspace-per-tenant / index-
  per-tenant / collector-per-tenant); agriculture / solar / methane
  tenants may accept tag-based / RBAC-based isolation depending on
  the per-tenant DPA.
- **Cost model fit** — the per-GB-ingested vendors (Splunk / Datadog
  / Microsoft Sentinel / Sumo Logic) are appropriate when the
  operator IT team has budget for paid SaaS; self-hosted options
  (Elastic / Loki / Wazuh) are appropriate when budget is
  constrained and in-house IT capacity is strong.
- **Existing operator IT team tooling** — if the operator IT team
  already runs one of these tools for the broader IT environment
  (Defender / CrowdStrike / endpoint EDR — typically integrates
  with Sentinel or Splunk), reusing the existing deployment is
  usually preferred over a new tool stand-up.
- **Compliance attestation fit** — substation tenants under
  CIP-011-3 R1 information-protection programs may require the
  monitoring tool itself to carry specific attestations (typically
  SOC 2 Type II + FedRAMP for federal-utility tenants).

The framework does NOT prescribe a single tool; the operator IT
team's choice is documented in the per-tenant onboarding checklist
(`compliance/audit/per_tenant_onboarding_checklist.md`).

### 4.4 What the platform does NOT operate

To preserve honest scope: the platform does NOT bundle, install,
configure, or operate any of the seven tools in Section 4.1. The
platform's contribution to monitoring is:

- **Structured event emission** — the 21 documented event types in
  `tnv/audit_log.py::KNOWN_EVENT_TYPES` written to
  `<site_dir>/analysis/audit_log.jsonl` per the documented schema.
- **Documentation of the per-tool capability expectations** — this
  Section 4 + the Section 3 ingestion procedure + the Section 5
  alert-rule library.

The operator IT team's tooling provides the operator-side
capabilities; this framework documents what the operator IT team
SHOULD provide; the per-deployment audit review verifies what the
operator IT team DOES provide. A tenant auditor expecting the
platform to operate a SIEM is referred to this Section 4.4 and to
Section 7 honest scope statement.

---

## Section 5 — Alert-rule library (suggested starting set)

This section documents **six concrete alert rules** the operator IT
team can copy as a starting point and tune per environment. Each
rule is expressed as **pseudocode** (the operator IT team adapts the
syntax to their chosen SIEM — Splunk SPL / Datadog query language /
Kusto for Sentinel / Elasticsearch DSL / LogQL for Loki / Wazuh rule
XML / Sumo Logic search). Each rule cites the IR runbook section or
framework anchor for the actionable response.

Honest scope: **alert rules are STARTING POINTS; the operator IT
team tunes per environment + tenant + monitoring backend.** False-
positive rates above 30% in any quarterly review trigger a Section
6.4 alert-rule effectiveness review.

### 5.1 Rule #1 — NERC CIP classification change (Critical; 1-hour CIP-008-6 clock)

```
TRIGGER:  event_type == "nerc_cip.classification_change"
ACTION:   page operator IT lead AND tenant CIP-008-6 compliance officer
          within 15 minutes of the event firing.
RATIONALE: NERC CIP-008-6 R4 mandates 1-hour-to-E-ISAC notification
          by the tenant for Reportable Cyber Security Incidents.
          The platform-side 15-minute alert window allows ~45
          minutes for tenant-side investigation + decision-to-notify
          before the regulator clock expires. See IR runbook §C.1
          (BCSI inadvertent disclosure) for the full incident-
          response procedure.
ROUTES TO: IR runbook §C.1 (BCSI) + tenant CIP-008-6 notification path
          (per `compliance/agreements/<tenant>.yaml` CIP-008-6 compliance
          officer contact).
SEVERITY:  Critical.
NOTES:     This is the ONLY page-able-within-15-minutes alert. All
          other rules below alert at higher latency (on-call paging
          within 1 hour or quarterly review summary).
```

### 5.2 Rule #2 — Critical CVE in pinned dependency (Critical; 24h-48h fix window)

```
TRIGGER:  event_type == "dependency.cve_found"
          AND (
            details.cvss_v4_score >= 9.0
            OR details.severity_tier == "critical"
            OR <KEV-class match> (operator IT team cross-references
              the CISA KEV catalogue per threat-intel runbook §2 row 3
              + §3 step 4)
          )
ACTION:   notify operator on-call AND operator IT lead;
          open priority remediation per `compliance/frameworks/
          vulnerability_management.md` §3B (Critical 48h fix window);
          document the remediation chain via the §3 six-step patching
          workflow culminating in `dependency.cve_found status=remediated`
          paired audit event.
RATIONALE: CISA KEV-class threats represent active exploitation;
          CVSS v4 ≥9.0 represents the highest severity tier. Both
          require operator-immediate response. See vulnerability-
          management framework §3B for the Critical-tier triage.
ROUTES TO: IR runbook §E.5 (vendor SDK / dependency breakage) +
          vulnerability-management framework §3B; cross-references
          threat-intel runbook §3 step 4 ("Tagged CVEs in pinned
          deps + monitoring framework alert rule #2 jointly drive
          the escalation").
SEVERITY:  Critical (escalated from the default `warning` per the
          Section 2 row 19 routing — the matrix routes at warning
          by default; this rule's CVSS/KEV gate elevates to
          Critical).
NOTES:     A clean SCA scan emits zero `dependency.cve_found` events
          (per `tnv/audit_log.py` docstring lines 169-174 — the
          event fires ONLY when a real CVE is found AND the
          operator passes `-EmitAuditEvent` to `bin/tnv-sca-scan.ps1`).
          The absence of `dependency.cve_found` events is therefore
          the EXPECTED state; the presence of one is the trigger.
```

### 5.3 Rule #3 — Rejected detection in customer deliverable (Warning; audit-trail anomaly)

```
TRIGGER:  event_type == "deliverable.egressed"
          AND <deliverable_path bundle contains rejected detections>
          (operator IT team's SIEM-side correlator joins
          `deliverable.egressed` with `review.state_changed` events
          for the same `details.deliverable_path`; rejected detections
          have `details.review_state ∈ {"rejected", "false_positive"}`
          per `frontend/review_data.py`)
ACTION:   notify operator review queue (operator's per-tenant
          reviewer per access-control policy §2 Reviewer row);
          investigate within 24 hours;
          if confirmed (a rejected detection IS in the egressed
          bundle), escalate to IR runbook §B (detection-output
          incidents).
RATIONALE: Review-state filtering at deliverable-generation time is
          the platform's primary control against publishing
          rejected / false-positive detections. A confirmed rejected
          detection inside an egressed bundle indicates a control
          bypass that needs documented postmortem (per the
          change-management procedure §6 + postmortem template).
ROUTES TO: IR runbook §B (detection-output incidents).
SEVERITY:  Warning (escalated to critical if the deliverable is
          BCSI / CEII per Section 2 row 20 routing).
NOTES:     Absence-of-event variant: when a deliverable is written
          for a `farmer_confidential` / `BCSI` / `CEII` tenant
          (per `data_classification.default_applied` +
          `nerc_cip.classification_change` history) AND the matching
          `data.masked` event is ABSENT for the same deliverable
          path, fire a separate warning rule. The operator IT team
          tunes this absence-detection per SIEM ergonomics — Splunk
          subsearches / Datadog absence monitors / Sentinel scheduled
          analytics rules are all acceptable.
```

### 5.4 Rule #4 — BCSI / CEII `deliverable.egressed` via prohibited channel (Critical; immediate)

```
TRIGGER:  event_type == "deliverable.egressed"
          AND details.sensitivity_class IN ("BCSI", "CEII")
          AND details.channel NOT IN (
            <DLP framework §3 Permitted/Restricted channels for the
            BCSI/CEII row — channels 2 SFTP / 3 customer portal /
            5 physical media / 7 API or webhook (Restricted) /
            8 regulator portal>
          )
ACTION:   invoke IR runbook §C.1 (BCSI inadvertent disclosure) if
          sensitivity_class == "BCSI"; OR
          invoke IR runbook §C.2 (CEII inadvertent disclosure) if
          sensitivity_class == "CEII";
          notify operator IT lead + tenant CIP-008-6 compliance
          officer (BCSI) or tenant FERC contact (CEII) immediately.
RATIONALE: BCSI / CEII via a Prohibited channel (email / cloud-storage
          shared link / cloud sub-service per DLP framework §3.2
          matrix) is the highest-severity DLP violation and triggers
          the 1-hour-to-E-ISAC clock under NERC CIP-008-6 R4 for
          BCSI or FERC notification for CEII. The DLP framework
          §6.1 cross-reference matrix routes this incident type
          to IR runbook §C.1 or §C.2 respectively.
ROUTES TO: DLP framework §6 (DLP-violation IR matrix) +
          IR runbook §C.1 (BCSI) or §C.2 (CEII).
SEVERITY:  Critical.
NOTES:     This rule complements Rule #1 (NERC CIP classification
          change). Rule #1 fires when the classification of a record
          changes (a CIP-relevant operational change); Rule #4 fires
          when an already-classified record EGRESSES via a Prohibited
          channel (a CIP-relevant egress violation). Both route to
          the CIP-008-6 1-hour clock but via different trigger paths.
```

### 5.5 Rule #5 — Pipeline `run_failed` during active P1 / P2 window (High; cascade failure catch)

```
TRIGGER:  event_type == "pipeline.run_failed"
          AND (
            <active P1 incident open in operator IR-tracking>
            OR <business-critical run window — e.g., regulator-deadline
              imminent for methane OOOOb 5-day quantification per
              IR runbook §B.2; CIP-008-6 60-day report due per IR
              runbook §C.1; pen-test retest window open per
              independent-security-review roadmap §5 step 5>
          )
ACTION:   notify operator on-call within 1 hour; correlate the
          `details.actor` field with active incident records;
          if vendor-SDK origin (DJI Terra / FLIR Tools / Pix4D —
          identified via `details.actor`) escalate per IR runbook
          §E.5 (vendor SDK breakage).
RATIONALE: Pipeline failures during incidents indicate cascade
          conditions (the failure may itself be a consequence of
          the ongoing incident OR may compromise the incident
          response's evidence chain). Catching cascade failures
          early reduces the regulator-deadline risk.
ROUTES TO: IR runbook §E.5 (vendor SDK / dependency breakage) if
          vendor-SDK origin; operator on-call queue otherwise.
SEVERITY:  High (matrix severity escalated from the default `warning`
          per Section 2 row 3 — the context of an active P1/P2
          window elevates the routing).
NOTES:     Outside of active P1/P2 windows, `pipeline.run_failed` is
          a `warning`-severity event handled by the operator's
          standard on-call rotation per Section 2 row 3 default
          routing. This rule activates only during the documented
          incident or deadline windows.
```

### 5.6 Rule #6 — Cloud sub-service enabled without per-tenant DPA on file (Critical; immediate)

```
TRIGGER:  event_type == "cloud_service.enabled"
          AND <details.opt_in_form_reference NOT verified against
            `compliance/agreements/<tenant>.yaml` opt-in form
            registry — operator IT team's SIEM-side correlator
            confirms the form is on file>
ACTION:   invoke IR runbook §C.6 (credential compromise / authorisation
          breach) AND cloud-service-governance framework §4.2
          (disablement procedure — the cfg-flag is to be flipped OFF
          pending DPA reconciliation);
          notify operator IT lead + per-tenant DPA holder + sales
          engineering immediately.
RATIONALE: Cloud-service governance framework §3 (governance principles)
          mandates the per-tenant opt-in form is on file BEFORE the
          cfg flag is flipped. A `cloud_service.enabled` event firing
          without a corresponding opt-in form on file indicates a
          control bypass (either an operator error or a malicious
          actor authoring the audit event directly — the audit log's
          best-effort + no-fsync contract makes the second harder to
          detect but possible). This is a working agreement #2
          violation (tenant isolation) + DPA §10 violation.
ROUTES TO: IR runbook §C.6 (credential compromise) + cloud-service-
          governance §4.2 (disablement procedure).
SEVERITY:  Critical.
NOTES:     The opt-in form registry sits at
          `compliance/agreements/<tenant>.yaml` per cloud-service-
          governance §4.1 step 4 ("counter-signed opt-in form filed").
          The SIEM-side correlator either queries the operator IT
          team's document-management system OR (more typically for
          smaller operator teams) the operator IT lead manually
          verifies the form on each fired alert. The framework
          documents the EXPECTATION; the operator IT team
          implements the verification surface per the chosen SIEM.
```

### 5.7 Tuning + maintenance

- **Per-deployment tuning** — alert rules are STARTING POINTS. The
  operator IT team tunes the trigger conditions, the action paths,
  and the severity tiers per the operator's environment, the
  per-tenant DPA, and the chosen SIEM's query ergonomics.
- **False-positive rate review** — any rule's false-positive rate
  above 30% in a Section 6.4 quarterly review triggers an alert-rule
  effectiveness review. The review documents the false-positive
  pattern, adjusts the trigger conditions, and re-baselines.
- **New event types** — when `KNOWN_EVENT_TYPES` grows (per the
  change-management procedure §6.5 audit-log-event category), the
  operator IT team adds matrix Section 2 rows for the new events
  AND evaluates whether a new alert rule is warranted. The
  framework's Section 2 routing matrix is the authoritative event
  list; Section 5's six rules are the actionable starter set.

### 5.8 IR runbook coverage check

Each rule above maps to a documented IR runbook section or
framework anchor:

| Rule # | Rule name | Target IR / framework section | Coverage status |
|---|---|---|---|
| 1 | NERC CIP classification change | IR runbook §C.1 (BCSI inadvertent disclosure) + tenant CIP-008-6 path | Documented in IR §C.1; cross-reference added |
| 2 | Critical CVE in pinned dep | IR runbook §E.5 (vendor SDK / dependency breakage) + vulnerability-management §3B | Documented in IR §E.5 + vulnerability-management framework §3B (already strengthened in the nineteenth follow-up) |
| 3 | Rejected detection in deliverable | IR runbook §B (detection-output incidents) | Documented in IR §B; absence-of-event variant noted |
| 4 | BCSI / CEII via Prohibited channel | DLP framework §6 + IR runbook §C.1 (BCSI) / §C.2 (CEII) | Documented in DLP framework §6.1 cross-reference matrix |
| 5 | Pipeline `run_failed` during P1/P2 window | IR runbook §E.5 (vendor SDK) or operator on-call | Documented in IR §E.5; cascade-condition framing added |
| 6 | Cloud sub-service enabled without DPA | IR runbook §C.6 (credential compromise) + cloud-service-governance §4.2 | Documented in IR §C.6 + cloud-service-governance §4.2 |

All six rules map to a documented IR runbook section or framework
anchor; no rule routes to a TODO or unauthored target.

---

## Section 6 — Operator monitoring runbook (cadence)

This section documents the **per-cadence operator obligations**
implied by the Section 2 routing matrix + Section 5 alert rules.
Operator IT teams adapt the cadence to staffing capacity (consistent
with the IR runbook §2.1 "on-call capacity — honest statement" — the
platform is a single-laptop tool with business-hours-best-effort
on-call).

### 6.1 Real-time

- **Page-able alert rules** — the six alert rules in Section 5 are
  page-able per the documented severity tier. Rule #1 (NERC CIP
  classification change) is page-able within 15 minutes; Rules #2
  / #4 / #6 are page-able within 1 hour; Rules #3 / #5 are
  notification (queue review within 24 hours).
- **IR on-call obligation** — paging follows the operator IT team's
  chosen on-call tooling (PagerDuty / Opsgenie / Splunk On-Call /
  email-only). The platform itself does NOT page; the operator IT
  team's SIEM + on-call tooling does.
- **Operator on-call capacity** — per IR runbook §2.1, the platform
  is **single-laptop-per-operator** with NO dedicated 24/7 SOC.
  "Page-able" here means "the operator IT team's on-call tooling
  fires"; weekend / night response is **best-effort** per the
  honest-scope statement in the IR runbook.

### 6.2 Daily

- **Audit-trail summary dashboard review** — the operator (or
  operator IT lead delegate) reviews the SIEM-side dashboard for:
  - Counts by event type for the prior 24 hours.
  - Anomalies versus the last 7-day baseline (e.g., a 10× spike in
    `extraction.quality_gate_fired` events; a sudden absence of
    `pipeline.run_completed` events; an unexpected `data.destroyed`
    event outside the operator scheduled-deletion procedure).
  - Open paging events (Section 5 rules #1 / #2 / #4 / #6 fired in
    the prior 24 hours).
- **Cadence** — 15-30 minutes business-hours (mirrors the
  threat-intel runbook §3.2 daily-review cadence; the two cadences
  may be combined into a single daily review window).

### 6.3 Weekly

- **Weekly digest review** — covers:
  - `data.masked` events for the prior 7 days — confirm every
    deliverable with `farmer_confidential` / `BCSI` / `CEII`
    sensitivity has a paired `data.masked` event.
  - `data.destroyed` events for the prior 7 days — corroborate
    against the operator scheduled-deletion procedure's quarterly
    audit-trail review (per
    `compliance/runbooks/operator_scheduled_deletion_procedure.md`
    §9).
  - `review.state_changed` events for the prior 7 days — spot-check
    10% for compliance-trail completeness (mirror the destruction-
    procedure's quarterly 10% sample).
  - `external_review.finding_remediated` events for the prior 7
    days (if any external review has been completed — per the
    independent-security-review roadmap §5).
- **Cadence** — 1-2 hours weekly (mirrors threat-intel runbook §3.4
  weekly digest cadence; the two digests may be combined into a
  single weekly review window).

### 6.4 Quarterly

- **Per-tenant audit-log access review** — Q1 / Q2 / Q3 / Q4. Aligns
  with `compliance/frameworks/access_control_policy.md` §5.2
  quarterly access review. Items:
  1. Windows user account audit (per access-control policy §5.2
     item 1).
  2. SIEM-side tenant-isolation review — confirm the per-tenant
     index / workspace / collector / tag scope is preserved; no
     cross-tenant aggregation has occurred without DPA approval per
     Section 3.4.
  3. Alert-rule effectiveness review — per-rule false-positive rate
     for the prior 90 days; any rule above 30% triggers a Section
     5.7 alert-rule effectiveness review.
  4. Vendor-attestation refresh — for the chosen monitoring tool
     (per Section 4.1), confirm the vendor's compliance attestations
     are still in date and the tool is still under support.
- **Cross-references** — `compliance/frameworks/access_control_policy.md`
  §5.2 (quarterly access review cadence anchor);
  `compliance/runbooks/threat_intelligence_consumption.md` §3.5
  (quarterly TI review cadence); `compliance/runbooks/operator_scheduled_deletion_procedure.md`
  §9 (quarterly destruction audit trail review). **Added 2026-05-23
  twenty-sixth follow-up:** the four quarterly review items above
  (per-tenant audit-log access review; SIEM-side tenant-isolation
  review; alert-rule effectiveness review; vendor-attestation
  refresh) are consolidated at
  `compliance/runbooks/quarterly_self_assessment.md` §3.3 alongside
  the seven other quarterly cadences scattered across the framework +
  runbook corpus. The substance of the monitoring quarterly review
  remains anchored in this §6.4; the quarterly self-assessment
  runbook is the unifying schedule.

### 6.5 Annual

- **Full audit-log archival** — per
  `compliance/audit_log_retention.md` retention schedule. The
  operator's SIEM-side retention extension covers the platform's
  10-year audit-log floor and the life-of-platform retention class
  for the 7 lifecycle-bound events (15-21 in the Section 2.1
  matrix). The annual archival confirms the SIEM-side retention
  configuration matches or exceeds the source.
- **SIEM retention review** — confirm the operator IT team's SIEM
  retention configuration is at or above the source retention. Per
  Section 3.6, the SIEM-side retention MUST NOT be shorter than the
  source.
- **Framework review** — this framework's annual review (per the
  header table review cadence row). Items: new `KNOWN_EVENT_TYPES`
  members in the prior year (Section 2 matrix updates); new
  monitoring tools acceptable for inclusion in Section 4 (e.g., new
  market entrants with sufficient attestation density); alert-rule
  library updates from the four quarterly effectiveness reviews.

### 6.6 Cadence summary table

| Cadence | Activity | Reference |
|---|---|---|
| Real-time | Page-able alert rules (Section 5; Rule #1 within 15 min; Rules #2 / #4 / #6 within 1h; Rules #3 / #5 within 24h queue review) | IR runbook §2.1 on-call obligation |
| Daily | Dashboard review (15-30 min); audit-trail anomaly check | This framework §6.2 |
| Weekly | Weekly digest (1-2 hours); `data.masked` / `data.destroyed` / `review.state_changed` corroboration | This framework §6.3; mirrors threat-intel runbook §3.4 |
| Quarterly | Per-tenant access review + tenant-isolation review + alert-rule effectiveness review + vendor-attestation refresh | This framework §6.4; aligns with access-control policy §5.2 |
| Annual | Full audit-log archival; SIEM retention review; framework review | This framework §6.5; aligns with `compliance/audit_log_retention.md` |

---

## Section 7 — Honest scope statement + document control

### 7.1 Honest scope statement

The platform's monitoring is **the structured audit-log emission +
this framework**. The **operator's monitoring is the SIEM-side
ingestion + alert routing + retention** documented in Section 3 +
Section 4 + Section 5 + Section 6. The platform does NOT operate
any SIEM tooling (no platform-internal Splunk wrapper; no platform-
internal Datadog SDK; no platform-internal alert router; no
platform-internal notification system; no platform-internal log
aggregator).

**A.8 Technological theme milestone — zero Gap and zero Partial:**
With this framework's closure of A.8.16 Monitoring activities
(Gap → Implemented basic), the ISO/IEC 27001:2022 A.8 Technological
theme reaches **zero Gap AND zero Partial controls**. Every
mapped Technological control is now either **Implemented** (16
controls), **Operator-dependent** (5 controls, legitimately out of
platform scope), or **N/A** (2 controls — A.8.23 Web filtering;
the platform has no web-browsing surface). This is the first
ISO/IEC 27001:2022 theme to reach this milestone on the platform.
The verdict transition trail across the four most recent
Technological closures:

- A.8.11 Data masking — Gap → Implemented (basic) (fifth + eighth
  follow-ups; `tnv/masking.py` + EXIF ingest scrub).
- A.8.12 Data leakage prevention — Partial → Implemented (basic)
  (eighteenth follow-up; `compliance/frameworks/data_leakage_prevention.md`).
- A.8.32 Change management — Partial → Implemented (basic)
  (twentieth follow-up; `compliance/runbooks/change_management_procedure.md`).
- **A.8.16 Monitoring activities — Gap → Implemented (basic)** (THIS
  framework; twenty-first follow-up).

**"Basic" verdict definition**: documented event-class severity
routing matrix (21 rows in Section 2.1) + ingestion procedure
(Section 3) + acceptable monitoring-tool inventory (7 rows in
Section 4.1) + alert-rule starter library (6 rules in Section 5) +
operator cadence (Section 6) + retention alignment (Section 3.6).

**"Advanced" verdict (not implemented; not on roadmap)**: a
platform-internal SIEM adapter module — operator configures
`cfg["monitoring_backend"] = "splunk"` (or `"datadog"` /
`"sentinel"` / etc.) and the platform's adapter module
(`tnv/monitoring/splunk.py`, `tnv/monitoring/datadog.py`,
`tnv/monitoring/sentinel.py`, etc.) emits each audit event directly
to the configured backend via the vendor's SDK — in addition to
writing to the local JSONL file. The "Advanced" path requires the
platform to take on SIEM-adapter surface area that is currently
outside scope and would materially expand the platform's
responsibility from "single-laptop deliverable-preparation tool"
to "single-laptop deliverable-preparation tool with embedded SIEM
forwarder"; this is not on the platform's roadmap and is honestly
documented as such here. The pattern mirrors the access-control
policy §3.6 secrets-manager-of-record posture (SDK adapter is a
TODO; the policy documents the operator's choice; the platform's
commitment is documentation-grade today).

Customer questionnaires asking "do you have a SIEM that ingests
your audit-log events directly?" must be answered honestly: "No;
the platform emits structured events to a documented JSONL schema;
the operator IT team's chosen monitoring backend (per Section 4
inventory) ingests via the operator IT team's chosen file-tailing
agent; the per-event-class routing matrix and the alert-rule
starter library are documented in this framework."

### 7.2 What is NOT in scope for this framework

- **Operator's broader endpoint-security monitoring** — Defender /
  CrowdStrike / SentinelOne / Carbon Black on the operator's
  Windows laptop, the operator's Intune-managed configuration. This
  is the operator IT team's endpoint-security scope per
  `compliance/frameworks/access_control_policy.md` §1.3 ("operator's
  underlying Windows laptop OS access control — out of scope") and
  the BCP §1.2 scope statement.
- **Operator's network-layer monitoring** — outbound flow telemetry,
  network IDS / IPS, DNS sinkholing, packet capture. Operator IT
  team scope per `compliance/frameworks/iso_27001_control_map.md`
  §A.13.1.1 / A.8.20 (Networks security — Operator-dependent).
- **Customer-side downstream monitoring** — what the customer does
  with a delivered artefact in their own SIEM is the customer's
  responsibility per DPA §4.
- **Threat-intel feed consumption** — the human-feed monitoring path
  covered by `compliance/runbooks/threat_intelligence_consumption.md`
  §3. This framework documents the **machine-event** monitoring
  path; the two are operationally complementary.
- **SIEM-tool-vendor-internal operations** — what Splunk / Datadog /
  Microsoft / Elastic / Grafana / Wazuh / Sumo Logic do with the
  ingested data inside their environments is governed by the
  vendor's own attestations (Section 4.1 column) + the operator IT
  team's vendor agreement, not by this framework.

### 7.3 Document control

| Field | Value |
|---|---|
| Current version | v1.0 — 2026-05-23 |
| Last reviewed | 2026-05-23 |
| Next scheduled review | 2027-05-23 (annual minimum); sooner per the trigger conditions in the header table |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead; per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Sign-off | Compliance lead + Platform owner + Operator IT lead (the framework is referenced from the per-tenant onboarding checklist; operator IT lead must counter-sign before first SIEM ingestion deployment) |

### 7.4 Change log

| Version | Date | Author | Change |
|---|---|---|---|
| v1.0 | 2026-05-23 | `compliance` agent | Initial authoring. 21-row event-class severity + routing matrix (Section 2.1 — verified against `tnv/audit_log.py::KNOWN_EVENT_TYPES`); operator-side ingestion procedure (Section 3 — file-tailing agent path + per-event parsing + tenant scoping + alert routing + retention alignment); seven-row acceptable monitoring-tool inventory (Section 4.1 — Splunk / Datadog / Sentinel / Elastic / Loki / Wazuh / Sumo Logic with verified compliance attestations); six-rule alert-rule starter library (Section 5 — NERC CIP classification change / Critical CVE / Rejected detection in deliverable / BCSI-CEII via Prohibited channel / Pipeline failure during incident window / Cloud sub-service enabled without DPA); operator monitoring cadence (Section 6 — real-time / daily / weekly / quarterly / annual); honest scope statement (Section 7). Closes ISO/IEC 27001:2022 A.8.16 from **Gap** to **Implemented (basic)** — the LAST Gap in the A.8 Technological theme; the theme now stands at **zero Gap AND zero Partial controls** as of 2026-05-23. No new audit-log event types registered (the framework documents how to monitor the existing 21; does NOT add a 22nd, consistent with the hard scope constraint). |

### 7.5 Approval log

| Approver | Role | Date | Signature |
|---|---|---|---|
| `<TODO: assign>` | Compliance lead | TODO | TODO |
| `<TODO: assign>` | Platform owner | TODO | TODO |
| `<TODO: assign>` | Operator IT lead | TODO | TODO |

### 7.6 Cross-references

- `compliance/frameworks/iso_27001_control_map.md` Section 2.4
  A.8.16 — the control verdict transition (Gap → Implemented basic)
  anchored by this framework; Section 2.2 A.8 theme count update
  (zero Gap + zero Partial milestone).
- `compliance/frameworks/data_leakage_prevention.md` — sibling
  framework; this framework mirrors its 7-section authoring shape
  + table style; cross-references for the `deliverable.egressed`
  event routing (Section 2 row 20 + Section 5 rule #4).
- `compliance/frameworks/access_control_policy.md` §5.2 (quarterly
  access review cadence — Section 6.4 of this framework aligns);
  §3.6 (secrets-manager-of-record — the pattern this framework's
  Section 4 vendor inventory follows); §6.5 (PAM brokering — the
  same posture this framework's Section 4 acceptable-tooling pattern
  follows).
- `compliance/frameworks/cloud_service_governance.md` Section 2
  (vendor-attestation pattern this framework's Section 4 inherits);
  §4.2 (disablement procedure — Section 5 alert rule #6 escalation
  target).
- `compliance/audit_log_retention.md` — the per-event retention
  class anchor for the Section 2.1 routing matrix; the source-side
  10-year audit-log floor + life-of-platform regulator-audit-trail
  floor for the seven lifecycle-bound events.
- `compliance/runbooks/incident_response.md` §2 (severity
  classification — Section 5 alert rules route into the IR runbook
  severity tiers); §C.1 (BCSI) + §C.2 (CEII) + §C.6 (credential
  compromise) + §E.5 (vendor SDK breakage) — the IR runbook
  sections the Section 2 + Section 5 routing targets.
- `compliance/runbooks/threat_intelligence_consumption.md` §3
  (the human-feed monitoring path — cross-reference, no
  duplication); §3.5 (quarterly review cadence — Section 6.4 of
  this framework aligns); §4 (escalation matrix — Section 6.4
  vendor-breach review trigger).
- `compliance/frameworks/vulnerability_management.md` §3
  (`dependency.cve_found` event registration); §3B (Critical 48h
  fix window — Section 5 alert rule #2 escalation target).
- `compliance/frameworks/independent_security_review_roadmap.md`
  §5 (P1 / P2 / P3 severity tiers — `external_review.finding_remediated`
  event routing per Section 2 row 18).
- `compliance/runbooks/change_management_procedure.md` §6
  (per-category execution detail — Section 2 row 21 routing for
  `change.merged`); §6.5 (audit-log event registry category — the
  procedure governing future `KNOWN_EVENT_TYPES` extensions that
  expand Section 2.1).
- `compliance/questionnaires/caiq_v4_response_template.md` LOG-01 /
  LOG-02 / LOG-03 — pre-baked answers anchored to this framework
  (refreshed by the twenty-first follow-up).
- `compliance/questionnaires/sig_lite_response_template.md`
  Section L / M (Logging / Monitoring) — pre-baked answers
  anchored to this framework (refreshed by the twenty-first
  follow-up).
- `tnv/audit_log.py::KNOWN_EVENT_TYPES` — the 21-event registry
  this framework's Section 2.1 matrix is built against; no new
  events registered by this framework (the hard scope constraint).

---

*End of `compliance/frameworks/monitoring_activities.md`.*
