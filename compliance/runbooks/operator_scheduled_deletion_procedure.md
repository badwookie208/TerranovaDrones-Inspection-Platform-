# Operator Scheduled-Deletion Procedure

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-22 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 + §2.3 — Operator IT lead (executes destruction) + Counsel (DPA + litigation-hold review); per-deployment instances at compliance/runbooks/itlead_succession.md + compliance/runbooks/counsel_succession.md>` |
| Compliance agent | `compliance` (Anthropic Claude Code agent persona) |
| Companion artefact | `compliance/agreements/destruction_certificate_template.md` |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` §2.4 A.8.10 ("Information deletion"); `compliance/agreements/data_processing_addendum_template.md` §9 (Termination); `docs/compliance/regulatory-threshold-audit-2026-05-22.md` eleventh follow-up |
| Review cadence | Annual minimum; after every issued destruction certificate (quarterly compliance review samples 10% of issued certificates — see §9) |
| Standards referenced | NIST SP 800-88 Rev 1; ISO/IEC 27040:2024; IEEE 2883-2022; NERC CIP-011-3 R2; ISO/IEC 27001:2022 A.8.10 |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before issuing a destruction certificate.**

This runbook is the operator-side procedure that produces the audit-log
events and verification evidence backing every Destruction Certificate
issued from `compliance/agreements/destruction_certificate_template.md`.
It mirrors the per-incident sub-section structure of the incident
response runbook (`compliance/runbooks/incident_response.md` §3) but
applies to a **planned** deletion event rather than an incident.

### Platform's role — honest division of responsibility

- The **platform** RECORDS the destruction via its append-only audit
  log at `<site_dir>/analysis/audit_log.jsonl`. The platform does not
  auto-delete, auto-issue the certificate, or submit it to any
  regulator.
- The **operator** EXECUTES the destruction on the underlying media
  (HDDs, SSDs, USBs, optical media, cloud-stored backups, in-place
  operator-laptop files) per NIST SP 800-88 Rev 1 categories.
- The **sales engineer / compliance lead** issues the certificate
  using the template, after audit-log corroboration is in place.

### Companion BCP cross-reference

The Business Continuity Plan
(`compliance/runbooks/business_continuity_plan.md`) covers **recovery**
of work product. This runbook covers **planned destruction** of work
product. The two are intentionally opposite-direction lifecycle
documents — the BCP says "restore from backup"; this runbook says
"sanitize the backup".

---

## 1. Trigger

Identify which trigger initiated this destruction event. Document the
trigger in Section 1 of the certificate (the "Trigger for destruction"
row) before proceeding.

| Trigger | Source of authority | Typical clock |
|---|---|---|
| **Contract termination** | Master Services Agreement (MSA) termination clause + DPA §9 | Within 30 days of termination (per the platform's default DPA §9) |
| **Customer's verifiable consumer deletion request (CCPA / state equivalent)** | Cal. Civ. Code § 1798.105 (CCPA right to delete); Cal. Civ. Code § 1798.130 (response window — 45 days from receipt, extendable once by 45 days with notice) | 45 days from receipt of verifiable request |
| **EU data-subject erasure request (GDPR Article 17)** | Regulation (EU) 2016/679 Article 17 (Right to erasure); Article 12(3) (response timing — without undue delay, generally ≤ 1 month) | Without undue delay (≤ 1 month) |
| **End of statutory retention period** | `compliance/audit_log_retention.md` per-record-type retention matrix | Per the matrix; destruction proceeds upon retention expiry, NOT during it |
| **Breach-incident mitigation** | Per the affected tenant's domicile state — see `compliance/jurisdictions/us_state_breach_notification_matrix.md` | Per the state-law clock for the breach notification of which destruction is the remediation |
| **NERC CIP-011-3 R2 reuse / disposal** | NERC Reliability Standard CIP-011-3, Requirement R2 (BES Cyber Asset Reuse and Disposal) | Prior to release of the Cyber Asset from the Physical Security Perimeter |

If the trigger does not match any row above, **halt and escalate to
counsel** before proceeding. Custom triggers may exist but are not
covered by this runbook's default-issued certificate template.

---

## 2. Identify scope

Enumerate every artefact tied to the tenant + date range in the trigger.

### 2.1 Query the audit log

Use the platform's audit-log read API to enumerate every event that
touched the affected tenant + date range:

```python
from pathlib import Path
from tnv.audit_log import read_events

site_dir = Path("sites/<tenant-slug>-<date>")
events = read_events(
    site_dir,
    # No event_type filter — pull EVERY event touching the tenant
    # in the date range.
    since=datetime(2025, 1, 1, tzinfo=timezone.utc),  # adjust
)

# Filter to events for the affected tenant_id.
tenant_events = [e for e in events if e["tenant_id"] == "<tenant-id>"]
```

Alternatively, the operator helper:

```powershell
.\bin\tnv-audit-tail.ps1 -SiteDir sites\<tenant-slug>-<date>
```

### 2.2 Enumerate artefacts on disk

Walk every `<site_dir>` for the affected tenant. The platform's
canonical site-directory tree is:

```
sites/<tenant-slug>-<YYYY-MM-DD>/
├── raw/                            # raw imagery
├── analysis/
│   ├── *_detections.json           # detection records
│   ├── *_summary.json              # summary roll-ups
│   ├── <domain>_review.json        # review-state sidecars
│   └── audit_log.jsonl             # PRESERVE — see §6 of the certificate
├── deliverable*/                   # XLSX, KML, GeoJSON, HTML reports
└── ... (per-tenant overrides)
```

For every artefact, capture:

- `artefact_path` (relative to `<site_dir>` or absolute storage URI)
- `sha256` (use `tnv/ingest_scrub.py::_sha256_file` or `Get-FileHash -Algorithm SHA256` on Windows)
- `bytes` (file size)
- `mtime_utc` (last modification timestamp)
- `tenant_id` / `site_id` / `mission_id`
- `medium` (the row in the certificate's Section 3 table that
  governs this artefact's sanitization method)

### 2.3 Cross-check against backups

For every site directory under destruction scope, identify every
backup copy (operator IT's S3 / Azure Blob / GCS bucket, local NAS,
external HDD, off-site archive). The destruction scope MUST include
the backups; missing a backup is the #1 reason certificates get
voided later (per certificate §8.3).

Document each backup destination in Annex A of the certificate.

### 2.4 Produce the destruction-scope manifest

The output of step 2 is a CSV or JSONL manifest attached to the
certificate as Annex A. The manifest is the source of truth for the
destruction event.

---

## 3. Plan retention exceptions

Apply litigation-hold list + statutory-retention requirements to the
enumerated scope. Anything matching a hold OR a longer statutory
retention is REMOVED from the destruction scope and listed in
certificate §6.2 (legal hold) or §6.3 (statutory retention).

### 3.1 Litigation hold

Cross-reference `compliance/runbooks/incident_response.md` §D.3
(Litigation hold notice). Pull the active hold list from
`compliance/incidents/litigation_holds/active.yaml` (`<TODO: create
this file on first hold>`). Any artefact in the destruction scope
that falls under an active hold is REMOVED.

### 3.2 Statutory retention

Cross-reference `compliance/audit_log_retention.md`. The clocks that
matter most for the platform's domains:

| Domain | Trigger of long retention | Floor |
|---|---|---|
| Substation BCSI | NERC CIP-011-3 R2 evidence; CMEP 6-year audit cycle | 3 years minimum; 6 years for access-log entries |
| Methane | EPA OOOOb 40 CFR 60.5420b | 5 years (platform default: 7) |
| Pipeline | PHMSA 49 CFR 192.709 | 5 years to life-of-pipeline |
| Solar | Module warranty period | 25-30 years |
| Agriculture | USDA RMA crop-insurance reference | 7 years where referenced |
| Audit log | Platform policy / CIP-011-3 R2 evidence | 10 years minimum |

Anything matching is REMOVED from destruction scope, listed in
certificate §6.3.

### 3.3 Produce final destruction scope

After removing legal-hold and statutory-retention artefacts, the
result is the **final destruction scope**. This is what gets
sanitized in §4.

If the final destruction scope is empty (everything is under hold or
retention), HALT and document the outcome. No destruction occurs; no
certificate is issued.

---

## 4. Execute destruction

Apply the NIST SP 800-88 Rev 1 sanitization method per medium type
identified in §2.

### 4.1 Per-medium method

Match each artefact in the final scope to a row in certificate §3
(the destruction-methods table). The method category is **Clear**,
**Purge**, or **Destroy** per NIST SP 800-88 Rev 1 Section 2; the
per-media specifics are in **Appendix A** of the same document
(Table A-5 Magnetic, Table A-7 Optical, Table A-8 Flash).

Common operations for the platform's typical posture:

- **Operator laptop file deletion (in-place, drive remains in
  service)**: `cipher /w:C:\path\to\site_dir` on Windows; equivalent
  on macOS / Linux. NIST 800-88 Clear category.
- **SSD secure erase**: ATA Secure Erase via the vendor's tool (e.g.,
  Samsung Magician, Crucial Storage Executive); NVMe Format with the
  secure-erase option via `nvme-cli`. NIST 800-88 Purge category
  (Cryptographic Erase).
- **Cloud-stored backups**: invoke the provider's delete API; if the
  bucket is encrypted with a customer-managed key, destroy the KMS
  key as well (Cryptographic Erase). Capture the provider's deletion
  confirmation.
- **Removable media (USB, SD)**: cryptographic erase if supported;
  otherwise physical destruction (shredding). NIST 800-88 Purge or
  Destroy.

### 4.2 Document the method

For every artefact destroyed, capture:

- Method category (Clear / Purge / Destroy)
- Specific command / tool invoked
- Timestamp of completion (UTC)
- Operator who executed

This information flows into the certificate's §3 verification column.

---

## 5. Emit `data.destroyed` audit events

**One audit event per artefact destroyed.** The platform does NOT
auto-emit these events — the operator EXECUTES the destruction (on
the underlying media), and the operator EMITS the corresponding
audit event after each artefact is sanitized.

### 5.1 Emit procedure

Today, the operator uses a Python REPL or short script invoking
`tnv.audit_log.emit` directly:

```python
from pathlib import Path
from tnv.audit_log import emit

site_dir = Path("sites/<tenant-slug>-<date>")

emit(
    site_dir,
    event_type="data.destroyed",
    severity="notice",
    tenant_id="<tenant-id>",
    site_id="<site-id>",
    mission_id="<mission-id>",
    domain="<methane|solar|substation|agriculture|platform>",
    actor="operator:<name>",
    details={
        "artefact_path": "<relative-or-uri>",
        "sha256_before_destruction": "<hex>",
        "bytes": <int>,
        "medium": "<one of: magnetic_hdd | ssd_nand | removable_media | optical_media | cloud_backup | operator_laptop_inplace>",
        "method": "<one of: clear | purge | destroy>",
        "method_specific": "<e.g. 'cipher /w' | 'ATA Secure Erase' | 'KMS key deletion' | 'physical shredder'>",
        "verification_method": "<e.g. 'sample-resector re-read' | 'vendor tool log' | 'KMS key state=Deleted' | 'photograph of shredded media'>",
        "destruction_trigger": "<one of: contract_termination | ccpa_request | gdpr_erasure | retention_expiry | breach_mitigation | cip_011_r2>",
        "certificate_id_pending": "<DC-YYYY-MM-DD-seq>",
    },
)
```

A future helper (`bin/tnv-destroy.ps1`, `<TODO>`) may batch-emit
these events from a destruction-scope manifest CSV; today the
operator emits them inline.

### 5.2 Per-artefact emission

The procedure is:

1. Sanitize artefact A.
2. Verify (per §6 below).
3. Emit one `data.destroyed` event referencing artefact A.
4. Move to artefact B.

Do NOT batch-emit `data.destroyed` events for artefacts not yet
verified. The event ordering must reflect actual destruction
completion.

### 5.3 Failure handling

If an artefact's destruction fails (e.g., the SSD secure-erase
command errors, the cloud provider returns an error on delete),
DO NOT emit a `data.destroyed` event for that artefact. Document
the failure separately and re-attempt. The certificate covers only
successfully-destroyed artefacts.

---

## 6. Verify destruction

Re-read random samples per the method category. Fill in the
verification column in the certificate's Section 3 row.

### 6.1 Per-category verification

- **Clear (overwrite)**: re-read a random sample of ≥1000 sectors;
  assert all are unintelligible (random / zero / overwrite pattern).
  Compare against the destruction-scope manifest's `sha256` — the
  current SHA must differ from the pre-destruction SHA.
- **Purge (cryptographic erase, block erase, degaussing)**: vendor
  tool log file confirming successful execution. For cryptographic
  erase, the verification is the KMS key destruction confirmation
  (state = `Deleted`); re-reading sectors is NOT meaningful because
  the ciphertext is still on disk — it is just unreadable.
- **Destroy (physical)**: dated photograph of the destroyed media +
  chain-of-custody form. The photograph must show the media in a
  manifestly destroyed state (shards, holes, etc.).
- **Cloud-stored backups**: provider's deletion confirmation receipt
  + downloaded deletion log.

### 6.2 Record verification

Each verification record is attached to the certificate as
supporting documentation (in addition to Annex A's destruction-scope
manifest). The audit event's `details.verification_method` field
points to the verification artefact (vendor tool log path,
photograph filename, KMS confirmation receipt number).

---

## 7. Issue certificate

After §5 + §6 are complete for every artefact in the final
destruction scope, the sales engineer / compliance lead fills in the
template at `compliance/agreements/destruction_certificate_template.md`.

### 7.1 Pre-issuance checklist

- [ ] Section 1 — Certificate header complete (including DPA reference).
- [ ] Section 2 — Scope of destruction complete; Annex A manifest
      attached.
- [ ] Section 3 — Destruction methods filled in; verification column
      populated.
- [ ] Section 4 — Standards & frameworks left as-is from template
      (no fill-in required).
- [ ] Section 5.1 — Operator signature + date.
- [ ] Section 5.2 — Witness signature + date (independent of
      operator; typically operator IT lead or compliance lead).
- [ ] Section 6.2 — Legal-hold exceptions listed (or "None").
- [ ] Section 6.3 — Statutory-retention exceptions listed (or "None").
- [ ] Section 7.1 — `data.destroyed` events enumerated from the
      audit log (one row per artefact).
- [ ] Section 7.2 — `data.destruction_certificate_issued` event
      ready to emit (do not emit until §7.2 below).

### 7.2 Emit `data.destruction_certificate_issued`

After §7.1 is fully populated:

```python
emit(
    site_dir,
    event_type="data.destruction_certificate_issued",
    severity="notice",
    tenant_id="<tenant-id>",
    site_id="<site-id>",
    mission_id="<mission-id-or-aggregate>",
    domain="<domain-or-platform>",
    actor="compliance:<name>",
    details={
        "certificate_id": "DC-YYYY-MM-DD-<seq>",
        "recipient": "<recipient legal name>",
        "scope_summary": "<short summary: count of artefacts + date range + categories>",
        "audit_event_count": <int>,  # count of data.destroyed events covered
        "issued_at_utc": "<ISO 8601>",
        "operator_signature_name": "<name>",
        "witness_signature_name": "<name>",
        "recipient_acknowledgement_received": <bool>,
    },
)
```

The certificate's §7.2 row is then back-filled with this event's
timestamp. The certificate is now valid.

### 7.3 Counter-signature

Recipient counter-signature (certificate §5.3) is optional but
recommended per DPA §9. If pursued, send the certificate to the
recipient's contractually-designated contact and back-fill §5.3
upon return.

---

## 8. Deliver certificate

Deliver the signed certificate to the customer's contractually-designated
contact identified in DPA §8 (incident-response notification contact)
or the equivalent.

### 8.1 Operator copy

Retain a copy in
`compliance/agreements/destruction_certificates/issued/<certificate_id>.md`
(`<TODO: create the directory on first issuance>`).

### 8.2 Retention

The certificate file follows the **7-year** incident-record retention
class as a paired artefact (per `compliance/audit_log_retention.md`),
OR longer if any retention exception in §6.3 of the certificate
applies (e.g., the BCSI-paired destruction certificate retains for
≥3 years per CIP-011-3 R2 floor; cumulative tail for any
data-class-specific clock).

The `data.destruction_certificate_issued` audit event is retained
**for the life of the platform** per the regulator-audit-trail floor
(see `compliance/audit_log_retention.md` "Audit-log retention class").

### 8.3 Voiding

See certificate §8.3 (Voiding a certificate) for the procedure if a
certificate must be voided post-issuance.

---

## 9. Audit-trail review

At the next quarterly compliance review (cadence per
`compliance/frameworks/iso_27001_control_map.md` §A.18.2.3), sample
**10%** of destruction certificates issued in the preceding quarter
and verify, for each sampled certificate:

1. The `data.destruction_certificate_issued` audit event exists in
   the source audit log.
2. The `audit_event_count` in §7.2 matches the actual count of
   `data.destroyed` events for the (tenant_id, date range) scope.
3. The Annex A manifest reconciles to the `data.destroyed` event
   list (count + tenant/site/mission triples).
4. The witness signature is independent of the operator's signature
   (different names in §5.1 vs §5.2).
5. Section 6.3 retention-exception list is internally consistent
   with the `compliance/audit_log_retention.md` schedule.

Findings from the review are logged to a quarterly
compliance-review record (`<TODO: define location>`) and any
discrepancy that meets the certificate-void threshold (§8.3) is
processed per that procedure.

---

## Document control

### Version

- **Current version**: v1.0
- **Last reviewed**: 2026-05-22
- **Next scheduled review**: 2027-05-22 (annual minimum); earlier if
  any regulatory change to the trigger-row clocks in §1 (e.g., a
  CCPA / GDPR / CIP-011-3 amendment) or any change to the NIST
  800-88 / IEEE 2883 / ISO 27040 standards cited.

### Change log

| Version | Date | Author | Summary |
|---|---|---|---|
| v1.0 | 2026-05-22 | `compliance` agent | Initial authored procedure. Closes ISO/IEC 27001:2022 A.8.10 from **Partial** to **Implemented (basic)** alongside the destruction-certificate template. Nine-step procedure mirroring the IR runbook structure; per-jurisdiction trigger table with verified citations (CCPA § 1798.105 + § 1798.130, GDPR Article 17 + Article 12(3), CIP-011-3 R2); NIST SP 800-88 Rev 1 Section 2 + Appendix A method categories; two new audit-log event types (`data.destroyed`, `data.destruction_certificate_issued`) registered in `tnv/audit_log.py::KNOWN_EVENT_TYPES`. |

### Approval log

| Role | Name | Date | Signature |
|---|---|---|---|
| Platform owner | `<TODO: assign>` | | |
| Compliance lead | `<TODO: assign>` | | |
| Operator IT lead | `<TODO: assign>` | | |

---

## Cross-references

- `compliance/agreements/destruction_certificate_template.md` — the
  fill-in artefact this procedure produces.
- `compliance/audit_log_retention.md` — retention schedule the
  procedure's audit events flow into; the two new event types
  (`data.destroyed`, `data.destruction_certificate_issued`) are
  documented there.
- `compliance/agreements/data_processing_addendum_template.md` §9 —
  the contractual termination clause that triggers issuance.
- `compliance/frameworks/iso_27001_control_map.md` §2.4 A.8.10 — the
  ISO/IEC 27001:2022 control this procedure helps close.
- `compliance/runbooks/incident_response.md` §D.1 (regulator records
  request — destruction certificates included in regulator response
  bundle) and §D.3 (litigation hold suspends destruction).
- `compliance/runbooks/business_continuity_plan.md` — companion
  recovery procedure (opposite-direction lifecycle from this runbook).
- `compliance/jurisdictions/us_state_breach_notification_matrix.md` —
  per-state clocks when destruction is a breach-incident mitigation.
- `tnv/audit_log.py` — append-only structured audit logger;
  `KNOWN_EVENT_TYPES` registers the two new event types.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
  eleventh follow-up — parent audit document recording this
  deliverable.
