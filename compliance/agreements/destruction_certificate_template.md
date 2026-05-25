# Destruction Certificate — Template

| Field | Value |
|---|---|
| Template version | v1.0 — 2026-05-22 |
| Template owner | `compliance` agent |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` §2.4 A.8.10 ("Information deletion"); `compliance/agreements/data_processing_addendum_template.md` §9 (Termination); `docs/compliance/regulatory-threshold-audit-2026-05-22.md` eleventh follow-up |
| Companion procedure | `compliance/runbooks/operator_scheduled_deletion_procedure.md` |
| Standards referenced | NIST SP 800-88 Rev 1 (December 2014); ISO/IEC 27040:2024; IEEE 2883-2022; NERC CIP-011-3 R2; GDPR Article 17; CCPA § 1798.105; CIPSEA / 7 U.S.C. § 2276 |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel review
required before issuing a destruction certificate.** This template is a
fill-in artefact a sales engineer issues per destruction event. It does
NOT create, modify, or release any contractual obligation by itself —
the controlling instrument is the executed Data Processing Addendum
(DPA) and master services agreement (MSA) between the operator and the
data controller.

**Honest scope — what the platform does and does not do**: the platform
RECORDS the destruction via its append-only audit log
(`<site_dir>/analysis/audit_log.jsonl`); the operator EXECUTES the
destruction on the underlying media. The platform does NOT auto-delete,
auto-issue this certificate, or submit it to any regulator. The
operator-side procedure that produces the evidence backing this
certificate lives at
`compliance/runbooks/operator_scheduled_deletion_procedure.md`. This
certificate is INVALID until the corresponding audit-log events
(Section 7) are present in the source audit log.

Both signatures (Section 5) plus audit-log corroboration (Section 7)
are required for validity. A pre-signed certificate without
audit-log corroboration is null.

---

## Section 1 — Certificate header

| Field | Fill-in |
|---|---|
| **Certificate ID** | `DC-YYYY-MM-DD-<seq>` (e.g. `DC-2026-05-22-001`) |
| **Issuer (operator entity) — legal name** | _____________________________ |
| **Issuer — address** | _____________________________ |
| **Issuer — primary point of contact (name, role, email)** | _____________________________ |
| **Recipient (customer / data controller) — legal name** | _____________________________ |
| **Recipient — address** | _____________________________ |
| **Recipient — primary point of contact (name, role, email)** | _____________________________ |
| **Date issued** | YYYY-MM-DD |
| **Effective date of destruction** | YYYY-MM-DD (the calendar date on which the last destruction action in Section 3 completed) |
| **Master agreement reference** | MSA dated YYYY-MM-DD; document version: _____ |
| **DPA reference** | `compliance/agreements/data_processing_addendum_template.md` §9 (Termination — data return / destruction); per-tenant DPA filename: `compliance/agreements/<tenant>.yaml` (BCSI handling agreement) where applicable |
| **Trigger for destruction** | One of: contract termination / verifiable consumer deletion request / end of statutory retention / breach-incident mitigation / customer-instructed deletion. Cross-reference the step in `compliance/runbooks/operator_scheduled_deletion_procedure.md` §1 (Trigger). |

---

## Section 2 — Scope of destruction

### 2.1 Data categories destroyed

Check every category that applies:

- [ ] Raw imagery (`<site_dir>/raw/*`)
- [ ] Detection JSON (`<site_dir>/analysis/*_detections.json`, `*_summary.json`)
- [ ] Deliverable artifacts (`<site_dir>/deliverable*/*.xlsx`, `*.kml`, `*.geojson`, `*.html`)
- [ ] Audit log (**conditional** — see Section 6 below; the audit log is preserved by default per retention schedule)
- [ ] Review-state sidecars (`<site_dir>/analysis/<domain>_review.json`)
- [ ] Masking-policy salt records (per-delivery salts used by `tnv/masking.py`; destroyed alongside the deliverables they protected)
- [ ] Other (specify): _____________________________

### 2.2 Specific datasets

| Field | Fill-in |
|---|---|
| **Tenant ID(s)** | _____________________________ |
| **Mission ID(s)** | _____________________________ (list, or "ALL within date range") |
| **Site ID(s)** | _____________________________ (list, or "ALL within date range") |
| **Date range (`capture_timestamp_utc`)** | From YYYY-MM-DD to YYYY-MM-DD UTC |
| **File count** | _________ |
| **Total bytes** | _________ bytes (≈ ____ GB / ____ TB) |
| **Source directories / object-storage prefixes** | _____________________________ |

The operator MUST attach an enumeration manifest (CSV or JSONL listing
each artefact's path + SHA-256) to this certificate as Annex A. The
enumeration is produced by the audit-log query in
`operator_scheduled_deletion_procedure.md` §2 (Identify scope).

---

## Section 3 — Destruction methods per medium

Sanitization methods are referenced from **NIST SP 800-88 Rev 1**,
*Guidelines for Media Sanitization* (December 2014). Section 2 of that
document defines the three sanitization categories: **Clear** (logical
overwrite using software / firmware), **Purge** (cryptographic erase,
block erase, or degaussing — protects against advanced lab attacks),
and **Destroy** (physical destruction — renders the media unusable).
Per-media-type guidance is in NIST SP 800-88 Rev 1 **Appendix A**.

The operator fills in the rightmost column with the actual verification
evidence collected (vendor tool logs, photographs of physical
destruction, sample re-read attempts, provider deletion confirmations).

| Medium | Sanitization method (NIST 800-88 category) | Standard reference | Verification (operator fills in) |
|---|---|---|---|
| Magnetic hard disk (spinning HDD) | Single-pass overwrite (Clear) or degaussing (Purge) | NIST SP 800-88 Rev 1, Section 2 (Clear / Purge definitions); Appendix A Table A-5 (Magnetic Media) | Re-read a random sample of ≥1000 sectors and assert all unintelligible; OR degausser model + cycle log |
| SSD (NAND flash) | Cryptographic erase (ATA Secure Erase / NVMe Format with cryptographic-erase option) — Purge; OR physical destruction (Destroy) | NIST SP 800-88 Rev 1, Section 2 (Cryptographic Erase under Purge); Appendix A Table A-8 (Flash Memory-Based Storage Device Sanitization) | Vendor tool log file (drive model, serial number, command issued, completion status); for physical destruction: dated photograph of destroyed media + chain-of-custody form |
| Removable media (USB stick, SD card, microSD) | Cryptographic erase if the device supports it (Purge); otherwise physical destruction by shredding (Destroy) | NIST SP 800-88 Rev 1, Section 2; Appendix A Table A-8 (flash-based USB / SD) | Photograph of shredded media; chain-of-custody form with shredder operator's signature |
| Optical media (CD / DVD / Blu-ray) | Physical destruction (Destroy) — incineration, shredding, or pulverising | NIST SP 800-88 Rev 1, Section 2; Appendix A Table A-7 (Optical Media Sanitization) | Photograph of destroyed media; chain-of-custody form |
| Cloud-stored backups (S3, GCS, Azure Blob, etc.) | Provider-issued deletion (Clear or Purge depending on provider) plus verification per the provider's published sanitization procedure | NIST SP 800-88 Rev 1 Section 4 (Roles and Responsibilities — service provider obligations); the provider's published sanitization attestation (e.g., AWS S3 deletion semantics; Azure Blob Storage data destruction documentation) | Provider's deletion confirmation receipt + downloaded deletion log; for cryptographically-erased buckets (server-side encryption with customer-managed keys destroyed), include the KMS key-deletion confirmation |
| Operator laptop file deletion (in-place, drive remains in service) | OS-level secure delete (Clear) — `cipher /w:<drive>` on Windows; `sdelete` from Sysinternals; equivalent on macOS / Linux | NIST SP 800-88 Rev 1, Section 2 (Clear definition); Appendix A guidance for the drive type underneath (Table A-5 for HDD; Table A-8 for SSD) | OS-level deletion command log; before/after directory listing showing file absence; SHA-256 of the directory tree before and after (the "after" SHA reflects only the non-destroyed contents) |

**Honest note on Cryptographic Erase (CE)**: when CE is used (typical
for SSDs and for cloud-encrypted buckets), the sanitization is achieved
by destroying the encryption key, not by overwriting every block. The
operator's verification evidence must include proof of key destruction
(e.g., KMS key state = `Deleted`, provider's key-destruction
confirmation). Re-reading sample sectors is NOT a meaningful
verification for CE.

**Honest note on Cloud-stored backups**: cloud provider deletion is
**asynchronous** in the general case. The operator records the
provider's deletion-request acknowledgement and the provider's
deletion-completion confirmation as two separate verification artifacts
when both are available. Where the provider only acknowledges receipt
(not completion), document the limit.

---

## Section 4 — Standards & frameworks referenced

### 4.1 Sanitization standards (the "how" of destruction)

- **NIST SP 800-88 Rev 1**, *Guidelines for Media Sanitization*
  (December 2014). Section 2 defines Clear / Purge / Destroy. Appendix
  A contains the per-media-type tables (Table A-5 Magnetic; Table A-7
  Optical; Table A-8 Flash). **Note**: NIST SP 800-88 Rev 1 was
  withdrawn by NIST on 2025-09-26 and superseded by NIST SP 800-88 Rev
  2 (which references IEEE 2883-2022 for technique selection). The
  platform continues to cite Rev 1 because (a) most operator tooling
  and procurement documents still reference Rev 1 by name; (b) the
  technique categories and per-media tables remain substantively the
  same in Rev 2. Operators may instead cite Rev 2 if their internal
  policy requires; the certificate scope is unaffected.
- **ISO/IEC 27040:2024**, *Information technology — Security
  techniques — Storage security*. Section 6 (Storage security
  controls) and Annex A cover storage sanitization at the
  storage-system layer; aligned with NIST 800-88 categories.
- **IEEE 2883-2022**, *IEEE Standard for Sanitizing Storage*. Defines
  Clear / Purge / Destroy aligned with the NIST categories and
  provides device-specific guidance for modern flash and shingled
  magnetic recording (SMR) drives.

### 4.2 Per-jurisdiction destruction-obligation clocks (the "when" of destruction)

The destruction-obligation clock varies per jurisdiction and per
trigger. The certificate operator MUST identify which clock(s) drove
this destruction event and document the source of authority in Section
6 (Retention exceptions) where any clock is suspended.

| Jurisdiction / framework | Clock | Source of authority |
|---|---|---|
| **EU GDPR Article 17** (Right to erasure / right to be forgotten) | "Without undue delay"; supervisory authority guidance interprets this as ≤ 1 month from a valid data-subject request | Regulation (EU) 2016/679 Article 17(1); Article 12(3) on response timing |
| **California CCPA § 1798.105** (Consumers' Right to Delete) | Verifiable consumer request triggers deletion duty; per § 1798.130 the business response window is 45 days from receipt (extendable once by an additional 45 days with notice) | Cal. Civ. Code § 1798.105 (deletion duty); Cal. Civ. Code § 1798.130 (45-day response window) |
| **CIPSEA / 7 U.S.C. § 2276** (Agricultural data — NASS confidentiality) | NASS-collected farmer data is governed by CIPSEA confidentiality and the Agriculture Act § 2276 confidentiality provisions; destruction provisions are per the operator's NASS agreement (case-specific) and the controlling MSA. The platform does NOT submit to NASS automatically (per DPA §3.5). | Confidential Information Protection and Statistical Efficiency Act (Title V, P.L. 107-347, as amended by the Foundations for Evidence-Based Policymaking Act of 2018); 7 U.S.C. § 2276 |
| **NERC CIP-011-3 R2** (Substation BCSI — BES Cyber System Information reuse and disposal) | Secure disposal (clearing, purging, destroying, or alternative protective measures) is required prior to release of the BES Cyber Asset from the Physical Security Perimeter; evidence retained per CMEP audit cycle | NERC Reliability Standard CIP-011-3, Requirement R2, Table R2 ("BES Cyber Asset Reuse and Disposal"); CMEP 6-year audit lookback drives evidence-retention floor (`compliance/audit_log_retention.md` "Substation imagery access log entries — 6 years") |
| **State data-breach laws** (when destruction is the operator's mitigation step for a state-law incident) | Per the state matrix at `compliance/jurisdictions/us_state_breach_notification_matrix.md` (10 in-scope states: TX, CA, CO, NM, IA, IN, NY, IL, WA, FL). Destruction itself does not have a state-law clock; the state-law clock applies to the breach notification of which destruction is the remediation. | `compliance/jurisdictions/us_state_breach_notification_matrix.md` |

---

## Section 5 — Witness / attestation

### 5.1 Operator attestation

| Field | Value |
|---|---|
| Name | _____________________________ |
| Title / role | _____________________________ |
| Signature | _____________________________ |
| Date | YYYY-MM-DD |

I, the undersigned, attest that the data described in Section 2 has
been destroyed per the methods described in Section 3, on the
effective date stated in Section 1, and that the audit-log events
listed in Section 7 corroborate the destruction.

### 5.2 Witness attestation (independent — typically operator IT lead or compliance lead, NOT the executing operator)

| Field | Value |
|---|---|
| Name | _____________________________ |
| Title / role | _____________________________ |
| Signature | _____________________________ |
| Date | YYYY-MM-DD |

I, the undersigned, attest that I witnessed the destruction process
described in Section 3 or reviewed the audit-log corroboration in
Section 7 against the destruction-scope manifest in Annex A, and that
the destruction was executed per the method declared.

### 5.3 Recipient acknowledgement (counter-signature — optional but recommended per DPA)

| Field | Value |
|---|---|
| Name | _____________________________ |
| Title / role | _____________________________ |
| Signature | _____________________________ |
| Date | YYYY-MM-DD |

I, the undersigned, on behalf of the recipient / data controller,
acknowledge receipt of this Destruction Certificate.

---

## Section 6 — Retention exceptions (audit-trail preservation)

This section is the load-bearing honesty section of the certificate.
Read carefully.

### 6.1 Audit log is preserved beyond the effective date

The platform's append-only audit log at
`<site_dir>/analysis/audit_log.jsonl` is **preserved** beyond the
destruction effective date stated in Section 1, per the retention
schedule documented in `compliance/audit_log_retention.md` (10-year
minimum retention; some event classes retained longer — see §6.3
below).

**What the audit log records about destroyed data**: detection_ids,
tenant_ids, deliverable paths, masking-policy summaries (witness hash
of the salt only; the salt itself is never logged), event timestamps,
event types, and the actor who performed the destruction.

**What the audit log does NOT contain**: the destroyed data itself.
The platform's audit log records *events involving* the destroyed
data; it does not embed raw imagery, detection geometry bytes, or
full detection records (per `tnv/audit_log.py` "no PII / no large
blobs in details" rule).

This is the structural integrity contract: a regulator or auditor can
later ask "was this destruction performed?" and reconstruct the answer
from the audit log without needing access to the destroyed data.

### 6.2 Legal hold materials

Any data subject to an active litigation hold notice or subpoena is
**excluded** from the destruction scope. The operator MUST list each
active hold separately below:

| Hold notice | Source of authority (case number / counsel reference / regulator instrument) | Scope of held data |
|---|---|---|
| _________ | _________ | _________ |
| _________ | _________ | _________ |

Cross-reference: `compliance/runbooks/incident_response.md` §D.3
(Litigation hold notice) — the IR runbook is the source procedure for
opening and tracking a litigation hold; this certificate Section 6.2
is the destruction-time honour-the-hold checkpoint.

### 6.3 Statutory retention requirements

Any data subject to a longer statutory retention requirement is
**preserved** per the per-jurisdiction clock. Common cases for this
platform:

| Statutory retention | Clock | Affected data |
|---|---|---|
| **NERC CIP-011-3 R2 evidence** | ≥ 3 years (audit log access entries: 6 years per CMEP cycle — see `audit_log_retention.md` "Substation imagery access log entries") | Substation BCSI access-log audit-log entries |
| **EPA OOOOb (40 CFR 60.5420b) methane recordkeeping** | ≥ 5 years (platform default: 7) | Methane detection records supporting any operator-side third-party notification |
| **PHMSA 49 CFR 192.709** | ≥ 5 years to life-of-pipeline depending on record type | Pipeline leak survey supporting evidence |
| **Solar PV thermal inspection — warranty evidence** | Module warranty period (typ. 25-30 years) | Solar detection records cited as warranty evidence |
| **USDA RMA crop-insurance referenced agriculture data** | 7 years | Farmer-confidential records cited in an RMA submission |
| **CIPSEA Statistical-policy records** | Per the operator's NASS agreement | NASS-derived agricultural statistics records |

If the destruction scope in Section 2 intersects any of these
categories, the operator MUST list the specific retention exception
below, with the source of authority for each:

| Specific retention exception applied to this destruction | Source of authority (regulation citation OR active hold case number) | Affected mission_id / site_id / detection_id list |
|---|---|---|
| _________ | _________ | _________ |
| _________ | _________ | _________ |
| _________ | _________ | _________ |

### 6.4 Honesty rule

The destroyed data is gone. The audit-log entries *about* the
destroyed data are preserved per §6.1. Any retention exception per
§6.3 expands the preserved set; it does NOT re-include destroyed
data in the audit log's payload.

---

## Section 7 — Audit-log reference

This certificate is INVALID until the corresponding audit-log events
are present in the source audit log
(`<site_dir>/analysis/audit_log.jsonl`). The operator pre-signs nothing.

### 7.1 `data.destroyed` events

One audit event MUST be emitted per artefact destroyed. List the
events below (event timestamps + event types). Use the
`tnv.audit_log.read_events()` API or the
`bin/tnv-audit-tail.ps1 -EventType data.destroyed` helper to enumerate.

| Event timestamp (UTC) | Event type | tenant_id | site_id | mission_id | Artefact reference (detection_id / deliverable_path) | Medium / method (Section 3 row) |
|---|---|---|---|---|---|---|
| `YYYY-MM-DDTHH:MM:SS+00:00` | `data.destroyed` | _________ | _________ | _________ | _________ | _________ |
| `YYYY-MM-DDTHH:MM:SS+00:00` | `data.destroyed` | _________ | _________ | _________ | _________ | _________ |

### 7.2 `data.destruction_certificate_issued` event

One audit event MUST be emitted when this certificate is signed and
corroborated. Single row:

| Event timestamp (UTC) | Event type | certificate_id | recipient | scope_summary | audit_event_count (# of `data.destroyed` events covered) |
|---|---|---|---|---|---|
| `YYYY-MM-DDTHH:MM:SS+00:00` | `data.destruction_certificate_issued` | `DC-YYYY-MM-DD-<seq>` | _________ | _________ | _________ |

### 7.3 Validity rule

If §7.1 or §7.2 cannot be filled in from the audit log, the
certificate is INVALID and MUST NOT be issued. The operator returns
to `compliance/runbooks/operator_scheduled_deletion_procedure.md` §5
(Emit `data.destroyed` audit events) before re-attempting issuance.

---

## Section 8 — Certificate validity & lifecycle

### 8.1 Validity

This certificate is valid upon ALL of:

1. Operator signature (Section 5.1), with name + date.
2. Witness signature (Section 5.2), independent of the operator.
3. Audit-log corroboration (Section 7) for every artefact in Section 2.
4. Retention-exception list (Section 6.3) populated where any
   statutory retention applies.

Recipient counter-signature (Section 5.3) is optional but recommended
per DPA §9.

### 8.2 Storage

- **Issuer's copy** retained in
  `compliance/agreements/destruction_certificates/issued/<certificate_id>.md`
  (`<TODO: create the directory on first issuance>`) for the
  retention period per `compliance/audit_log_retention.md` (the
  `data.destruction_certificate_issued` event is retained for the life
  of the platform per regulator-audit-trail floor; the certificate
  file itself follows the **7-year** incident-record retention class
  as a paired artefact, OR longer if any retention exception in
  Section 6.3 applies).
- **Recipient's copy** retained in the recipient's own document
  management system per their internal retention policy.

### 8.3 Voiding a certificate

If, after issuance, it is discovered that data covered by this
certificate was NOT actually destroyed (e.g., a backup copy survived,
a tenant identifies an artefact the destruction missed), the
certificate is VOIDED via the following procedure:

1. The operator emits a `certificate_void` annotation in the audit log
   (today: emit a `data.destruction_certificate_issued` event with
   `details.void_of = "<certificate_id>"` and
   `details.void_reason = "<text>"`; no separate event type is
   registered today — this avoids audit-log schema churn).
2. A revised certificate (new `certificate_id`, e.g.
   `DC-YYYY-MM-DD-<seq>-rev`) is issued covering the actually-destroyed
   scope.
3. The voided certificate is retained alongside the revised one; the
   void annotation is the audit trail linking the two.

### 8.4 Modification

This certificate is immutable post-signature. Any correction issues a
new certificate per §8.3.

---

## Annex A — Destruction-scope manifest (attach)

Attach the CSV or JSONL manifest produced per
`compliance/runbooks/operator_scheduled_deletion_procedure.md` §2,
enumerating every destroyed artefact's path + SHA-256 + size + last
modification timestamp. The manifest must reconcile to the
`audit_event_count` in Section 7.2.

Minimum columns for the manifest:

- `artefact_path` — relative to `<site_dir>` or absolute storage URI
- `sha256` — content hash of the artefact at destruction time
- `bytes` — file size at destruction time
- `mtime_utc` — last modification timestamp
- `tenant_id` / `site_id` / `mission_id` — tenant-isolation triple
- `medium` — the Section 3 row that governs this artefact's
  sanitization method
- `destruction_event_timestamp_utc` — links to the `data.destroyed`
  audit event timestamp

---

## Cross-references

- `compliance/runbooks/operator_scheduled_deletion_procedure.md` — the
  step-by-step operator procedure that produces the evidence backing
  this certificate.
- `compliance/audit_log_retention.md` — retention schedule the
  certificate's audit-log events flow into; explicitly references the
  two new event types (`data.destroyed`,
  `data.destruction_certificate_issued`) added by this deliverable.
- `compliance/agreements/data_processing_addendum_template.md` §9 —
  the contractual termination clause that triggers issuance of this
  certificate.
- `compliance/frameworks/iso_27001_control_map.md` §2.4 A.8.10 — the
  ISO/IEC 27001:2022 control this certificate template helps close
  from **Partial** to **Implemented (basic)**.
- `compliance/runbooks/incident_response.md` D.1 (regulator records
  request) — destruction certificates corresponding to the requested
  time window must be included in the regulator response bundle. §D.3
  (litigation hold) — destruction is suspended for held data per
  Section 6.2.
- `compliance/jurisdictions/us_state_breach_notification_matrix.md` —
  per-state breach-notification clocks where destruction is the
  operator's mitigation for a state-law incident.
- `tnv/audit_log.py` — append-only structured audit logger; the
  `data.destroyed` and `data.destruction_certificate_issued` event
  types are registered in `KNOWN_EVENT_TYPES`.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
  eleventh follow-up — parent audit document recording this
  deliverable.

---

## Change log

| Version | Date | Author | Summary |
|---|---|---|---|
| v1.0 | 2026-05-22 | `compliance` agent | Initial authored template. Closes ISO/IEC 27001:2022 A.8.10 from **Partial** to **Implemented (basic)** alongside the operator-side scheduled-deletion procedure. Cites NIST SP 800-88 Rev 1 Section 2 + Appendix A (Tables A-5, A-7, A-8); ISO/IEC 27040:2024; IEEE 2883-2022; NERC CIP-011-3 R2; GDPR Article 17; CCPA § 1798.105 + § 1798.130; CIPSEA / 7 U.S.C. § 2276. Honest preamble (template is not legal advice; platform records, operator executes). Section 6 explicitly preserves the audit log while destroying the data the audit log describes. Two new audit-log event types registered: `data.destroyed`, `data.destruction_certificate_issued`. |
