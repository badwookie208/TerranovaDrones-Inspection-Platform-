# Data Processing Addendum (DPA) — Template (Skeleton)

Audit date: 2026-05-22
Owner: `compliance` agent
Status: **TEMPLATE / SKELETON ONLY**. This is a structural outline pointing
at the platform's data-classification taxonomies. It is NOT binding legal
language and MUST be replaced by counsel-drafted text before execution
with any tenant.

---

## 0. Parties

- **Controller / Data Provider**: TODO (Tenant — utility / operator /
  farmer).
- **Processor / Service Provider**: TerranovaDrones, Inc. (the
  "Platform").
- **Subprocessors**: TODO (list of cloud / hosting / sub-vendors).

## 1. Definitions

- "Platform Data" — all data produced by, or routed through, the
  Platform on behalf of the Tenant.
- "Tenant Confidential Data" — Platform Data classified
  `client-confidential` or higher under the Platform's classification
  taxonomy (see §3).
- "BES Cyber System Information (BCSI)" — as defined in NERC CIP-011-3,
  applied to any substation imagery whose classification field equals
  `"BCSI"`.
- "Critical Energy/Electric Infrastructure Information (CEII)" — as
  defined in 18 CFR § 388.113, applied to any imagery whose
  classification field equals `"CEII"`.
- "Farmer Confidential Data" — agriculture-domain Platform Data whose
  classification field equals `"farmer_confidential"`.
- Other capitalised terms have the meanings given in the master
  agreement.

## 2. Scope

This DPA applies to all Platform Data processed under the master
agreement, regardless of domain (solar / substation / oil & gas /
agriculture).

## 3. Data classification taxonomy

The Platform classifies all data into one of the following categories.
Tenant's classification submitted at mission time controls; in absence
of an explicit classification the Platform applies the safest default
(set out per domain below).

### 3.1 Cross-domain platform-wide classes

- `public`
- `internal`
- `client-confidential`
- `BCSI` (substation domain only — see §3.2)

### 3.2 Substation (NERC CIP) — domain-specific

Per `thermography/extract/substation/contract.py`, every substation
extraction carries `nerc_cip_classification` in:

- `"BCSI"` — BES Cyber System Information (CIP-011-3). Strongest
  controls.
- `"CEII"` — Critical Energy / Electric Infrastructure Information
  (18 CFR § 388.113).
- `"public"` — Tenant has affirmatively certified the imagery is
  publishable.
- `"unknown"` — Tenant has not classified. Default; raises the
  `nerc_cip_unclassified` quality flag; downstream publication is
  blocked.

### 3.3 Agriculture (farmer data) — domain-specific

Per `thermography/extract/agriculture/contract.py`, every agriculture
extraction carries `data_classification` in:

- `"farmer_confidential"` — default; per-farm yield/vigor maps;
  strongest controls; never aggregated across tenants.
- `"aggregated_anonymized"` — farm identifiers stripped, area
  aggregated.
- `"public"` — Tenant has affirmatively certified the imagery is
  publishable (e.g. research-plot consent on file).

### 3.4 Solar (PV asset) — domain-specific

No platform-side regulatory classification. All solar PV data defaults
to `client-confidential`. Tenant may upgrade to `public` for individual
deliverables.

### 3.5 Methane (oil & gas) — domain-specific

No platform-side regulatory classification (PHMSA / EPA OOOOb workflows
treat reporting as the Tenant's act, not the Platform's). All methane
data defaults to `client-confidential`. The Platform does NOT
auto-submit to EPA or PHMSA under any circumstance — Tenant is the
notifier (40 CFR 60.5371b third-party notifier role requires EPA
certification of the Tenant separately).

## 4. Processing instructions

- The Platform processes Tenant Confidential Data only as necessary to
  perform the Services under the master agreement.
- The Platform does NOT aggregate data across tenants without explicit
  written instruction.
- The Platform does NOT train production models on Tenant Confidential
  Data without explicit written authorisation (per-data-source license
  documentation is a hard rule for the platform's cv-ml agent).

## 5. Security measures

- **Encryption at rest** for all `client-confidential` / `BCSI` /
  `CEII` / `farmer_confidential` data.
- **Encryption in transit** (TLS 1.3 minimum) for all data movement.
- **Access controls**: documented in the Platform's access-control
  policy at `compliance/frameworks/access_control_policy.md` (v1.0,
  2026-05-22). The policy enumerates a 6-role taxonomy (Operator,
  Reviewer, Operator IT lead, Sales engineering, Tenant, Vendor
  sub-processor — §2); the identity sources backing each role
  (Windows account primary, operator IdP optional, vendor API keys
  for cfg-flag-gated sub-services, per-tenant DPA contract-level —
  §3); the data-layer + content-classification authorisation gates
  (tenant isolation as the primary control with 24 pytest cases;
  NERC CIP classification gate; publishability gate; masking policy;
  review-state gate — §4); and the provisioning / quarterly review
  / revocation lifecycle (§5). Access to BCSI is restricted to
  personnel authorised under the Tenant's CIP-004-7 authorisation
  process where applicable. **The Tenant has NO direct platform
  identity**; Tenant access to delivered artifacts is mediated via
  the operator-chosen delivery channel (email, SFTP, customer
  portal) per this DPA. The Platform does not have its own MFA,
  SSO, or internal IAM; the operator's underlying Windows account /
  IdP IS the Platform's authentication boundary (see policy §3.5
  honest scope statement).
- **Audit log**: every access to BCSI / CEII / `farmer_confidential`
  data is logged. Retention per §7.
- **Data residency**: TODO per tenant — some utility tenants require
  US-only S3 buckets and no foreign-national access. Specify in the
  Tenant Annex.

**Per-tenant fill-in for §5 (access-control posture)**:

- Tenant's specific authorised-recipient list for delivered
  artifacts (per the access-control policy's per-tenant
  authorisation model, §3.4): ___________________________________
- Tenant requires Platform to support role-separation language
  beyond the policy's default 6-role taxonomy:
  [ ] No (default) — Platform's documented separation is procedural
    per access-control policy §6; the same Windows account is used
    for Operator + Reviewer + (in single-person teams) Operator IT
    lead.
  [ ] Yes — Tenant requires technological role separation. Escalate
    to per-tenant counsel; the Platform's posture per access-control
    policy §7.1 is that technological role separation is
    "Advanced" and **not** in scope today.
- For substation tenants: tenant's CIP-004-7 authorised-personnel
  list reference (per `compliance/agreements/<tenant>.yaml` and
  per-site `clearances/<site>.yaml`): _____________________________

**Per-tenant fill-in for §5 (independent-security-review attestations)**:

The Platform's external-security-review posture is documented at
`compliance/frameworks/independent_security_review_roadmap.md`
(v1.0, 2026-05-22). The roadmap enumerates six review dimensions
(external pen test; third-party code review; architecture review;
SOC 2 Type II audit; ISO 27001 certification audit; OT-adjacent
pen test) and the platform's HONEST status as of 2026-05-22:
**0 / 6 dimensions completed**, **2 / 6 scoped** (SOC 2 Type II;
ISO 27001), **4 / 6 documented intent only**. The roadmap is the
platform's commitment, not an artefact list of past audits.

- Tenant requires Platform to maintain the following independent-
  security-review attestations on file (check all that apply; the
  Platform's HONEST status is "not yet conducted" for each unless
  otherwise noted):
  [ ] Annual external penetration test (NIST SP 800-115 / OWASP
    WSTG v4.2; CVSS v4 findings format)
  [ ] Annual third-party code review (OWASP Code Review Guide v2.0)
  [ ] Architecture review every 24 months (Microsoft STRIDE / NIST
    SP 800-154)
  [ ] SOC 2 Type II report
  [ ] ISO 27001:2022 certificate from an accredited certification
    body
  [ ] OT-adjacent pen test (NIST SP 800-82 Rev 3) — required for
    tenants with ICS-adjacent operational environments
- For each box checked: Tenant acknowledges the Platform's current
  posture is **"documented intent" per roadmap §7.1** and selects
  one of:
  [ ] Accept "documented intent" as the current baseline; first
    engagement on Platform's target year (TBD).
  [ ] Tenant underwrites the cost of the first engagement (per-
    tenant DPA clause; tenant funds the pen test on the tenant's
    required cadence). Estimated USD 25,000-75,000 per pen-test
    engagement per roadmap §7.3 honest budget estimate.
  [ ] Escalate to per-tenant counsel for an alternative attestation
    mechanism (e.g., a customer-led pen test with the Platform owner
    counter-signing the rules of engagement).
- Tenant's contractually-designated contact to receive redacted
  pen-test executive summaries (per roadmap §5 step 6) when
  available: _____________________________

## 6. Subprocessors

- Listed in Annex A. Tenant has a contractual right of objection to
  new subprocessors per the master agreement's notice procedure.

### 6.1 State-law breach-notification framework reference

The Processor maintains a current state-by-state breach-notification
matrix at
`compliance/jurisdictions/us_state_breach_notification_matrix.md`.
This matrix is the **authoritative platform-side reference** for the
notification clocks, AG-notification rules, trigger thresholds, and
content requirements that apply when a data security incident touches
personal information of residents of a covered state. As of
2026-05-22 the matrix covers ten states matching the platform's
primary customer footprint (TX, CA, CO, NM, IA, IN, NY, IL, WA, FL).

For Tenants whose domicile or customer base extends outside those ten
states, the Processor will escalate to counsel before any notice is
sent. The breach-notification regime is the **floor**; this DPA may
layer additional contractual obligations (shorter clocks, broader
trigger definitions, mandatory tenant-side concurrent notice).

**Per-tenant fill-in**:

- Tenant's domicile state: ___________________________
- Applicable breach-notification statute: ___________________________
  (see `compliance/jurisdictions/us_state_breach_notification_matrix.md`)
- Tenant's customer / data-subject states (residency of individuals
  whose data the Tenant submits to the Platform): ___________________________
- Contract-additional obligations layered above the statutory floor
  (if any): ___________________________
- Trigger-surface audit reference: ___________________________
  (per-tenant audit completed against
  `compliance/audit/per_tenant_trigger_surface.md`; the audit's
  per-state trigger matrix and pseudonymisation safe-harbour verdict
  are the gating dependency for the domicile and data-subject-state
  rows above. The onboarding checklist at
  `compliance/audit/per_tenant_onboarding_checklist.md` must be
  ticked by sales engineering and — for FL or WA exposure — counter-
  signed by tenant counsel BEFORE first delivery.)

### 6.2 Privacy and PII protection framework reference

The Processor maintains a unified Privacy and PII Protection framework
at `compliance/frameworks/privacy_pii_protection.md` (v1.0, 2026-05-23).
The framework is the **authoritative platform-side reference** for the
9-class PII inventory (Section 2 — operator identity / operator
credential / EXIF camera metadata / GPS-geolocation / tenant identifier
/ farmer confidential / BCSI / CEII / audit-trail metadata), the
per-class lifecycle (Section 3 — collection / processing / retention /
deletion), the 4-jurisdiction privacy regime mapping (Section 4 — US
federal / US state / EU / UK with verified citations), the 7-row data
subject rights handling table (Section 5), and the privacy-by-design
anchor inventory (Section 6).

**Per-tenant fill-in for applicable privacy regime**:

- Applicable privacy regime (check all that apply):
  - [ ] **US federal** — CIPSEA + 7 U.S.C. § 2276 (farmer-confidential);
    NERC CIP-011-3 (BCSI); 18 CFR § 388.113 (CEII); EPA OOOOb at 40 CFR
    60.5420b; PHMSA 49 CFR 192.709; FAA 14 CFR Part 107. See
    `compliance/jurisdictions/us_federal.md`.
  - [ ] **US state** — Tenant or operator domiciled in TX / CA / CO /
    NM / IA / IN / NY / IL / WA / FL. See
    `compliance/jurisdictions/us_state_breach_notification_matrix.md`.
    Florida (FIPA geolocation trigger), Washington (broad PII +
    private right of action), and New York (post-2024 biometric /
    medical amendment) are explicit outliers per privacy framework §4.
  - [ ] **EU GDPR** — Tenant or data subject is EU-resident. Triggers
    fresh per-tenant DPA + counsel review + SCCs (Article 46) or
    EU-US DPF adequacy reliance (2023-07-10 EU Commission decision) +
    potential Article 35 DPIA. As of 2026-05-23 there is no live EU
    data flow on the Platform; this is a known forward-engagement
    posture per privacy framework §4.3.
  - [ ] **UK GDPR + DPA 2018** — Tenant or data subject is
    UK-resident. Triggers fresh per-tenant DPA + counsel review +
    UK IDTA or UK Extension to EU-US DPF (2023-10-12 UK adequacy
    decision). As of 2026-05-23 there is no live UK data flow on
    the Platform.
- Tenant's specific PII classes processed by the Platform
  (per privacy framework §2 master table; check all that apply):
  - [ ] Class 1 Operator identity
  - [ ] Class 2 Operator credential
  - [ ] Class 3 EXIF camera metadata (default ON via
    `tnv/ingest_scrub.py` 6-field deny-list)
  - [ ] Class 4 GPS / geolocation (mandatory per working agreement #3)
  - [ ] Class 5 Tenant identifier
  - [ ] Class 6 Farmer confidential (agriculture domain default)
  - [ ] Class 7 BCSI (substation domain — per-tenant BCSI handling
    agreement required)
  - [ ] Class 8 CEII (substation domain when classified by tenant)
  - [ ] Class 9 Audit-trail metadata
- Data subject rights handling channel (per privacy framework §5):
  - DSR-request contact at Tenant: ___________________________
  - DSR-request response window (default per regime — GDPR ≤1 month;
    CCPA 45 days extendable once by 45 days; UK DPA 2018 ≤1 month;
    contract-additional clock if any): ___________________________
  - Operator-side DSR-fulfilment owner (named individual or role):
    ___________________________
- DPO designation (where applicable per regime):
  - Operator IT team DPO contact: ___________________________
  - Tenant DPO contact (if Tenant has appointed): ___________________________
- Counsel-review sign-off for this tenant's first delivery:
  ___________________________ (date + counsel name)

### 6.3 Confidentiality obligations

Confidentiality obligations between the Processor and the Controller
(and, by extension, between the Processor and any sub-processor
covered by this DPA) are incorporated by reference per the
Processor's authored mutual NDA template at
`compliance/agreements/non_disclosure_agreement_template.md` (v1.0,
2026-05-23). The NDA template is the platform-side anchor for
ISO/IEC 27001:2022 A.6.6 (Confidentiality or non-disclosure
agreements) + ISO/IEC 27001:2013 A.13.2.4 — the **only Annex A
control that crossed themes** in the 2022 restructure per the
Processor's `compliance/frameworks/iso_27001_control_map.md` §2.3
cross-walk.

The NDA template documents fourteen sections including five
enumerated engagement forms (sub-processor onboarding, customer-
tenant trial, pen-test engagement, sales-engineering presentation,
advisory consultation), six obligations (use only for Permitted
Purpose; reasonable-care floor; need-to-know Representative access;
no reverse engineering + no training on Disclosing Party's models;
audit-trail where reasonably feasible; 72-hour unauthorised-
disclosure notification aligned with the strictest state-law floor
per `compliance/jurisdictions/us_state_breach_notification_matrix.md`),
four standard carve-outs (already publicly known / becomes publicly
known / already known to Receiving Party / independently developed),
a 3-year default term with 5-year confidentiality survival, and
**perpetual extended survival** for BCSI / CEII / farmer-confidential
materials regulated under NERC CIP-011-3, 18 CFR § 388.113, or
CIPSEA / 7 U.S.C. § 2276. Per-tenant NDA instances are filed by
reference to NDA reference ID `NDA-YYYY-MM-DD-<seq>`.

**Per-tenant fill-in for §6.3 (NDA references)**:

- Per-tenant NDA reference ID: `NDA-YYYY-MM-DD-<seq>` (filed at
  `compliance/agreements/ndas/<NDA-reference-ID>.md` — TODO:
  create the directory on first issuance per NDA template Section
  14 instruction).
- Counter-party Representatives initially designated by Tenant on
  the Tenant's need-to-know list (per NDA Section 14 metadata
  block "Counter-party Representatives — initial need-to-know
  list"): _____________________________
- Per-engagement amendments from the NDA standard form (e.g.,
  shorter notification clock under NDA Section 5 obligation 6;
  alternative governing law under NDA Section 11; additional
  carve-outs added under NDA Section 4): _____________________________
- Counsel review reference for per-engagement amendments:
  _____________________________

## 7. Retention

See `compliance/audit_log_retention.md` for the per-record-type
retention matrix. Highlights:

- Mission records (Part 107): **3 years minimum**.
- Substation BCSI / CEII detection records: **per Tenant's CIP-011 /
  CIP-008 retention schedule, 3 years minimum on Platform side**.
- EPA OOOOb methane detection records: **5 years minimum** per 40 CFR
  60.5420b operator recordkeeping (Platform retains supporting evidence
  ≥ operator's retention).
- Farmer confidential data: **per Tenant agreement, 12 months minimum
  operational, 7 years where federal crop-insurance / RMA workflows
  reference**.

## 8. Incident response

Per the Platform's incident-response runbook at
`compliance/runbooks/incident_response.md`. For NERC CIP-Applicable
incidents the Platform follows CIP-008-6 reporting cadence; for
personal-data breach the applicable state-law breach-notification
timing controls as verified in
`compliance/jurisdictions/us_state_breach_notification_matrix.md`
(authoritative for the 10 in-scope states: TX, CA, CO, NM, IA, IN,
NY, IL, WA, FL — last verified 2026-05-22).

The Platform's standard incident-response posture is documented at:

- Severity classification: incident_response.md §2 (P1 / P2 / P3).
- Per-incident playbooks: incident_response.md §3 (5 flight-ops +
  4 detection-output + 6 data-security + 3 regulatory-inquiry + 5
  software/system).
- Notification chain & timing: incident_response.md §4.
- State-law clocks (per affected individual's residency): the
  breach-notification matrix above.

**Per-tenant fill-in**:

- Tenant's preferred incident-notification contact: ___________________
- Tenant's incident-notification escalation chain (if different from
  the Platform default in incident_response.md §4): ____________________
- Any contract-additional notification clocks shorter than the
  state-law floor: _____________________________

## 9. Termination — data return / destruction

Within 30 days of termination, the Platform returns or destroys all
Tenant Confidential Data and provides a Destruction Certificate.

The Destruction Certificate is issued from the template at
`compliance/agreements/destruction_certificate_template.md` (v1.0,
2026-05-22) and produced via the operator-side procedure at
`compliance/runbooks/operator_scheduled_deletion_procedure.md` (v1.0,
2026-05-22). The template covers: certificate header (issuer,
recipient, DPA reference); scope of destruction (data categories,
tenant/mission/site/date range, file count, total bytes); destruction
methods per medium (NIST SP 800-88 Rev 1 Section 2 — Clear / Purge /
Destroy — with per-media-type guidance from Appendix A Tables A-5
Magnetic, A-7 Optical, A-8 Flash); standards & frameworks
(NIST SP 800-88 Rev 1, ISO/IEC 27040:2024, IEEE 2883-2022, plus
per-jurisdiction destruction clocks for GDPR Article 17, CCPA
§ 1798.105, CIPSEA / 7 U.S.C. § 2276, NERC CIP-011-3 R2, and the
state breach-notification matrix); independent witness signature;
retention exceptions (audit log preserved beyond destruction; legal
hold; statutory retention); audit-log corroboration (certificate is
INVALID until corresponding `data.destroyed` events are present in
the source audit log).

BCSI destruction follows NERC CIP-011-3 Requirement R2 ("BES Cyber
Asset Reuse and Disposal") documented procedures. The certificate's
Section 6.3 lists any active CIP-011-3 R2 evidence retention
exception applicable to the destruction scope.

Two audit-log event types record the destruction lifecycle:
`data.destroyed` (per-artefact, retention ≥3 years per CIP-011-3 R2
floor) and `data.destruction_certificate_issued` (per-certificate,
retention life-of-platform per regulator-audit-trail floor). The
platform's role is **recording**; the operator's role is **executing**
the sanitization on the underlying media. The platform does not
auto-delete and does not auto-issue the certificate.

**Per-tenant fill-in for §9**:

- Tenant's contractually-designated contact to receive the
  Destruction Certificate (defaults to the §8 incident-notification
  contact if blank): _____________________________
- Whether the Tenant requires Recipient counter-signature on the
  certificate (template §5.3): [ ] Yes [ ] No (default)
- Any statutory-retention exceptions the Tenant requires the operator
  to honour beyond the platform's default retention matrix (e.g.,
  a longer NASS-related clock for agricultural data): _____________________________

## 10. Cloud sub-services

Authorised cloud sub-services list maintained per
`compliance/frameworks/supplier_relationships.md` §5 supplier
register; sub-processor list delivered to tenant per §6 of that
framework (template at `compliance/agreements/sub_processor_list_template.md`).

The Platform's baseline posture is **single-laptop, no cloud surface**.
Any use of a cloud sub-service organisation by the Platform on behalf
of the Tenant is governed by the Platform's
`compliance/frameworks/cloud_service_governance.md` framework
(v1.0, 2026-05-22) and requires a counter-signed per-tenant opt-in
form from
`compliance/agreements/cloud_service_opt_in_template.md`. The two
cloud sub-services currently supported via opt-in are:

- **Weights & Biases Inc.** (ML experiment tracking) — opt-in cfg
  flag `use_wandb` (substation / solar / methane training scripts)
  OR `wandb_project` (agriculture training scripts).
- **Databricks Managed MLflow** OR **self-hosted MLflow** (ML
  lifecycle / model registry) — opt-in cfg flag `use_mlflow`
  (substation / solar / methane) OR `mlflow_uri` (agriculture).

Without an active per-tenant opt-in form on file and a corresponding
cfg flag set to true, no platform code path transmits Tenant data to
any cloud sub-service.

Enablement and disablement of any cloud sub-service emits the audit-
log events `cloud_service.enabled` and `cloud_service.disabled`
(registered in `tnv/audit_log.py::KNOWN_EVENT_TYPES`), retained for
the life of the platform per regulator-audit-trail floor. The two
events together bound the window during which data flowed to the
vendor.

**Per-tenant fill-in for §10**:

- Tenant authorises Platform to use the following cloud sub-services:
  _______________________________________________
- Cited per-tenant opt-in form references:
  _______________________________________________
  (e.g., `OPT-IN-2026-08-01-001` for the W&B enablement and
  `OPT-IN-2026-08-01-002` for the MLflow enablement)
- Vendor data-residency region required by Tenant:
  _______________________________________________
- Tenant requires that Platform refuse any cloud sub-service that
  does not hold the following attestations (check all that apply):
  [ ] SOC 2 Type II
  [ ] ISO/IEC 27001 (2013 or 2022)
  [ ] FedRAMP Moderate
  [ ] FedRAMP High
  [ ] HIPAA
  [ ] PCI-DSS
  [ ] Other: _______________________________________________
- Whether Tenant requires its prior written consent before Platform
  adds a NEW cloud sub-service (beyond the two listed above):
  [ ] Yes — Tenant prior written consent required.
  [ ] No — Platform may add new sub-services subject to the
    framework's Section 5 risk assessment + a fresh opt-in form,
    notifying Tenant ≥30 days before enablement (default).

## 11. DLP and egress channels

The Platform's authored Data Leakage Prevention (DLP) framework at
`compliance/frameworks/data_leakage_prevention.md` (v1.0, 2026-05-23)
governs the operator-side egress of any prepared deliverable to the
Tenant. The framework enumerates **eight egress channels** (email /
SFTP / customer portal / cloud-storage shared link / physical media /
cloud sub-service uploads / API or webhook / regulator submission
portal — Section 2) and a **per-classification × channel matrix**
(Section 3) marking each (sensitivity class, channel) cell as
Permitted / Restricted / Prohibited. For BCSI / CEII deliverables,
email / cloud-storage shared link / cloud sub-service channels are
**Prohibited** per NERC CIP-011-3 R1 (BCSI) and 18 CFR § 388.113
(CEII). For Farmer-confidential deliverables, cloud sub-service
egress is **Prohibited** per the CIPSEA / 7 U.S.C. § 2276 mirror.
For each delivery, the operator runs the framework's **eight-item
pre-flight egress checklist** (Section 4) and — only when all eight
items are confirmed — executes the egress, then emits a
`deliverable.egressed` audit event (the 19th event in
`tnv/audit_log.py::KNOWN_EVENT_TYPES`, added 2026-05-23) capturing
the channel, sensitivity class, recipient, masking policy summary,
and pre-flight-checklist-completed boolean.

The Platform's role in DLP is **preparing the deliverable**
(publishability gate + NERC CIP gate + masking module + audit log).
The Operator's role is **executing the egress** through the operator
IT team's chosen channel-level controls (M365 / Workspace DLP for
email; SFTP server audit; customer portal credentials; cloud-vendor
link policy; physical-media chain-of-custody per
`compliance/agreements/destruction_certificate_template.md`; API
egress with TLS + signed payloads). The Platform DOES NOT operate
any operator-side egress tooling.

**Per-tenant fill-in for §11**:

- Tenant authorises Platform to deliver prepared artefacts via the
  following egress channels (check all that apply; the DLP
  framework's Section 3 matrix gates which classes are permitted
  per channel):
  - [ ] **Email** (M365 / Google Workspace) — only for `public` and
    encrypted-email-`farmer_confidential` deliveries; never BCSI /
    CEII.
  - [ ] **SFTP / SCP** — endpoint host: ___________; authorised key
    fingerprint(s): ___________; per-tenant rotation cadence:
    ___________.
  - [ ] **Customer portal** (Tenant's own portal) — portal URL:
    ___________; account naming: ___________; TLS-verification
    cadence: ___________.
  - [ ] **Cloud storage shared link** (OneDrive / SharePoint /
    Google Drive / Dropbox / Box) — vendor: ___________; default
    link expiry: ___________ days (≤7 for Farmer-confidential; ≤24
    hours for higher); recipient allow-list policy: ___________;
    download-tracking: [ ] On (default for Farmer-confidential and
    above).
  - [ ] **Physical media** (USB / DVD / removable hard drive) —
    courier identity: ___________; chain-of-custody form reference:
    ___________; passphrase escrow location (per access-control
    policy §3.6 secrets-manager-of-record): ___________; post-
    delivery sanitisation procedure: per
    `compliance/agreements/destruction_certificate_template.md`.
  - [ ] **Cloud sub-service** (W&B / Databricks Managed MLflow /
    self-hosted MLflow) — see DPA §10 (Cloud sub-services) which
    governs cloud sub-service enablement; channel 6 of the DLP
    framework's Section 2 is the per-deliverable egress reference;
    **PROHIBITED for BCSI / CEII / Farmer-confidential** per DLP
    framework Section 3.
  - [ ] **API / webhook** — endpoint URL: ___________; signing key
    fingerprint: ___________; TLS minimum version: ___________
    (≥1.2; 1.3 preferred); per-recipient API key location (per
    access-control policy §3.6): ___________.
  - [ ] **Regulator submission portal** — regulator: ___________;
    portal: ___________ (EPA SEP / PHMSA OPID portal / FERC eFiling
    / FAA / state utility commission); authorised-submitter
    identity: ___________.

- Tenant's per-sensitivity-class default channel preference (the
  channel the operator selects by default for each class unless the
  Tenant directs otherwise per delivery; DLP framework Section 2.1
  first-pass guidance):
  - `public` default channel: ___________
  - `farmer_confidential` default channel: ___________
  - `BCSI` default channel: ___________
  - `CEII` default channel: ___________
  - `pseudonymised` default channel: ___________

- Tenant's authorised-recipient list (the per-tenant list against
  which the operator verifies the recipient in DLP framework
  Section 4 checklist item 8; cross-references access-control
  policy §2 Tenant row; for substation tenants, also cross-
  references `clearances/<site>.yaml` CIP-004-7 authorised-personnel
  list): ___________________________

- Tenant's access to the `deliverable.egressed` audit-log events
  (whether the Tenant requires a periodic export of the
  `deliverable.egressed` events covering deliveries to the Tenant;
  retention class life-of-platform):
  - [ ] No — Tenant relies on operator-side audit log as system of
    record (default).
  - [ ] Quarterly export of `deliverable.egressed` events scoped to
    Tenant's `tenant_id` provided as a per-quarter regulatory-
    inquiry-defensible export.
  - [ ] Annual export — same scope, annual cadence.
  - [ ] Per-incident export — Tenant requests on demand following
    any IR runbook §C.1 / §C.2 / §C.3 / §C.4 / §C.5 / §C.6 incident
    touching Tenant data.

- Tenant requires Platform to refuse delivery via channels NOT
  listed in the boxes checked above (i.e., the channels checked
  above are exhaustive; any other channel requires a fresh §11
  amendment): [ ] Yes (default) [ ] No (Tenant accepts operator's
  channel selection per the DLP framework Section 3 matrix without
  re-confirming per delivery).

- Tenant requires Platform to attach the Platform's documented DLP
  egress-channel framework
  (`compliance/frameworks/data_leakage_prevention.md`) as a per-
  delivery deliverable attachment: [ ] Yes [ ] No (default — the
  framework is referenced by URL / file path in the deliverable
  cover sheet).

## 11.5 Intellectual property rights (added 2026-05-23)

Each party retains its own intellectual property:

- **Platform owner** retains all rights to the platform's first-
  party source code (`tnv/` / `ml/` / `thermography/` / `frontend/`
  / `geo/` / `compliance/`), model architectures, model checkpoint
  files, audit-log schema, and documentation. License terms for
  each are catalogued in
  `compliance/frameworks/intellectual_property.md` (v1.0, 2026-
  05-23) Section 2 (Classes 1, 4, 8, 9) + Section 3 (per-package
  license inventory).
- **Tenant** retains all rights to raw imagery, site configuration
  (`site.toml`), and all derived analysis artefacts referencing
  Tenant identifiers. Tenant grants Platform only the limited
  license needed to process the data per this DPA's scope
  (Section 2 + Section 4). Catalogued as IP framework Class 6
  (customer-supplied imagery + metadata) + Class 7 (derived
  deliverables).
- **Vendor sub-processors** (per Section 6 + Section 10) carry
  their own vendor IP terms; the operator-side opt-in flow per
  `compliance/frameworks/cloud_service_governance.md` §2.3
  (added 2026-05-23) documents the vendor terms reviewed at
  enablement.

**Cross-license flags applicable to Tenant**:

- The platform consumes one LGPL-3.0+ Python dep
  (`simplekml==1.3.6`); per IP framework §5.2, the LGPL imposes
  redistribution-only obligations. Tenant should be aware that
  any future Tenant request for a "redistributable platform
  build" (e.g., source-code drop, on-premise installation
  package) triggers either a simplekml replacement OR LGPL
  obligation fulfilment. For Tenant's normal consumption of
  delivered artefacts (XLSX / KML / GeoJSON / HTML reports),
  the LGPL has no operational implication.
- All other 21 pinned Python deps are permissive (BSD /
  MIT / Apache-2.0 / PSF / MIT-CMU) per the IP framework's §3
  inventory.

Per-Tenant counsel review required before any redistribution-
flavoured engagement (source-code drop, on-premise package,
white-label re-deployment).

---

## 12. Governing law / jurisdiction

TODO per Tenant.

---

### TODO list before execution

- Counsel-drafted binding language replacing every "TODO".
- Tenant-specific data-residency annex.
- Tenant-specific subprocessor list (Annex A).
- Reference to a counsel-approved Master Services Agreement.
- DO NOT execute this template as-is.
