# Privacy and PII Protection Framework — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-23 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 + §2.3 — Operator IT lead (operational) + Counsel (DPA / regulator inquiry); per-deployment instances at compliance/runbooks/itlead_succession.md + compliance/runbooks/counsel_succession.md>` |
| Compliance agent | `compliance` (Anthropic Claude Code agent persona) |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` Section 2.4 A.5.34 (Privacy and protection of PII — currently **Partial**; closed from **Partial** to **Implemented (basic)** by this framework); Section 1 A.18.1.4 (the 2013 predecessor — same closure trail); twenty-third follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. The twenty-second follow-up identified A.5.34 as the highest-leverage remaining compliance gap — anchored to scattered hard rules + classification defaults but lacking a unified privacy framework document. |
| Companion artefacts | `compliance/audit/per_tenant_trigger_surface.md` (the 41+ field catalogue across 5 surfaces; authoritative PII inventory at field-level resolution); `compliance/jurisdictions/us_state_breach_notification_matrix.md` (10-state verified matrix); `compliance/jurisdictions/us_federal.md` (federal landscape); `compliance/jurisdictions/us_state_examples.md` (state landscape); `compliance/audit_log_retention.md` (per-class retention floor); `compliance/agreements/data_processing_addendum_template.md` (per-tenant DPA); `compliance/agreements/destruction_certificate_template.md` (per-deletion certificate); `compliance/agreements/sub_processor_list_template.md` (per-tenant sub-processor disclosure); `compliance/frameworks/data_leakage_prevention.md` §3 (per-classification × channel matrix); `compliance/frameworks/supplier_relationships.md` (vendor categories carrying tenant data); `compliance/runbooks/incident_response.md` §C.1-C.5 (data security incidents); `compliance/runbooks/operator_scheduled_deletion_procedure.md` (operator-side deletion runbook); `tnv/masking.py` (masking module — coordinate rounding / pseudonymisation / redaction at 4+ levels); `tnv/ingest_scrub.py` (EXIF deny-list scrub); `tnv/audit_log.py` (21 audit-log event types); `ml/inference/agriculture/record.py` (`data_classification` enum); `ml/inference/substation/record.py` (`nerc_cip_classification` enum). |
| Review cadence | Annual minimum (Section 7); sooner on any of: a new PII class added beyond the 9 enumerated in Section 2; a new jurisdiction added beyond the 4 enumerated in Section 4; a new DSR type added beyond the 7 enumerated in Section 5; a regulator amendment to one of the cited statutes (FIPA / CIPSEA / CIP-011-3 / CEII / GDPR / UK GDPR); a per-tenant DPA amendment requiring new PII-class disclosures; a P1 or P2 data-security incident under IR runbook §C.1-§C.5. |
| Standards referenced | ISO/IEC 27001:2013 A.18.1.4 (Privacy and protection of personally identifiable information — preserved in the 2013 cross-walk); ISO/IEC 27001:2022 A.5.34 (Privacy and protection of PII — primary anchor); ISO/IEC 29100:2024 (Privacy framework — concept cross-reference); ISO/IEC 27701:2019 (PIMS extension — concept cross-reference; not implemented); NIST Privacy Framework v1.0 (cross-reference); CIPSEA / Pub. L. 115-435 (Confidential Information Protection and Statistical Efficiency Act of 2018); 7 U.S.C. § 2276 (USDA per-farm confidentiality); NERC Reliability Standard CIP-011-3 (BES Cyber System Information Protection); NERC Reliability Standard CIP-008-6 (Incident Reporting); 18 CFR § 388.113 (Critical Energy / Electric Infrastructure Information); 40 CFR 60.5420b (EPA OOOOb operator recordkeeping — retention floor); 49 CFR 192.709 (PHMSA leak survey recordkeeping); Fla. Stat. § 501.171(1)(g) (FIPA geolocation trigger, as amended by Ch. 2023-201); RCW § 19.255.005 / .010 / .040 (Washington broad PII + private right of action); N.Y. Gen. Bus. Law § 899-aa (post-2024 biometric / health amendment); Cal. Civ. Code § 1798.82 / § 1798.105 / § 1798.110 / § 1798.130 (California breach + access + deletion); Tex. Bus. & Com. Code § 521.053 (Texas breach); 815 ILCS 530/10 + 740 ILCS 14 (Illinois breach + BIPA); Regulation (EU) 2016/679 Articles 4 / 5 / 6 / 13 / 14 / 15 / 16 / 17 / 18 / 20 / 21 / 22 / 25 / 32 / 33 / 35 (GDPR); UK Data Protection Act 2018 + UK GDPR; FAA 14 CFR Part 107 (Remote Pilot Certificate as identifier); cross-reference to ISO/IEC 27001:2022 A.5.12 (Classification of information), A.5.13 (Labelling of information), A.5.14 (Information transfer), A.5.31 (Legal / statutory / regulatory / contractual requirements), A.5.33 (Protection of records), A.8.10 (Information deletion), A.8.11 (Data masking), A.8.12 (Data leakage prevention). |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before relying on this framework in a customer-facing
attestation. GDPR / UK-GDPR / CCPA / CPRA applicability for a specific
tenant is an operator-IT-team-plus-counsel determination; the
framework documents the platform's processor-side controls and DSR
tooling but does not opine on a tenant's controller-side obligations.**

This document is the platform's framework for the **identification,
classification, protection, and accounting of all PII and PII-adjacent
sensitivity classes** that flow through the platform's runtime. It is
the contract-level anchor a tenant auditor will reach for when a CAIQ
DSP-01 / DSP-02 / DSP-09 / DSP-11 question, a SIG Lite Section D
(Data Privacy & Protection) question, a customer-RFP privacy section,
or a regulator-style ISO 27001 A.5.34 evidence request names "PII
handling", "privacy controls", "data subject rights", or "data
classification" by file type.

**Honest opening — the platform's PII surface is narrower than typical
SaaS.**

- The **platform has no end-user accounts** — no consumer login surface,
  no customer-facing identity portal, no per-tenant self-service
  account creation. The only identity material the platform consumes
  directly is the operator's resolved Windows username via
  `$env:USERNAME`.
- The **platform has no customer-facing API** — no public-network
  application service, no webhook, no SMTP client, no S3 uploader.
  Deliverables travel via the operator's chosen channel per
  `compliance/frameworks/data_leakage_prevention.md` §2.
- The **PII enters via four paths only**:
  1. **Raw imagery EXIF** — camera-firmware-written `Author` /
     `Copyright` / `Artist` / `OwnerName` / `CameraOwnerName` /
     `BodySerialNumber` / `MakerNote` tags that the operator's
     camera embedded at capture time;
  2. **Per-tenant configuration** — `site.toml` fields the operator
     fills in (`[customer].name`, `[flight].pilot`,
     `[flight].pilot_credential`, `[site].name`, `[site].location`,
     `[methane|substation|agriculture|solar].tenant_id`);
  3. **Operator review-state metadata** — the reviewer name (typically
     resolved from `$env:USERNAME`) and review notes captured per
     detection in the sidecar JSON;
  4. **Farmer / utility identifiers in the per-tenant data context** —
     `data_classification = "farmer_confidential"` (CIPSEA-aligned),
     `nerc_cip_classification ∈ {"BCSI", "CEII"}` (NERC CIP-aligned),
     `[customer].name` flowing into deliverable headers.
- The **platform is a processor**, not a controller, in every
  jurisdiction. The operator is the controller in the platform's
  master agreement; for tenants who are themselves controllers
  (utilities, farmers, oil-and-gas operators), the platform is a
  **sub-processor** under the operator-tenant DPA flow-through.

The framework closes ISO/IEC 27001:2022 A.5.34 from **Partial** to
**Implemented (basic)**. The "basic" definition: documented PII
classification (Section 2) + lifecycle (Section 3) + per-jurisdiction
regime mapping (Section 4) + DSR-handling roles (Section 5) +
privacy-by-design anchors (Section 6) + honest scope statement
(Section 7) + audit-log integration via existing 21
`KNOWN_EVENT_TYPES` events. **Advanced** (not implemented) would mean
a dedicated DPO role (no platform-internal DPO; operator's
responsibility per DPA), an automated DSR-fulfillment portal
(the platform doesn't expose a customer-facing portal), a continuous
GDPR DPIA workflow integration with a TPRM-style assessment platform,
and an ISO/IEC 27701 PIMS certification. **None of those are on the
platform's roadmap**; see Section 7 for the honest scope statement.

---

## Section 1 — Purpose & scope

### 1.1 Purpose

This document defines PII protection as the platform's commitment to
**identify, classify, protect, and account for** all personal or
personally-identifiable information that flows through its runtime.
It does this at six levels:

- **PII class inventory** — nine documented PII / sensitivity classes
  spanning operator identity, operator credential, EXIF camera
  metadata, GPS / geolocation, tenant identifier, farmer confidential,
  BCSI, CEII, and audit-trail metadata (Section 2). Each class
  cross-references its authoritative per-class anchors.
- **PII lifecycle per class** — collection / processing / retention /
  deletion for each class, with representative sub-sections for the
  five highest-volume classes and table-driven cross-references for
  the remaining four (Section 3).
- **Per-jurisdiction privacy regime mapping** — four-jurisdiction
  table (US federal / US state / EU / UK) with the platform's
  controller-vs-processor stance per jurisdiction (Section 4).
- **Data subject rights handling** — seven-row table mapping each
  GDPR / CCPA / CPRA DSR type to the platform's role versus the
  operator's role (Section 5).
- **Privacy-by-design anchors** — cross-reference inventory of the
  platform's existing privacy-by-design controls (Section 6).
- **Honest scope statement** — what "basic" means, what is NOT closed
  by this framework, document control (Section 7).

The framework closes ISO/IEC 27001:2022 A.5.34 from **Partial** to
**Implemented (basic)** as the framework's primary anchor.

### 1.2 In scope

The framework is in scope for:

- **All nine PII / sensitivity classes documented in Section 2** —
  operator identity, operator credential, EXIF camera metadata,
  GPS / geolocation, tenant identifier, farmer confidential, BCSI,
  CEII, audit-trail metadata.
- **All four operational domains** — solar (PV thermal), methane
  (oil & gas), substation (NERC CIP), agriculture (CIPSEA-aligned) —
  per the working-agreement scope (tenant isolation + geolocation
  mandatory + model version + CRS + audit log).
- **All five PII-bearing surfaces** documented in
  `compliance/audit/per_tenant_trigger_surface.md` §2.1-§2.5
  (EXIF / site.toml / detection record / review sidecar / audit log)
  plus the §2.6 cloud sub-service exposure dimension.
- **The four jurisdictions documented in Section 4** — US federal /
  US state (10-state matrix verified 2026-05-22) / EU / UK.
- **DSR fulfilment tooling** — `tnv.audit_log.read_events()` query
  surface; per-site detection JSON; punchlist export formats
  (JSON / XLSX / KML / GeoJSON); `tnv/masking.py` masking pipeline;
  `compliance/runbooks/operator_scheduled_deletion_procedure.md` +
  destruction certificate.

### 1.3 Out of scope

The framework is out of scope for:

- **Operator's own employee HR data.** The operator IT team's
  employee directory, payroll, benefits, performance management,
  recruiting are out of scope. ISO/IEC 27001:2022 A.6 (People
  controls) covers HR-lifecycle separately; the platform inherits
  the operator's chosen HR practices per
  `compliance/frameworks/iso_27001_control_map.md` §2.2 (A.6 theme
  = 100% Operator-dependent).
- **Customer's downstream consumer PII.** When a tenant (e.g., a
  utility) holds its own customer / ratepayer / consumer data, that
  data is the **tenant's controller responsibility**. The platform
  is not in the data flow for consumer PII; the tenant's DPA with
  its own consumers governs.
- **Generic privacy-program organisational obligations** — privacy
  policy publication on a corporate website, employee privacy
  training, internal data-mapping exercises beyond the platform
  scope, customer-facing privacy notices. These are operator IT
  team / corporate / counsel scope.
- **Operator's choice of secrets manager / PAM tool / monitoring
  backend.** Per
  `compliance/frameworks/access_control_policy.md` §3.6 + §6.5 and
  `compliance/frameworks/monitoring_activities.md` §4, the operator
  IT team selects from documented acceptable inventories. The
  per-vendor PII handling posture is governed by that vendor's
  own attestations.
- **ISO/IEC 27701:2019 PIMS certification.** Not implemented; the
  platform has no PIMS-specific controls beyond what is documented
  in this framework + the existing A.5.34-companion controls
  (A.5.12 / A.5.13 / A.5.14 / A.5.33 / A.8.10 / A.8.11 / A.8.12).
- **The operator's own corporate privacy notices** (the operator's
  Privacy Policy on its corporate website, its CCPA "Do Not Sell"
  link if applicable, its EU representative under GDPR Art. 27).
  Operator IT team / corporate / counsel scope.

---

## Section 2 — PII class inventory

This is the master table and the navigation hub for downstream
framework lookups. The nine classes are derived from the
`compliance/audit/per_tenant_trigger_surface.md` field catalogue
(46 distinct fields across six surfaces) by grouping per regulatory
authority + platform-side handling.

| # | Class | Definition | Regulatory anchor | Platform-side control | Field-catalogue reference |
|---|---|---|---|---|---|
| 1 | **Operator identity** | Operator name resolved via `$env:USERNAME`; `actor` field in audit log following the `reviewer:<name>` / `operator:<name>` convention; reviewer name in review-state sidecar `states.<detection_id>.reviewer` field. | State breach matrix: operator name co-located with GPS triggers Florida § 501.171(1)(g) (FIPA geolocation = PII when paired with a name); also triggers all 10 state regimes in the "real" breach scenario (`compliance/jurisdictions/us_state_breach_notification_matrix.md` §6 verdict). Operator name is "name-like" per `compliance/audit/per_tenant_trigger_surface.md` §2.1 category definition. | `tnv/masking.py::pseudonymise_audit_actor` (audit-log actor field, added 2026-05-22 ninth follow-up) + `pseudonymise_reviewer` (sidecar reviewer field — `tnv/masking.py` `MaskingPolicy`); `redact_audit_notes` flag for `details.notes` free-text. Access-control policy §6 documents the 6-role taxonomy + identity sources. | `per_tenant_trigger_surface.md` §2.4 (review sidecar) + §2.5 (audit log). |
| 2 | **Operator credential** | Part 107 Remote Pilot Certificate number; ITC thermography certificate number; any credential identifier stored in `site.toml::[flight].pilot_credential` (today's examples store certificate **type only**, never the number — but the field is unbounded). | State breach matrix: pilot credential / certificate number is "identifier-like" under most state PII definitions (SSN / DL / passport / **credential**-class). Washington RCW § 19.255.010 explicitly covers credentials. Texas / California / New York all treat professional-license numbers as PII when paired with a name. | `tnv/ingest_scrub.py` strips EXIF deny-list before any platform processing (`MakerNote` deny-list specifically covers potential FLIR / DJI firmware-embedded credential numbers per the module docstring). `pilot_credential` field is flagged HIGH PRIORITY DENY-LIST per `compliance/audit/per_tenant_trigger_surface.md` §2.2 site.toml row. Onboarding checklist enforces "type-only, never the number" convention. | `per_tenant_trigger_surface.md` §2.2 (`[flight].pilot_credential` row). |
| 3 | **EXIF camera metadata** | Camera-firmware-written EXIF / IPTC / XMP fields that may carry operator-identifying or device-fingerprinting content: `Author`, `Copyright`, `Artist`, `OwnerName`, `CameraOwnerName`, `BodySerialNumber`, `MakerNote` (EXIF deny-list); `Byline` / `Credit` / `Contact` (IPTC); `dc:creator` / `dc:rights` (XMP). | State breach matrix: operator-identifying EXIF + GPS in the same JPEG byte stream = name + geolocation pair = Florida § 501.171(1)(g) trigger. Camera serial number is "identifier-like" (re-identifiable if breached separately). | `tnv/ingest_scrub.py` strips at ingest time **before any platform extractor sees the file**; 6-field EXIF deny-list (`Author`, `Copyright`, `Artist`, `OwnerName`, `CameraOwnerName`, `BodySerialNumber`, plus `MakerNote`); 3-field IPTC deny-list; 2-field XMP deny-list; preserves GPS + DateTimeOriginal + Make / Model (critical for extractors per working agreement #3); atomic write semantics; per-file `ingest.exif_scrubbed` audit event. | `per_tenant_trigger_surface.md` §2.1 (EXIF-side catalogue). |
| 4 | **GPS / geolocation** | WGS-84 latitude / longitude / altitude in `centroid_lat` / `centroid_lon` (every domain's `*Detection.to_dict()`); GeoJSON polygon / point geometry vertices; `extraction_provenance.raw_paths` segments that may embed operator-name path segments; `[site].location` text geocode. | **Florida Fla. Stat. § 501.171(1)(g)** (as amended by Ch. 2023-201, effective 2023-07-01): geolocation IS a triggering identifier when co-located with a real-name field. This is the **single most material divergence** in the state breach matrix — 9/10 states are NO trigger / **Florida is YES** for stripped-down `tenant_id + GPS + EXIF` exposure scope. Working agreement #3 makes geolocation mandatory; this is the platform's largest residual exposure vector. | `tnv/masking.py::mask_coordinates` (coordinate-precision reduction via constant-degrees-per-metre approximation; `coordinate_precision_m` policy field; default unrounded); `_mask_geojson_geometry` (deep-walk into GeoJSON `Polygon` / `Point` / `MultiPolygon` per `tnv/masking.py:309-372`); per-classification × channel egress matrix in `compliance/frameworks/data_leakage_prevention.md` §3 (BCSI / CEII rows prohibit cloud-storage shared links + cloud sub-service uploads — protecting GPS by channel restriction). | `per_tenant_trigger_surface.md` §2.1 (EXIF GPS), §2.3 (detection-record `centroid_lat`/`centroid_lon` + `geometry`), §2.5 (audit-log `details.deliverable_path` may carry GPS-derived path segments). |
| 5 | **Tenant identifier** | `tenant_id`, `site_id`, `mission_id` (operator-chosen slugs that MAY carry real company / customer names depending on operator naming convention — "acme-energy" is a brand; "smith-family-farms" is a real surname). | Per-tenant DPA flow-through (`compliance/agreements/data_processing_addendum_template.md` §0 + §1); working agreement #2 (tenant isolation is non-negotiable). Not PII per state breach definitions when slug is brand-like; IS PII (name-like) when slug embeds a real surname or sole-proprietor name. | Pseudonymisation via `tnv/masking.py::pseudonymise_tenant_id` (SHA-256 prefix-with-salt; salt rotated per delivery per cloud-service-governance §3.3 and DPA §10); tenant isolation enforced at dataclass `__post_init__` level across all four domains; **24 pytest invariants** in `tests/test_invariants.py` lock the tenant-identity rejection cases. | `per_tenant_trigger_surface.md` §2.2 (site.toml `[methane|substation|agriculture|solar].tenant_id` rows), §2.3 (detection-record `tenant_id` row), §2.4 (review sidecar `tenant_id` row), §2.5 (audit-log `tenant_id` row). |
| 6 | **Farmer confidential** | All `[agriculture]` domain records carrying `data_classification = "farmer_confidential"` (the default per `ml/inference/agriculture/record.py`); field names (`[agriculture].field_name`, often embeds farmer surname per operator convention); crop type; NDVI / NDRE / plant-count records pinned to a per-farm location. | **CIPSEA / Pub. L. 115-435** (Confidential Information Protection and Statistical Efficiency Act of 2018); **7 U.S.C. § 2276** (USDA per-farm confidentiality); per `compliance/jurisdictions/us_federal.md` §"USDA NASS / CIPSEA": per-farm data submitted to NASS is non-disclosable; willful disclosure carries criminal penalties up to $250,000 fine and 5 years' imprisonment per employee / agent. State breach matrix may also apply when name + identifier co-locate (CONDITIONAL — depends on operator naming convention per `compliance/audit/per_tenant_trigger_surface.md` §2.2 field_name row). | `data_classification` enum on `AgricultureDetection` (`farmer_confidential` / `aggregated_anonymized` / `public`; default `farmer_confidential`); `_VALID_DATA_CLASSIFICATIONS` frozenset locks the literal values; `__post_init__` raises on out-of-set values; `data_classification.default_applied` audit event fires when default applies. DLP framework §3 prohibits `farmer_confidential` egress via cloud sub-services (CIPSEA mirror cell). | `per_tenant_trigger_surface.md` §2.2 (`[agriculture].field_name` + `[agriculture].data_classification` rows), §2.3 (detection record data_classification). |
| 7 | **BCSI (BES Cyber System Information)** | Substation imagery whose `nerc_cip_classification = "BCSI"` per `ml/inference/substation/record.py`; substation imagery that reveals cyber-asset configuration, layout, or condition information typically meets the BCSI test per `compliance/jurisdictions/us_federal.md` §"NERC CIP". | **NERC Reliability Standard CIP-011-3 Requirement R1** (effective 2024-01-01) — Information Protection Program for BCSI; **CIP-011-3 Requirement R2** — BES Cyber Asset Reuse and Disposal (controls destruction); **CIP-004-7** — Personnel & Training covers access authorisation; **CIP-008-6** — Incident Reporting (1-hour Reportable Cyber Security Incident clock per IR runbook §C.1). | `nerc_cip_classification` enum on `SubstationDetection` (`BCSI` / `CEII` / `public` / `unknown`); `unknown` blocks publishability via `nerc_cip_unclassified` quality flag; DLP framework §3 prohibits BCSI egress via email (channel 1) / cloud-storage shared link (channel 4) / cloud sub-service (channel 6); only permitted via SFTP to CIP-004-7-authorised endpoint (channel 2) / utility's own portal (channel 3) / physical media with chain-of-custody (channel 5) / API with TLS 1.3 + signed payloads to CIP-004-7-authorised recipient (channel 7 Restricted). Per-tenant BCSI handling agreement on file (`compliance/agreements/<tenant>.yaml`) is the gating control for any substation engagement. | `per_tenant_trigger_surface.md` §2.2 (`[substation].nerc_cip_classification`), §2.3 (`SubstationDetection.nerc_cip_classification`). |
| 8 | **CEII (Critical Energy / Electric Infrastructure Information)** | Substation imagery whose `nerc_cip_classification = "CEII"`; certain wide-area utility / pipeline imagery whose disclosure could compromise critical-infrastructure security but does not meet the BCSI cyber-asset test. | **18 CFR § 388.113** (FERC's CEII designation rule — defines CEII, controls disclosure under the Freedom of Information Act, sets criteria for non-public treatment); cross-references the State breach matrix where CEII-marked records co-locate with PII. | Same `nerc_cip_classification` enum as BCSI; same DLP framework §3 prohibitions; CEII-marked submissions for FERC eFiling are channel 8 (Permitted) per DLP §3; otherwise treated identically to BCSI. IR runbook §C.2 (CEII inadvertent disclosure under 18 CFR § 388.113) covers the per-incident playbook. | `per_tenant_trigger_surface.md` §2.2 (`[substation].nerc_cip_classification`), §2.3 (same). |
| 9 | **Audit-trail metadata** | `tnv/audit_log.py` event `details.*` sub-fields that may carry PII-adjacent content: `details.reviewer` (name-like); `details.notes` (free-text, can carry anything); `details.deliverable_path` (path strings may embed operator-name path segments); `details.actor_principal` (name-like when convention is `reviewer:<name>` / `operator:<name>`). | Per ISO/IEC 27001:2022 A.5.33 (Protection of records) — the audit log is the regulator-audit-trail evidence floor + the safe-harbour evidence for breach-notification analysis. Per `compliance/audit_log_retention.md`: 10-year retention floor for audit log; ≥3 years for `data.destroyed` (CIP-011-3 R2); life-of-platform for the seven lifecycle-bound events. | `tnv/masking.py::mask_audit_log_event` + `mask_audit_log_file` (audit-log export masker, added 2026-05-22 ninth follow-up — `audit_log.exported_masked` event); `pseudonymise_audit_actor` + `pseudonymise_reviewer` + `redact_audit_notes` `MaskingPolicy` flags; source `audit_log.jsonl` is **never modified** (append-only contract; masking applies only to the exported copy). | `per_tenant_trigger_surface.md` §2.5 (audit-log row catalogue). |

### 2.1 PII class to surface mapping

The PII classes above span the six PII-bearing surfaces documented
in `compliance/audit/per_tenant_trigger_surface.md` §2:

| Surface | Classes carried |
|---|---|
| EXIF-side (raw uploaded JPEG byte stream) | 1 (operator identity via Author / Artist / OwnerName), 2 (operator credential via MakerNote), 3 (EXIF camera metadata — primary surface), 4 (GPS / geolocation) |
| Site.toml-side (per-tenant configuration) | 1 (operator identity via `[flight].pilot`), 2 (operator credential via `[flight].pilot_credential`), 4 (GPS / geolocation via `[site].location`), 5 (tenant identifier — primary surface), 6 (farmer confidential via `[agriculture].field_name` + `[agriculture].data_classification`), 7 (BCSI via `[substation].nerc_cip_classification`), 8 (CEII via same) |
| Detection-record side (analysis JSON / deliverables) | 4 (GPS / geolocation — primary surface), 5 (tenant identifier), 6 (farmer confidential — primary classification field), 7 (BCSI — primary classification field), 8 (CEII — same) |
| Review sidecar (`<domain>_review.json`) | 1 (operator identity — primary surface via `states.<detection_id>.reviewer`), 5 (tenant identifier), 9 (audit-trail metadata via `notes` + `history`) |
| Audit log (`audit_log.jsonl`) | 1 (operator identity via `actor`), 5 (tenant identifier — top-level), 9 (audit-trail metadata — primary surface) |
| Cloud sub-service exposure (opt-in only; default off) | 5 (tenant identifier via training config paths if not scrubbed), 6 (farmer confidential — explicitly prohibited per opt-in form Section 4 data-scope checklist), 7+8 (BCSI / CEII — explicitly prohibited) |

The matrix above is the **navigation key** for any downstream
framework asking "which PII class flows through which surface?"
A tenant auditor asking "what PII does the platform handle on the
audit-log surface?" gets pointed to classes 1 / 5 / 9 with the
specific field-level catalogue in `per_tenant_trigger_surface.md` §2.5.

---

## Section 3 — PII lifecycle per class

This section documents the lifecycle (collection / processing /
retention / deletion) for the five highest-volume / highest-leverage
classes. The remaining four (operator credential, tenant identifier,
CEII, audit-trail metadata) follow the same pattern and are
referenced via Section 2 + the per-class anchors.

### 3.1 Operator identity (class 1)

**Collection.** Operator identity enters the platform through three
paths:

1. **Resolved Windows username** — every reviewer / operator action
   in the review UI flow defaults the `reviewer` field from
   `$env:USERNAME` per the demo-script convention. The platform
   never asks the operator for a separate identity (no platform-level
   user registration).
2. **`site.toml::[flight].pilot`** — the operator manually enters
   the pilot's full name in the site.toml. Real-shape examples
   include "J. Martinez" (`example-methane`) and similar in
   `acme-energy-permian-block-7` / `permian-demo-block-a`.
3. **EXIF Author / Artist / OwnerName / Copyright tags** — written
   by camera firmware at capture time IF the operator configured
   the camera with their name. The platform itself does NOT read
   these tags (grep-verified per
   `compliance/audit/per_tenant_trigger_surface.md` §2.1) but they
   remain in the raw JPEG byte stream until `tnv/ingest_scrub.py`
   strips them.

**Processing.** The platform processes operator identity through
four pathways:

1. **Audit log emission** — every audit event written by `tnv/audit_log.py::emit()`
   carries an `actor` field. The `actor` is set by the calling
   subsystem to `reviewer:<name>` for review-state changes
   (`frontend/review_data.py:377`) and `operator:<name>` for
   manual operations. No platform-side masking is applied at write
   time (append-only contract); masking is **export-time only** via
   `tnv/masking.py::mask_audit_log_event`.
2. **Review-state sidecar** — `frontend/review_data.py` writes
   `states.<detection_id>.reviewer = <name>` on every state change.
   Atomic-write semantics prevent partial-write corruption.
3. **Deliverable embedding** — `[flight].pilot` and `[customer].name`
   may flow into deliverable headers (XLSX cover pages, PDF reports);
   the platform's masking policy `redact_metadata_keys` covers
   per-deliverable redaction.
4. **EXIF deny-list scrub at ingest** — `tnv/ingest_scrub.py`
   removes operator-identifying EXIF tags **before any platform
   extractor sees the file**; the source files are never modified;
   the output directory is the platform's source-of-truth for
   downstream processing.

**Retention.** Per `compliance/audit_log_retention.md`:
- Audit-log entries carrying operator identity: **10 years**, immutable,
  tamper-evident (`actor`, `details.reviewer`).
- Detection records carrying review-state reviewer (via sidecar): **7
  years minimum** cross-domain (operator identity surfaces only in the
  sidecar, not in the locked detection record dataclass).
- Mission records (Part 107) listing pilot name: **3 years minimum**
  per FAA airspace-review practice.

**Deletion.** Per `compliance/runbooks/operator_scheduled_deletion_procedure.md`:
- Tenant termination (DPA §9) triggers destruction within 30 days;
  CCPA verifiable consumer deletion request triggers within 45 days
  (Cal. Civ. Code § 1798.105 / § 1798.130); GDPR Article 17 right to
  erasure triggers without undue delay (≤ 1 month per Article 12(3)).
- Destruction emits `data.destroyed` per artefact and one
  `data.destruction_certificate_issued` per signed certificate
  (`compliance/agreements/destruction_certificate_template.md`).
- Operator identity exception per procedure §6: the destruction
  certificate itself + the `actor` field on the audit-log
  `data.destruction_certificate_issued` event are retained (the
  audit-log floor governs — the destruction event must outlive
  the destroyed data).

### 3.2 GPS / geolocation (class 4)

**Collection.** GPS / geolocation enters the platform through three
paths:

1. **Telemetry CSV** — the per-extractor `telemetry_path` is the
   primary GPS pathway. Each domain's `thermography/extract/*/contract.py`
   reads the operator-provided telemetry CSV and resolves WGS-84
   lat / lon per frame.
2. **EXIF GPS tags** — `GPS GPSLatitude` / `GPSLongitude` / `GPSAltitude`
   are mentioned in `thermography/extract/solar/rjpeg.py:394` as a
   TODO but **NOT actually consumed today** (per
   `compliance/audit/per_tenant_trigger_surface.md` §2.1 — the
   helper raises `NotImplementedError`). The EXIF GPS tags remain in
   the raw JPEG until ingest scrub passes them through (deliberately
   preserved per `tnv/ingest_scrub.py` critical-field preservation
   check: GPSInfo + DateTimeOriginal + Make + Model are NEVER stripped).
3. **`[site].location`** — text geocode entered by the operator in
   site.toml (e.g., "Permian Basin, Reeves County, TX, USA").
   County-level text alone is low PII concern but combined with
   `[flight].pilot` produces a (person, place) pair that triggers
   Florida FIPA.

**Processing.** GPS / geolocation flows through four pathways:

1. **Detection record `centroid_lat` / `centroid_lon`** — every
   domain's `*Detection.to_dict()` outputs these fields. Working
   agreement #3 makes this mandatory; there is no platform-side
   detection without geolocation.
2. **GeoJSON geometry** — `Polygon` / `Point` / `MultiPolygon`
   vertices serialised per `shapely.geometry.mapping()`.
3. **`extraction_provenance.raw_paths`** — file paths that may embed
   operator-name path segments (e.g.,
   `C:\Users\badwo\...\customers\acme-energy\...`); flagged HIGH
   PRIORITY MASKING-REQUIRED per per_tenant_trigger_surface §2.3.
4. **Masking pipeline** — `tnv/masking.py::mask_coordinates`
   (coordinate-precision reduction); `_mask_geojson_geometry`
   (deep-walk per `tnv/masking.py:309-372`); `data.masked` audit
   event captures the witness hash + the policy applied.

**Retention.** Per `compliance/audit_log_retention.md`:
- Detection records (cross-domain): **7 years minimum**; carries GPS.
- Substation BCSI / CEII detection records: per Tenant CIP-011 /
  CIP-008 schedule; **3 years minimum** on Platform side.
- EPA OOOOb methane detection records: **5 years minimum** per 40 CFR
  60.5420b; **7 years recommended** for enforcement statute of
  limitations buffer.
- PHMSA 49 CFR 192 leak survey records: **5 years** per 49 CFR 192.709.
- Solar PV thermal inspection records (warranty evidence): **module
  warranty period** (typ. 25-30 years).

**Deletion.** Per `compliance/runbooks/operator_scheduled_deletion_procedure.md`:
- The destruction certificate template captures the spatial scope
  (per-site / per-tenant / per-date-range) of destroyed GPS-bearing
  records.
- NERC CIP-011-3 R2 evidence retention exception applies for any
  destruction of BCSI-classified records — the certificate's §6.3
  documents the per-tenant exception.
- Where GPS / geolocation is the breach-trigger identifier under
  Florida FIPA, the breach-incident-mitigation trigger (IR runbook
  §C.1-§C.5) may accelerate the destruction clock.

### 3.3 Farmer confidential (class 6)

**Collection.** Farmer confidential enters the platform through:

1. **Per-mission agriculture flight** — the operator runs an
   agriculture pipeline; the orchestrator sets
   `data_classification = "farmer_confidential"` by default
   (`ml/inference/agriculture/record.py` `_VALID_DATA_CLASSIFICATIONS`
   default).
2. **`[agriculture]` site.toml block** — `data_classification`,
   `field_name`, `crop_type` are operator-set; the `data_classification.default_applied`
   audit event fires when the default applies (i.e., the operator
   did not explicitly classify).
3. **Customer-side data flow** — the operator's tenant (typically a
   farmer / agricultural co-op / processor) provides per-farm
   location + field-naming convention; the platform never collects
   farmer data directly (no consumer-facing farmer portal).

**Processing.** Farmer confidential flows through:

1. **Detection record classification field** — `data_classification`
   on every `AgricultureDetection.to_dict()` output; `__post_init__`
   raises on out-of-set values.
2. **DLP egress matrix** — `compliance/frameworks/data_leakage_prevention.md`
   §3 prohibits `farmer_confidential` egress via cloud sub-service
   (CIPSEA mirror cell — never aggregate across tenants per DPA §3.3).
3. **`field_name` masking** — `tnv/masking.py::redact_metadata_keys`
   recommended example includes `field_name` (per `tnv/masking.py:49`)
   for any cross-tenant or sub-contractor delivery.
4. **Aggregated-anonymized publication** — when the tenant
   affirmatively classifies as `aggregated_anonymized`, farm
   identifiers are stripped and area is aggregated; only the
   aggregated form is publishable.

**Retention.** Per `compliance/audit_log_retention.md`:
- Agriculture `farmer_confidential` data: **12 months operational; 7
  years where USDA RMA crop insurance references**.
- Agriculture `aggregated_anonymized` data: **per tenant agreement,
  indefinite by default**.

**Deletion.** Per
`compliance/runbooks/operator_scheduled_deletion_procedure.md`:
- CIPSEA penalty exposure (criminal: up to $250,000 fine + 5 years'
  imprisonment per employee / agent for willful disclosure) drives
  destruction-discipline aggressively for farmer-confidential records.
- Tenant termination + 30-day destruction clock (DPA §9 default) is
  the typical trigger; aggregated-anonymized records may be retained
  per the tenant's election in the destruction certificate scope
  exclusion.

### 3.4 BCSI (class 7)

**Collection.** BCSI enters the platform through:

1. **Substation mission flight** — the operator runs a substation
   pipeline against utility-provided assets; the orchestrator sets
   `nerc_cip_classification = "unknown"` by default (the platform
   refuses to assume the tenant's classification).
2. **Tenant-side affirmative classification** — the utility's
   responsible-entity-side classification authority designates
   `BCSI` / `CEII` / `public` per CIP-011-3 R1 procedures; the
   platform records the designation but does NOT make the
   classification call.
3. **Per-tenant BCSI handling agreement** — `compliance/agreements/<tenant>.yaml`
   must be on file BEFORE the platform processes any substation
   imagery (compliance agent hard rule).

**Processing.** BCSI flows through:

1. **NERC CIP classification gate** — `unknown` blocks publishability
   via `nerc_cip_unclassified` quality flag; publishability gate
   refuses non-`-prod` model versions; both are platform-side preventive
   controls.
2. **DLP egress matrix** — `compliance/frameworks/data_leakage_prevention.md`
   §3 prohibits BCSI egress via email / cloud-storage shared link /
   cloud sub-service; permits SFTP to CIP-004-7-authorised endpoint,
   utility's own portal, physical media with chain-of-custody, API
   with TLS 1.3 + signed payloads to CIP-004-7-authorised recipient
   (Restricted).
3. **Masking at export** — `redact_metadata_keys = ["bay_id", "bay_name"]`
   + `coordinate_precision_m ≥ 100` per IR runbook §C.1
   preventative-control recommendations.
4. **Audit-log capture** — every access / export of BCSI emits an
   audit event; CIP-004-7 evidence package depends on this.

**Retention.** Per `compliance/audit_log_retention.md`:
- Substation imagery classified BCSI / CEII (detection records,
  extraction artefacts): **per Tenant CIP-011 / CIP-008 schedule;
  platform default = 3 years minimum**.
- Substation imagery access log entries: **6 years** per NERC CMEP
  audit cycle (6-year lookback).

**Deletion.** Per
`compliance/runbooks/operator_scheduled_deletion_procedure.md`:
- NERC CIP-011-3 R2 (BES Cyber Asset Reuse and Disposal) is the
  controlling regulation. The destruction certificate (Section 6.3)
  documents the per-tenant CIP-011-3 R2 evidence retention exception.
- IR runbook §C.1 (BCSI inadvertent disclosure) playbook is the
  controlling procedure when destruction is triggered by a
  breach-incident-mitigation rather than a planned termination.

### 3.5 EXIF camera metadata (class 3)

**Collection.** EXIF camera metadata enters the platform through:

1. **Raw JPEG upload from the operator's camera** — DJI / FLIR /
   Workswell / MicaSense / Sentera / Teledyne FLIR / Parrot
   firmware writes EXIF / IPTC / XMP tags at capture time.
2. **Operator-side camera configuration** — `Author` / `Copyright` /
   `OwnerName` / `CameraOwnerName` are populated IF the operator
   configured these fields in the camera's menu before flight.
   Whether they are populated is OUT OF the platform's control
   (operator-side firmware configuration).
3. **No consumer-side collection** — the platform never collects
   EXIF from end-data-subjects (no consumer-facing image upload).

**Processing.** EXIF camera metadata flows through:

1. **Ingest-time scrub** — `tnv/ingest_scrub.py::scrub_directory`
   walks the operator's raw upload directory; strips the 6-field
   EXIF deny-list (`Author`, `Copyright`, `Artist`, `OwnerName`,
   `CameraOwnerName`, `BodySerialNumber`) + `MakerNote`; IPTC
   `Byline` / `Credit` / `Contact` + XMP `dc:creator` / `dc:rights`
   are dropped via Pillow's save-time IPTC / XMP best-effort drop.
2. **Critical-field preservation** — GPSInfo + DateTimeOriginal +
   Make + Model + FocalLength + LensModel are PRESERVED (working
   agreement #3 requires GPS; extractors require capture timestamp
   + camera model).
3. **Source-file immutability** — source files are NEVER modified;
   scrubbed copies are written to a separate output directory; the
   operator's source-of-truth raw imagery is preserved.
4. **Per-file audit event** — `ingest.exif_scrubbed` event captures
   fields stripped + fields preserved + SHA-256 before / after +
   file size before / after.

**Retention.** Per `compliance/audit_log_retention.md`:
- `ingest.exif_scrubbed` events retained at same class as `data.masked`
  (10 years).
- The scrubbed JPEG files themselves are retained per the
  retention class of the detection records they feed (the per-domain
  retention floor in §"What gets retained" — 5 / 7 / 25-30 years
  depending on domain).

**Deletion.** Per
`compliance/runbooks/operator_scheduled_deletion_procedure.md`:
- Destruction of EXIF-bearing JPEGs follows the same destruction
  procedure as the detection records they feed; per-artefact
  `data.destroyed` event captures the SHA-256-before-destruction
  per NIST SP 800-88 Rev 1 Section 2 (Clear / Purge / Destroy).
- The pre-scrub source-of-truth JPEGs (carrying the operator-
  identifying EXIF tags) are the operator's responsibility to
  destroy on the same clock — the platform's ingest scrub produces
  a scrubbed COPY but does not delete the source; operator IT team
  destruction of the source directory closes the lifecycle.

### 3.6 Remaining classes — cross-references

The lifecycle for the remaining four classes follows the same
pattern. Rather than duplicate the structure, see:

| Class | Collection | Processing | Retention | Deletion |
|---|---|---|---|---|
| 2 Operator credential | `[flight].pilot_credential` (site.toml — operator manual entry) | `tnv/ingest_scrub.py` MakerNote scrub; onboarding checklist enforces type-only convention | Same as audit-log entries (10 years) when present in audit-log details; otherwise per the site.toml retention (operationally retained as long as the site directory) | Per scheduled-deletion procedure; treated as identifier-like in the destruction certificate scope |
| 5 Tenant identifier | site.toml `[methane|substation|agriculture|solar].tenant_id` (operator manual entry) | Dataclass `__post_init__` tenant isolation; pseudonymisation via `tnv/masking.py::pseudonymise_tenant_id` | Per detection-record floor (7 years minimum cross-domain) | Per scheduled-deletion procedure; tenant termination triggers destruction within 30 days (DPA §9) |
| 8 CEII | Tenant-side affirmative classification (same path as BCSI) | Same as BCSI plus FERC eFiling channel (channel 8 per DLP §3) for CEII-marked submissions | Same as BCSI (3 years minimum on Platform side) | Same as BCSI (NERC CIP-011-3 R2 + IR runbook §C.2) |
| 9 Audit-trail metadata | Every audit-log emit (`tnv/audit_log.py::emit()`) | `tnv/masking.py::mask_audit_log_event` + `mask_audit_log_file` (export-time only); source `audit_log.jsonl` never modified | 10 years (audit log) / ≥3 years (`data.destroyed`) / life-of-platform (the 7 lifecycle-bound events) | The audit log is NEVER destroyed before its retention floor — the destruction certificate (`compliance/agreements/destruction_certificate_template.md` §6) preserves the audit log itself even when the underlying data is destroyed |

---

## Section 4 — Per-jurisdiction privacy regime mapping

This section maps the platform's processor-vs-controller stance to
four jurisdictions where a tenant may be domiciled. **Honest framing:
the platform is a single-laptop tool with no live tenants as of
2026-05-23; first-tenant onboarding in any of these jurisdictions
requires a fresh per-tenant DPA + counsel review.**

| Jurisdiction | Authority | Applies when | Platform's controller / processor stance | Cross-reference |
|---|---|---|---|---|
| **United States — Federal** | CIPSEA / Pub. L. 115-435 (per-farm confidentiality + criminal penalty); 7 U.S.C. § 2276 (USDA per-farm confidentiality); NERC Reliability Standard CIP-011-3 (BCSI); NERC Reliability Standard CIP-008-6 (incident reporting clock); 18 CFR § 388.113 (FERC CEII); EPA OOOOb at 40 CFR 60.5420b (operator recordkeeping); PHMSA 49 CFR 192.709 (leak survey recordkeeping); FAA 14 CFR Part 107 (Remote Pilot Certificate as identifier); American Security Drone Act of 2023 + FY25 NDAA Section 1709 (FAR 52.240-1 effective 2025-12-22 — drone hardware restrictions). | Tenant data touches a federal regulatory regime (agriculture / USDA NASS; energy / FERC / NERC; oil & gas / EPA-PHMSA; federal-utility / federal-procurement). | **Processor** to the operator (the controller); the operator-tenant DPA defines the flow-through to the tenant's own regulatory regime. The platform is the data processor; the operator is the data controller in the master agreement. | `compliance/jurisdictions/us_federal.md` |
| **United States — State** | 10-state verified matrix (TX / CA / CO / NM / IA / IN / NY / IL / WA / FL) — see `compliance/jurisdictions/us_state_breach_notification_matrix.md`; Tex. Bus. & Com. Code § 521.053; Cal. Civ. Code § 1798.82 / § 1798.105 / § 1798.110 / § 1798.130; Colo. Rev. Stat. § 6-1-716; NMSA § 57-12C-6; Iowa Code § 715C.2; Ind. Code § 24-4.9-3-3; N.Y. Gen. Bus. Law § 899-aa (as amended 2024-12-21 effective 2025-03-21); 815 ILCS 530/10 (Illinois) + 740 ILCS 14 (BIPA); RCW § 19.255.005 / .010 / .040 (Washington — broad PII + private right of action); Fla. Stat. § 501.171(1)(g) (FIPA — geolocation as PII since 2023). | Tenant or operator domiciled in scope state; tenant's customer / data-subject states (residency of individuals whose data the tenant submits to the Platform). | **Processor** to the operator (the controller). **Florida is the geolocation-trigger outlier** — 9/10 NO trigger / Florida YES for stripped-down `tenant_id + GPS + EXIF` exposure scope per matrix §6 verdict. **Washington is the broad-PII + private-right-of-action outlier** (RCW 19.255.040). **New York is the biometric + medical / health-insurance outlier** (post-2024 amendment). | `compliance/jurisdictions/us_state_breach_notification_matrix.md` + `compliance/audit/per_tenant_trigger_surface.md` §3 + §4 |
| **European Union** | Regulation (EU) 2016/679 (GDPR) — Articles 4 (definitions), 5 (principles), 6 (lawfulness), 13 / 14 (notice), 15 (right of access), 16 (rectification), 17 (erasure), 18 (restriction), 20 (portability), 21 (objection), 22 (automated decision-making), 25 (data protection by design and by default), 32 (security of processing), 33 (breach notification — 72-hour clock), 35 (DPIA). Cross-border transfer of personal data to the US requires Standard Contractual Clauses (SCCs) per Article 46 or an adequacy decision (the EU-US Data Privacy Framework adopted 2023-07-10). | Tenant or end-data-subject is EU-resident; cross-border transfer to the US requires SCCs or DPF reliance. | **Processor** to the operator (the controller). The platform is a **sub-processor** when an operator engages an EU-resident tenant that is itself a controller. **No live EU data flow as of 2026-05-23**; first EU tenant requires a fresh per-tenant DPA + counsel review + SCC / DPF adequacy determination + Article 13 / 14 notice content review + potential Article 35 DPIA. The platform's processor-of-processor sub-processor stance is the most complex single posture in this framework and the most counsel-sensitive. | DPA template + per-tenant EU transfer clauses (verify present per Section 4.3 below); `compliance/jurisdictions/us_federal.md` for the federal-side regime overlap |
| **United Kingdom** | UK GDPR + UK Data Protection Act 2018 (DPA 2018). UK-specific adequacy ruling for US transfers (the UK Government's adequacy decision for the US under the UK Extension to the EU-US Data Privacy Framework, effective 2023-10-12) requires per-tenant verification. ICO (Information Commissioner's Office) is the supervisory authority. | UK-resident tenant or data subject; cross-border transfer to the US requires UK Extension to the EU-US DPF or UK-specific SCCs (IDTAs — International Data Transfer Agreements). | Same as EU — **processor** to the operator (controller). The platform is a **sub-processor** when an operator engages a UK-resident tenant. **No live UK data flow as of 2026-05-23**; first UK tenant requires per-tenant DPA + counsel review + IDTA / UK Extension to DPF adequacy determination. The UK DPA 2018 Section 168-178 (data subject rights) closely mirrors GDPR Articles 15-22 but with UK-specific procedural variations the operator IT team + counsel must verify per-tenant. | DPA template UK-specific clauses (verify present); ICO guidance is the controlling regulator-side reference; `compliance/jurisdictions/us_federal.md` cross-reference for the federal-side regime overlap when the UK tenant flows data through a US-resident operator |

### 4.1 Cross-jurisdiction stance consolidation

Across all four jurisdictions, the platform's stance consolidates to:

- **The platform is ALWAYS a processor** (or sub-processor of a
  processor) — never a controller. The operator is the controller in
  the master agreement; the tenant is a controller when it submits
  controller-tier data to the operator.
- **No automatic cross-jurisdiction data transfer** — the platform
  does not auto-transmit data to any external system. Cross-border
  transfer requires the operator's chosen egress channel
  (`compliance/frameworks/data_leakage_prevention.md` §2) + the
  per-tenant DPA cross-border transfer clauses.
- **First-tenant-in-jurisdiction triggers counsel review** — the
  Section 4 row above for each jurisdiction is a documentation
  baseline; the per-tenant DPA + counsel review is the operational
  gating control for any actual customer engagement.

### 4.2 Florida outlier — operational implications

Florida's FIPA geolocation-trigger is the **single most material
divergence** in the state breach matrix. Because the platform's
working agreement #3 makes geolocation mandatory, any Florida-domiciled
tenant or Florida-data-subject exposure means the platform's typical
exposure scope (tenant_id + GPS + EXIF) automatically satisfies the
Florida trigger. Operational implications:

- **Mandatory** `coordinate_precision_m ≥ 100` in the masking policy
  for Florida-exposed tenants per per_tenant_trigger_surface §3 row;
- **Mandatory** EXIF Author / Copyright scrub at upload (already on
  by default via `tnv/ingest_scrub.py` 6-field deny-list);
- **Mandatory** counsel sign-off before first delivery per the
  per-tenant onboarding checklist.

The Florida outlier is also the reason the per-tenant trigger-surface
audit framework was authored (sixth follow-up trigger).

### 4.3 EU / UK new-tenant onboarding checklist

When an EU or UK tenant first engages, the operator IT team + counsel
must complete:

1. **DPA cross-border transfer clauses** — verify Standard Contractual
   Clauses (SCCs) per GDPR Article 46 OR EU-US DPF adequacy reliance
   (per 2023-07-10 EU Commission adequacy decision) OR UK Extension
   to DPF reliance (per 2023-10-12 UK Government adequacy decision) OR
   UK IDTA — as applicable.
2. **Sub-processor disclosure** — per
   `compliance/agreements/sub_processor_list_template.md`, deliver
   the per-tenant sub-processor list filtered from the master
   supplier register (`compliance/audit/supplier_register.md`) per
   the `compliance/frameworks/supplier_relationships.md` §6
   derivation procedure.
3. **Article 13 / 14 notice content** — operator-tenant contracted;
   the platform's role is to surface the data classes processed
   (Section 2 of this framework) so the tenant can satisfy its
   own notice obligations to its data subjects.
4. **Potential Article 35 DPIA** — if the tenant's processing meets
   the high-risk threshold (likely YES for any per-farm geolocation
   data given the volume + spatial precision + farmer-confidential
   sensitivity), the tenant conducts the DPIA; the platform's
   per-tenant trigger-surface audit at
   `compliance/audit/per_tenant_trigger_surface.md` serves as the
   platform-side equivalent input.
5. **Article 33 breach-notification clock** — 72 hours from
   awareness for personal data breaches; the IR runbook §C.1-§C.5
   per-incident playbooks must be aligned with this clock by the
   per-tenant fill-in (DPA §8).

---

## Section 5 — Data subject rights handling

Document the platform's approach to data subject rights (DSRs) under
GDPR / CCPA / CPRA / UK DPA 2018 / state-equivalent regimes. **Honest
framing: the platform has NO direct customer-facing identity surface;
all DSR requests are operator-mediated.**

| # | DSR type | Platform's role | Operator's role |
|---|---|---|---|
| 1 | **Right of access** (GDPR Article 15 / CCPA § 1798.110 / CPRA Section 14 / UK DPA 2018 § 45) — the data subject's right to obtain confirmation of processing + copies of their personal data | Provide the operator with the query tool: `tnv.audit_log.read_events()` (filter by `tenant_id` / `site_id` / `mission_id` + event-type filter); per-site detection JSON at `<site_dir>/analysis/*_detections.json`; ingest-report JSON; per-site review-state sidecar (filtered to detections relevant to the DSR scope). All filtered to the requesting data subject's identifier set per the operator's classification. The platform tooling is read-only at the DSR-fulfilment surface — read APIs only, never auto-disclosure. | Operator searches per-tenant data + responds to tenant; tenant in turn responds to the data subject (the platform is two contractual hops away from the data subject in most flows — operator-tenant-subject). The operator IT team coordinates the assemble-and-redact workflow with the tenant; the platform's read APIs are the input. Response window: GDPR Article 12(3) = without undue delay, ≤ 1 month; CCPA § 1798.130 = 45 days extendable once by 45 days with notice. |
| 2 | **Right to rectification** (GDPR Article 16 / CCPA § 1798.106 — analogous; CPRA § 1798.106 — explicit) — the data subject's right to correct inaccurate personal data | Detection records are **immutable** by the audit position (the `*Detection` dataclass is frozen + `__post_init__` validated; no in-place update path). Operator records a "correction" via two mechanisms: (a) review-state sidecar (`frontend/review_data.py` — `state ∈ {"accepted", "rejected", "needs_review"}` plus free-text notes capturing the rectification); (b) new audit event (`review.state_changed` + `details.notes` capturing the corrective rationale). The historical record is preserved (working agreement #6 — audit everything); the correction is layered on top. | Operator coordinates with the tenant on what "correction" means at the platform's audit position (the platform processes inspection findings — the appropriate rectification analogue is typically "reclassify this detection" or "mark this detection as rejected per data-subject input", not "delete the underlying capture"). For deletion-class corrections, the operator routes through DSR #3 below instead. The audit-log floor is preserved per `compliance/audit_log_retention.md`; the destruction certificate procedure may be invoked. |
| 3 | **Right to erasure / "right to be forgotten"** (GDPR Article 17 / CCPA § 1798.105 / CPRA § 1798.105 / UK DPA 2018 § 47) — the data subject's right to obtain erasure without undue delay | Per `compliance/runbooks/operator_scheduled_deletion_procedure.md` — the operator executes destruction on the underlying media per NIST SP 800-88 Rev 1 categories (Clear / Purge / Destroy); the platform RECORDS the destruction via `data.destroyed` (per artefact) and `data.destruction_certificate_issued` (per signed certificate); the platform's append-only audit log preserves the destruction record; the destruction certificate template at `compliance/agreements/destruction_certificate_template.md` is the customer-facing artefact. | Operator executes destruction (Section 2 of the procedure — identify scope via audit-log query + filesystem walk); issues certificate (Section 7 of the procedure); documents the §6 retention exceptions (regulator-floor floors that cannot be deleted within the DSR clock — e.g., CIP-011-3 R2 evidence retention for BCSI; 40 CFR 60.5420b 5-year retention for OOOOb-relevant methane evidence; PHMSA 49 CFR 192.709 5-year retention; the audit log itself per A.5.33 record protection). Response window: GDPR Article 12(3) = ≤ 1 month; CCPA § 1798.130 = 45 days; operator's DPA §9 default = 30 days. |
| 4 | **Right to data portability** (GDPR Article 20 / CCPA § 1798.130(a)(2) — analogous; CPRA — explicit) — the data subject's right to receive personal data in a structured, commonly used, machine-readable format | Export per-tenant data via existing punchlist export formats — JSON (`analysis/*_detections.json`); XLSX (per-domain punchlist); KML (GeoJSON geometry projected); GeoJSON (detection geometry); HTML reports (frontend review_data). All four export formats are machine-readable and conform to open standards (CAIQ IPY-01 verdict — "open standards used for data exchange"). Per-mission directories under `missions/<site>/` are fully portable. | Operator delivers to the data subject per the DPA-documented channel (typically the operator-tenant channel per the tenant's own DPA with its data subject; the platform's role ends at "produce the exportable bundle"). The delivery is itself a deliverable egress under the DLP framework — emits a `deliverable.egressed` event capturing channel + sensitivity-class + recipient + masking-policy-summary + pre-flight-checklist-completed. Response window: GDPR Article 12(3) = ≤ 1 month. |
| 5 | **Right to object** (GDPR Article 21 / CCPA § 1798.120 — "right to opt-out of sale / sharing" — analogous; CPRA § 1798.121 — "right to limit use of sensitive personal information") — the data subject's right to object to processing | Operator IT team handles at per-tenant level; **not technologically enforced at the platform layer** (the platform has no consumer-facing opt-out portal). The platform's record of an objection is captured via the review-state sidecar (`frontend/review_data.py`) + audit-log `review.state_changed` event with `details.notes` capturing the objection rationale and the resulting platform-side action (typically: reclassify, mark rejected, suppress from deliverable). | Operator records via review-state sidecar + audit log; per-tenant DPA defines turn-around. CCPA "Do Not Sell / Share" link is on the operator's corporate website (not the platform's surface); CPRA "Limit Use of Sensitive PI" is operator IT team scope. For farmer-confidential data: the default `farmer_confidential` classification IS the platform's structural opt-out (never aggregated across tenants per DPA §3.3). |
| 6 | **Right to restriction of processing** (GDPR Article 18 / UK DPA 2018 § 46) — the data subject's right to obtain restriction in defined circumstances | Cross-reference review-state procedure — the `rejected` review state + deliverable suppression (`unpublishable_reasons` per `tnv/<domain>.py` — `rejected` review state translates to publishability-gate block; `frontend/review_data.py` enforces the suppression). The `review.state_changed` event with `before_state` / `after_state` captures the restriction; the deliverable filtration is the technological enforcement. | Operator orchestrates the restriction per the per-tenant DPA + the data subject's specific scope; the platform's job is to honour the `rejected` state in the publishability + deliverable surface. Response window: GDPR Article 12(3) = ≤ 1 month. |
| 7 | **Right to know automated decision-making** (GDPR Article 22 / CCPA § 1798.185(a)(16) — automated decision-making rulemaking pending; CPRA — Article 14 right to receive meaningful information about automated decisions) — the data subject's right to obtain information about the automated decisions affecting them | Platform makes inference decisions via the `cv-ml` pipeline (every domain's `ml/inference/<domain>/*.py` pipeline produces detections with `model_version`, classification, severity, and `unpublishable_reasons`). **Model cards under `ml/cards/<domain>/`** document each model's decision logic — the training data manifest, the eval metrics, the inference contract, the per-domain regulatory anchors (EPA OOOOb / PHMSA / IEC TS 62446-3 / NETA MTS-2019 / NERC CIP / CIPSEA per `compliance/jurisdictions/us_federal.md`). Every detection record carries `model_version` (working agreement #4) so the per-decision provenance is the model card. | Operator surfaces the model cards + decision logic to the tenant on request; the tenant in turn surfaces to the data subject per its own controller obligations. **No fully-automated decision-making with legal or similarly significant effects on the data subject** — the platform's outputs are inspection findings reviewed by a human operator (review-state gate) before delivery to the tenant; the publishability gate refuses non-`-prod` records; the human-in-the-loop is the operative safeguard. GDPR Article 22(1) opt-out from solely-automated decisions does not apply at the platform's audit position because human review intervenes; the per-tenant DPA may extend additional safeguards. |

### 5.1 DSR fulfilment workflow

For any DSR request received by the operator (typically via the
tenant's per-tenant DPA channel), the workflow is:

1. **Operator IT team receives the DSR** — typically via the
   tenant's contact pathway (email / portal / phone); logged in
   the operator's IT-ticketing or DPA-tracked workflow.
2. **Operator IT team determines applicable regime** — Section 4
   table above; per-tenant trigger-surface audit at
   `compliance/audit/per_tenant_trigger_surface.md` is the input.
3. **Operator IT team scopes the platform's tooling** — Section 5
   row above for the applicable DSR type; identifies whether the
   request is access (DSR #1) / rectification (DSR #2) /
   erasure (DSR #3) / portability (DSR #4) / objection (DSR #5) /
   restriction (DSR #6) / automated-decision-making (DSR #7).
4. **Operator executes** — using the platform tooling identified in
   Section 5 row; emits the relevant audit event(s) (`review.state_changed`
   / `data.destroyed` / `data.destruction_certificate_issued` /
   `deliverable.egressed` / `audit_log.exported_masked` as applicable).
5. **Operator responds to tenant; tenant responds to data subject**
   — within the applicable response window (Section 5 row "Response
   window" column). The audit log preserves the chain-of-custody.
6. **Operator records the outcome** — the per-DSR ticket is closed;
   any structural changes (e.g., updated masking policy, updated
   sub-processor list, updated DPA terms) are propagated via the
   change-management procedure.

### 5.2 DSR fulfilment honest scope

- **No customer-facing DSR portal.** The platform has none; all is
  operator-mediated. The platform's tooling is read-API + masking +
  audit-log + destruction-certificate.
- **No platform-internal DPO.** The operator IT team is the DPO
  responsibility-holder per the operator's contractual stance;
  per-tenant DPA may further delegate. The platform supports the
  operator's DPO function but does not staff it.
- **No automated DSR-fulfilment workflow.** All DSR fulfilment is
  operator-IT-team-executed using the platform's read APIs + the
  operator IT team's chosen ticketing / DPA-tracking system.

---

## Section 6 — Privacy-by-design anchors

The platform's existing privacy-by-design controls. This section is
short and **cross-reference-heavy** (does not re-describe; lists with
anchors). Per ISO/IEC 27001:2022 A.8.27 (Secure system architecture
and engineering principles) + A.5.34 (Privacy and protection of PII)
+ GDPR Article 25 (Data protection by design and by default).

- **Default-deny tenant isolation** — working agreement #2 ("Tenant
  isolation is non-negotiable"); enforced at the dataclass
  `__post_init__` level across all four domains (methane / solar /
  substation / agriculture); locked by **24 pytest invariants** in
  `tests/test_invariants.py` (parametrised `_ISOLATION_CASES` per
  domain). Every detection record carries non-empty `tenant_id` or
  fails construction. See
  `compliance/frameworks/access_control_policy.md` §4.1 (Tenant
  isolation as the primary access-restriction surface).
- **Default-confidential data classification** — `data_classification = "farmer_confidential"`
  is the default in `ml/inference/agriculture/record.py`;
  `nerc_cip_classification = "unknown"` is the default in
  `ml/inference/substation/record.py`; the `unknown` value triggers
  the `nerc_cip_unclassified` quality flag which blocks publication.
  The platform-internal `unpublishable_reasons` block delivery of
  unclassified records (per the publishability gate in
  `tnv/<domain>.py`). See also CAIQ DSP-01 / DSP-02 pre-baked
  answers.
- **Masking at export** — `tnv/masking.py` with four masking levels:
  1. **Coordinate rounding** — `mask_coordinates` + `_mask_geojson_geometry`
     deep-walk;
  2. **Pseudonymisation** — `pseudonymise_tenant_id` / `pseudonymise_reviewer` /
     `pseudonymise_audit_actor` (SHA-256 prefix-with-salt, salt
     rotated per delivery);
  3. **Top-level + nested-key + path-segment redaction** —
     `redact_metadata_keys` with deep-walk into nested
     `extraction_provenance.raw_paths` path segments;
  4. **Audit-log + sidecar masking** — `mask_audit_log_event` /
     `mask_audit_log_file` for the audit log; `apply_to` for
     review sidecar copies; `redact_audit_notes` for
     `details.notes` free-text.
- **Ingest-time deny-list** — `tnv/ingest_scrub.py` strips the
  EXIF deny-list (6 fields + MakerNote) before any platform
  extractor sees the file; IPTC + XMP segments dropped via Pillow
  save-time best-effort; source files NEVER modified; per-file
  `ingest.exif_scrubbed` audit event captures fields stripped +
  preserved + SHA-256 before / after.
- **Append-only audit log** — `tnv/audit_log.py::emit()` opened in
  `"a"` mode; atomic per-line write (full JSON serialised first,
  then `(serialised + "\n")` written in ONE `.write()` call);
  `f.flush()` after every write; file is NEVER seeked, compacted,
  or overwritten. Tenant-scoped per-site at
  `<site_dir>/analysis/audit_log.jsonl`; preserves accountability
  without aggregating across tenants.
- **Per-classification × channel egress matrix** —
  `compliance/frameworks/data_leakage_prevention.md` §3 (4 × 8
  matrix: `public` / `farmer_confidential` / `BCSI` and `CEII` /
  `pseudonymised` against 8 egress channels; every Prohibited cell
  cross-references the controlling regulation — NERC CIP-011-3 R1
  for BCSI; 18 CFR § 388.113 for CEII; CIPSEA / 7 U.S.C. § 2276
  for farmer-confidential).
- **Salt rotation per delivery** — `MaskingPolicy.salt` is cycled
  per delivery for unlinkability (per
  `compliance/frameworks/cloud_service_governance.md` §3.3 and DPA
  §10); clear-text salt is NEVER logged; only a witness hash is
  emitted in the `data.masked` audit event.
- **Atomic write semantics** — prevents partial-write data
  corruption that could leak intermediate state across:
  `tnv/ingest_scrub.py` (`.tmp` + `os.replace()`),
  `frontend/review_data.py` (sidecar JSON atomic write),
  `tnv/audit_log.py` (atomic per-line write contract),
  `tnv/masking.py::mask_audit_log_file` (output JSONL atomic write).
- **No automatic cross-jurisdiction data transfer** — the
  platform does not auto-transmit data to any external system per
  ISO/IEC 27001:2022 A.5.14 (Information transfer) and the
  compliance agent hard rule: methane detections that exceed a
  regulatory threshold trigger a "draft report to operator" never
  an automated submission to a regulator. Human-in-the-loop is the
  operative cross-border control.
- **Per-tenant trigger-surface audit** — `compliance/audit/per_tenant_trigger_surface.md`
  is the platform-side DPIA-equivalent input. Per-tenant audit
  runs against the 46-field catalogue across 6 surfaces; produces
  per-state trigger matrix + pseudonymisation safe-harbour
  verdict + onboarding-checklist sign-off page.

---

## Section 7 — Honest scope statement + document control

### 7.1 What "Implemented (basic)" means for this control

| Dimension | Basic (this framework) | Advanced (not implemented) |
|---|---|---|
| PII class inventory | Unified 9-class Section 2 master table | Continuously-updated PII data-discovery tool (BigID / OneTrust / Securiti) with automated PII tagging |
| Lifecycle per class | Documented collection / processing / retention / deletion (Section 3) — 5 representative classes + 4 cross-referenced | Per-class lifecycle automation with data-flow-mapping tooling |
| Per-jurisdiction regime mapping | 4-jurisdiction table (US federal / US state / EU / UK) with verified citations (Section 4) | Continuous regulatory horizon scanning (LexisNexis / Bloomberg Law / WorldCC) with automated alerts on amendments |
| DSR-handling roles | 7-row DSR-type × platform-role × operator-role table (Section 5) | Automated DSR-fulfilment portal with self-service customer interface |
| Privacy-by-design anchors | Cross-reference inventory of existing controls (Section 6) | Continuous privacy-by-design assessment workflow integrated with change management |
| DPIA workflow | Per-tenant trigger-surface audit (`compliance/audit/per_tenant_trigger_surface.md`) as platform-side DPIA-equivalent input | Full GDPR Article 35 DPIA template + workflow integration with the operator IT team's chosen GRC tool |
| DPO role | Operator IT team holds the DPO responsibility per DPA | Dedicated platform-internal DPO with appointed contact + ICO / supervisory-authority registration |
| Customer-facing DSR portal | None — operator-mediated | Self-service DSR portal with verification + workflow + audit-log integration |
| PIMS certification | None (ISO/IEC 27701:2019 not implemented) | Full ISO/IEC 27701 PIMS extension certification |
| Audit-log integration | Existing 21 `KNOWN_EVENT_TYPES` cover the PII lifecycle (`data.masked` / `ingest.exif_scrubbed` / `audit_log.exported_masked` / `data.destroyed` / `data.destruction_certificate_issued` / `nerc_cip.classification_change` / `data_classification.default_applied` / `deliverable.egressed`) | New per-PII-event-type audit events (DSR-received / DSR-fulfilled / consent-given / consent-withdrawn) |

**Honest scope sentence**: the platform's role is **documentation +
classification + masking-tooling + read-API + destruction-runbook**;
the operator IT team is the **DSR-fulfilment-executor** and the
**DPO-responsibility-holder**; **no automated DSR portal is on the
roadmap**; **no PIMS / 27701 certification is on the roadmap**. The
"basic" verdict reflects exactly the platform's posture: a unified
framework + class inventory + lifecycle documentation + jurisdiction
mapping + DSR-role table + privacy-by-design anchors — NOT an
automated PII management surface.

### 7.2 What is NOT closed by this framework

- **A platform-internal DPO function.** The DPO responsibility is
  the operator IT team's per DPA (or per the tenant's own DPO
  designation in the operator-tenant chain). The platform does not
  staff a DPO role.
- **A customer-facing DSR portal.** No self-service interface; all
  DSR requests are operator-mediated per Section 5.
- **An automated DPIA workflow.** The per-tenant trigger-surface
  audit at `compliance/audit/per_tenant_trigger_surface.md`
  serves as the platform-side DPIA-equivalent input until / unless
  a real DPIA cycle is engaged. No automated GRC tool integration.
- **ISO/IEC 27701:2019 PIMS certification.** Not on the roadmap.
- **Continuous PII discovery / data-flow-mapping tooling.** No
  BigID / OneTrust / Securiti integration. The 9-class inventory
  is manually maintained per the review cadence.
- **Automated consent management.** The platform has no
  consent-management platform (CMP); the tenant's own data subjects
  consent to the tenant's processing, not the platform's. The
  operator-tenant DPA flow-through governs.
- **Automated cross-border transfer monitoring.** SCCs / DPF /
  IDTAs are operator IT team + counsel scope; the platform does
  not poll vendor jurisdictions or auto-flag transfers.
- **Privacy training programme for the platform team.** Operator
  IT team scope.

### 7.3 No new audit-log event types

This framework does NOT register any new audit-log event types. The
existing **21 `KNOWN_EVENT_TYPES`** in `tnv/audit_log.py` cover the
PII lifecycle through the following events:

| Event type | PII lifecycle role |
|---|---|
| `data.masked` | Masking applied at export (any class) — primary privacy-preserving event |
| `ingest.exif_scrubbed` | EXIF camera metadata (class 3) — collection-time scrub |
| `audit_log.exported_masked` | Audit-trail metadata (class 9) — export-time masking |
| `data.destroyed` | All classes — destruction lifecycle (per-artefact) |
| `data.destruction_certificate_issued` | All classes — destruction lifecycle (per-certificate) |
| `nerc_cip.classification_change` | BCSI / CEII (classes 7 + 8) — classification lifecycle |
| `data_classification.default_applied` | Farmer confidential (class 6) — default-classification audit |
| `deliverable.egressed` | All classes — egress lifecycle per DLP framework §3 matrix |
| `review.state_changed` | Audit-trail metadata (class 9) + restriction / rectification DSRs |
| `cloud_service.enabled` / `cloud_service.disabled` | Tenant identifier (class 5) + audit-trail metadata — sub-processor lifecycle |
| `external_review.finding_remediated` | All classes — pen-test / code-review remediation lifecycle |

A future iteration could add `dsr.received` / `dsr.fulfilled` event
types if DSR volume materially grows; the current honest-scope
posture is that operator IT team ticketing tracks DSRs and the
platform-side audit-log entries (above) corroborate the
platform-side actions taken in fulfilment. No roadmap item.

### 7.4 Cross-reference to scope

- **The platform is processor to the operator (controller).**
  Sub-processor of operator's tenants where applicable per the
  cloud-service-governance opt-in flow (per
  `compliance/frameworks/cloud_service_governance.md` §4.1).
- **No GDPR DPIA template authored today.** The per-tenant
  trigger-surface audit at
  `compliance/audit/per_tenant_trigger_surface.md` serves as the
  platform-side equivalent until / unless a real DPIA cycle is
  engaged.
- **Counsel review is the gating control** for any per-tenant
  privacy posture; the framework is operational reference only.
- **Cross-reference**:
  `compliance/jurisdictions/us_federal.md` (federal regime);
  `compliance/jurisdictions/us_state_breach_notification_matrix.md`
  (10-state matrix); `compliance/runbooks/incident_response.md`
  §C.1-§C.5 (incident response for PII breaches);
  `compliance/audit_log_retention.md` (per-class retention floor);
  `compliance/agreements/data_processing_addendum_template.md`
  (per-tenant DPA);
  `compliance/agreements/destruction_certificate_template.md`
  (per-deletion certificate);
  `compliance/agreements/sub_processor_list_template.md`
  (per-tenant sub-processor disclosure);
  `compliance/runbooks/operator_scheduled_deletion_procedure.md`
  (deletion runbook).

### 7.5 Version

- Version: v1.0
- Effective date: 2026-05-23
- Next review: 2027-05-23 (annual) or sooner per the cadence
  triggers documented in the document header.

### 7.6 Change log

| Version | Date | Author | Notes |
|---|---|---|---|
| v1.0 | 2026-05-23 | `compliance` agent | Initial authored framework. Closes ISO/IEC 27001:2022 A.5.34 (Privacy and protection of PII) from **Partial** to **Implemented (basic)** + 2013 predecessor A.18.1.4 same closure trail. Seven sections: purpose & scope; 9-class PII inventory master table; per-class lifecycle (5 representative + 4 cross-referenced); 4-jurisdiction privacy regime mapping; 7-row DSR-handling role table; privacy-by-design anchor inventory; honest scope statement. No new audit-log event types (existing 21 cover the PII lifecycle per Section 7.3). |

### 7.7 Approval log

| Approver | Role | Date | Signature |
|---|---|---|---|
| `<TODO>` | Platform owner | `<YYYY-MM-DD>` | `<signature / git tag>` |
| `<TODO>` | Operator IT lead | `<YYYY-MM-DD>` | `<signature / git tag>` |
| `<TODO>` | Sales engineering / compliance lead | `<YYYY-MM-DD>` | `<signature / git tag>` |

---

## Cross-references

- `compliance/audit/per_tenant_trigger_surface.md` — authoritative
  46-field PII inventory across 6 surfaces; per-state trigger
  matrix template; pseudonymisation safe-harbour analysis per state;
  per-tenant onboarding checklist anchor.
- `compliance/jurisdictions/us_state_breach_notification_matrix.md`
  — authoritative 10-state breach-notification matrix verified
  2026-05-22.
- `compliance/jurisdictions/us_federal.md` — federal regulatory
  landscape (Part 107 / NERC CIP / FERC CEII / EPA OOOOb / PHMSA /
  CIPSEA).
- `compliance/jurisdictions/us_state_examples.md` — broader state
  landscape (CA CCPA / CPRA; TX HB 4; CO methane rule; NM ag privacy
  examples).
- `compliance/audit_log_retention.md` — per-class retention floor
  matrix.
- `compliance/agreements/data_processing_addendum_template.md` —
  per-tenant DPA + per-tenant fill-in for applicable privacy regime
  (US-federal / US-state / EU / UK — added by this framework).
- `compliance/agreements/destruction_certificate_template.md` —
  per-deletion certificate template.
- `compliance/agreements/sub_processor_list_template.md` —
  per-tenant sub-processor disclosure template.
- `compliance/frameworks/data_leakage_prevention.md` §3 — per-
  classification × channel egress matrix.
- `compliance/frameworks/supplier_relationships.md` — 15-category
  supplier inventory; vendor categories carrying tenant data.
- `compliance/frameworks/access_control_policy.md` — 6-role
  taxonomy; tenant isolation primary control; quarterly review.
- `compliance/frameworks/cloud_service_governance.md` — cloud
  sub-service per-tenant opt-in form; vendor attestation registry.
- `compliance/runbooks/incident_response.md` §C.1-§C.5 — data
  security incidents (BCSI / CEII / farmer data / cross-tenant /
  lost laptop / credential compromise).
- `compliance/runbooks/operator_scheduled_deletion_procedure.md`
  — operator-side deletion runbook with NIST SP 800-88 Rev 1
  categories.
- `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.34 —
  the verdict transition row.
- `tnv/masking.py` — masking module (coordinate rounding,
  pseudonymisation, redaction at 4+ levels).
- `tnv/ingest_scrub.py` — EXIF deny-list scrub.
- `tnv/audit_log.py` — 21 audit-log event types.
- `ml/inference/agriculture/record.py` — `data_classification`
  enum.
- `ml/inference/substation/record.py` — `nerc_cip_classification`
  enum.
- `compliance/questionnaires/caiq_v4_response_template.md` DSP
  domain — pre-baked DSP-01 / DSP-02 / DSP-09 / DSP-11 answers.
- `compliance/questionnaires/sig_lite_response_template.md`
  Section D — pre-baked D.1.1 / D.1.2 / D.1.7 answers.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
  twenty-third follow-up — the audit follow-up section
  documenting this framework's authoring.
