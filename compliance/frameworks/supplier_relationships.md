# Supplier Relationships Framework — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-23 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead; per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Compliance agent | `compliance` (Anthropic Claude Code agent persona) |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` Section 2.4 A.5.19 / A.5.20 / A.5.21 / A.5.22 (all currently **Partial** — closed from **Partial** to **Implemented (basic)** by this framework); Section 1 A.15.1.1 / A.15.1.2 / A.15.1.3 / A.15.2.1 / A.15.2.2 (the 2013 predecessors — same closure trail); twenty-second follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. The twenty-first follow-up identified the supplier-relationships cluster as the next highest-leverage compliance gap — the largest unified Partial cluster remaining in the Organizational theme. |
| Companion artefacts | `compliance/frameworks/cloud_service_governance.md` (cloud sub-services — Category 1 in Section 2 inventory); `compliance/audit/cloud_service_vendor_attestations.md` (vendor-attestation registry — referenced from Section 5 supplier register); `compliance/frameworks/access_control_policy.md` §3.6 (secrets managers — Category 2) + §6.5 (PAM tooling — Category 3); `compliance/frameworks/vulnerability_management.md` §2 (SCA tools — Category 4); `compliance/frameworks/monitoring_activities.md` §4 (monitoring backends — Category 5); `compliance/frameworks/data_leakage_prevention.md` §2 (cloud storage egress — Category 6); `compliance/frameworks/independent_security_review_roadmap.md` §4 (pen-test / code-review vendor criteria — Category 7); `compliance/agreements/data_processing_addendum_template.md` §10 + §11 (per-tenant cloud sub-services + DLP egress); `compliance/runbooks/threat_intelligence_consumption.md` §4 (vendor-breach trigger); `compliance/runbooks/incident_response.md` §C.6 + §E.5 (vendor-breach IR routing); `compliance/audit/supplier_register.md` (NEW — the active supplier register); `compliance/agreements/sub_processor_list_template.md` (NEW — per-tenant fill-in template); `requirements.txt` (pinned Python deps — Category 11). |
| Review cadence | Annual minimum (Section 7); quarterly per-category review per Section 4.2; sooner on any of: a new supplier category added (15 → 16+), a new vendor added to any per-category inventory, an attestation expiry within 60 days, a vendor breach affecting any active supplier, a new tenant requesting supplier-list amendments per DPA. |
| Standards referenced | ISO/IEC 27001:2013 A.15.1.1 / A.15.1.2 / A.15.1.3 / A.15.2.1 / A.15.2.2 (Supplier relationships — preserved in the 2013 cross-walk); ISO/IEC 27001:2022 A.5.19 (Information security in supplier relationships); A.5.20 (Addressing information security within supplier agreements); A.5.21 (Managing information security in the ICT supply chain); A.5.22 (Monitoring, review and change management of supplier services); NIST SP 800-161 Rev 1 (Cybersecurity Supply Chain Risk Management Practices for Systems and Organizations); American Security Drone Act of 2023 / FY25 NDAA Section 1709 (cross-reference, controlling for the drone hardware category); 31 CFR 587 (Russian Harmful Foreign Activities Sanctions — cross-reference, controlling for the photogrammetry-software category Agisoft row); CSA CAIQ v4.0.3 STA domain (Supply Chain Management — sales-engineering questionnaire alignment). |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before relying on this framework in a customer-facing
attestation. NDAA / OFAC / sanctions verdicts on specific vendors
are operator-IT-team responsibilities; the platform documents the
publicly-known sensitivity flags but does not interpret a tenant's
sanctions exposure.**

This document is the platform's framework for the **identification,
governance, monitoring, and exit** of all third parties whose
products or services touch the platform's runtime environment,
dependencies, or data. It is the contract-level anchor a tenant
auditor will reach for when a CAIQ STA-01 / STA-02 / STA-03 / STA-04
question, a SIG Lite Section V (Supply Chain Risk Management)
question, or a customer-RFP supplier-management section names
"sub-processor list", "supplier relationships policy", "ICT supply
chain", or "third-party risk management" by file type.

**Honest opening — the platform is documentation + cross-reference.**

- The **platform's role in supplier relationships** is to maintain
  this framework + the supplier register (`compliance/audit/supplier_register.md`)
  + the per-category lifecycle procedure + the customer-facing
  sub-processor list template. The platform documents the
  EXPECTATIONS and maintains the attestation-review cadence.
- The **contract-holder for most supplier relationships is the
  operator IT team**. Operator IT teams hold the contracts for:
  cloud sub-services (Category 1), secrets managers (Category 2),
  PAM tooling (Category 3), SCA tools (Category 4), monitoring /
  SIEM (Category 5), cloud storage destinations (Category 6),
  photogrammetry software (Category 10 cloud variants), connectivity
  providers (Category 15). The **platform owner** holds the
  contracts for pen-test / code-review (Category 7) and audit
  firms (Category 14) and insurance carriers (Category 13) jointly
  with the operator's broker.
- The **operator** is the contract-holder for drone hardware
  (Category 8), camera + thermal sensor hardware (Category 9), and
  desktop photogrammetry licenses (Category 10).

The framework closes ISO/IEC 27001:2022 A.5.19 + A.5.20 + A.5.21 +
A.5.22 from **Partial** to **Implemented (basic)**. The "basic"
definition: unified supplier categorisation + per-category lifecycle
procedure + supplier register format + sub-processor list template +
quarterly review cadence + audit-log integration via existing
21 `KNOWN_EVENT_TYPES` events. **Advanced** (not implemented) would
mean an automated third-party-risk-management (TPRM) platform
(Vanta / Drata / SecureFrame / OneTrust / Whistic) integration that
automates attestation expiry tracking, sub-processor change
monitoring, and vendor-questionnaire workflow. **None of those tools
are on the platform's roadmap**; see Section 7 for the honest scope
statement.

---

## Section 1 — Purpose & scope

### 1.1 Purpose

This document defines the platform's supplier relationships
framework at five levels:

- **Supplier category inventory** — fifteen documented supplier
  categories spanning runtime dependencies, infrastructure,
  hardware, software, professional services, and corporate
  services (Section 2). Each category cross-references its
  authoritative per-category inventory document.
- **Newly-documented supplier categories** — three categories
  (drone hardware + SDK; camera + thermal sensor hardware;
  photogrammetry / processing software) that have not previously
  had a dedicated framework anchor and are documented in this
  framework's Section 3.
- **Supplier lifecycle** — onboarding, ongoing review,
  decommissioning (Section 4).
- **Supplier register format** — the platform-side
  `compliance/audit/supplier_register.md` register, anchoring
  category × vendor × risk × attestation expiry × review cadence
  (Section 5).
- **Customer-facing sub-processor list derivation** — the
  procedure that derives the per-tenant sub-processor list from
  the master supplier register (Section 6).

It also documents an explicit honest scope statement (Section 7).

The framework closes ISO/IEC 27001:2022 A.5.19 / A.5.20 / A.5.21 /
A.5.22 from **Partial** to **Implemented (basic)** as the
framework's primary anchor.

### 1.2 In scope

Defined as: **the platform owner's and operator's commitments to
identify, govern, monitor, and exit relationships with all third
parties whose products or services touch the platform's runtime
environment, dependencies, or data.** This includes:

- All supplier categories listed in Section 2 (fifteen categories).
- The supplier register format (Section 5) and the customer-facing
  sub-processor list derivation (Section 6).
- Cross-references to the existing per-category inventories — the
  framework is the navigation hub, not a re-derivation of any
  inventory already documented in a sibling framework.
- The lifecycle procedure (Section 4) for onboarding, ongoing
  review, and decommissioning every supplier.

### 1.3 Out of scope

- **The operator's underlying employment relationships with its
  own staff.** The operator's IT team employment, HR-security
  posture, and staffing contracts are operator-IT-team scope per
  the access-control policy §1.3 and the SOC 2 scoping document.
  This framework concerns third-party SUPPLIER relationships, not
  employer-employee relationships.
- **The operator's broader business contracts** unrelated to the
  platform's runtime — accountant, lawyer (except as audit firm
  per Category 14), bank, payroll provider, marketing services,
  etc. The platform does not categorise these as suppliers in
  the A.5.19 sense.
- **Per-tenant authorised-recipient relationships.** A tenant's
  authorised personnel list (per CIP-004-7 for substation tenants;
  per `compliance/agreements/<tenant>.yaml`) is governed by the
  access-control policy §2 Tenant row + the DPA per-tenant
  fill-in; the platform does not treat tenant personnel as
  suppliers.
- **Customer downstream consumers.** A tenant's own contractors
  (e.g., a utility's NERC CIP auditor, a farmer's agronomy
  consultant) are out of platform supplier scope; what the tenant
  does with a delivered artefact is governed by the tenant's own
  supplier-management program.
- **Vendor-internal supply chains.** Whether W&B's downstream sub-
  processors (e.g., CoreWeave compute, AWS / GCP infrastructure)
  hold their own attestations is governed by **the vendor's own
  supply-chain governance** — the platform reviews W&B's published
  sub-processor list per Section 4.1 onboarding criterion 3
  (sub-processor disclosure) but does not re-derive the underlying
  attestation chain.

---

## Section 2 — Supplier category inventory

The table below enumerates the **fifteen** supplier categories the
platform recognises. This is the **master navigation table** — each
row cross-references the per-category inventory document (existing,
or NEW per Section 3 of this framework). Do not duplicate the
per-category inventory contents here; readers requiring the full
vendor list per category follow the cross-reference.

| # | Category | Examples | Existing inventory document | Direct contract holder | Risk level |
|---|---|---|---|---|---|
| 1 | Cloud sub-services (ML / experiment tracking) | Weights & Biases Inc.; Databricks Managed MLflow | `compliance/frameworks/cloud_service_governance.md` §2 + `compliance/audit/cloud_service_vendor_attestations.md` | Operator IT team (per cfg-flag opt-in) | High when enabled per-tenant; off by default |
| 2 | Secrets managers | Windows DPAPI; Azure Key Vault; AWS Secrets Manager; HashiCorp Vault; 1Password Business; Bitwarden Business | `compliance/frameworks/access_control_policy.md` §3.6 | Operator IT team | High (holds vendor API keys, masking salts) |
| 3 | Privileged Access Management (PAM) tools | CyberArk PAM; BeyondTrust Privileged Remote Access; Microsoft Entra PIM; Azure AD PIM (legacy alias); HashiCorp Boundary; Teleport; AWS IAM Identity Center + Session Manager | `compliance/frameworks/access_control_policy.md` §6.5 | Operator IT team | High (controls elevated access) |
| 4 | Software Composition Analysis (SCA) | pip-audit (recommended default); osv-scanner; GitHub Dependabot; Snyk Open Source; Sonatype Nexus IQ | `compliance/frameworks/vulnerability_management.md` §2 | Operator IT team | Medium (read-only scanning) |
| 5 | Monitoring / SIEM backends | Splunk Enterprise/Cloud; Datadog; Microsoft Sentinel; Elastic Stack; Grafana Loki; Wazuh; Sumo Logic | `compliance/frameworks/monitoring_activities.md` §4 | Operator IT team | High (ingests platform audit log) |
| 6 | Cloud storage (deliverable egress) | OneDrive; SharePoint; Google Drive; Dropbox; Box; customer-specified | `compliance/frameworks/data_leakage_prevention.md` §2 (channel 4) | Operator IT team (per-tenant DPA) | Medium-High depending on classification |
| 7 | Penetration testing / code review | TBD per vendor-selection criteria in `compliance/frameworks/independent_security_review_roadmap.md` §4 | `compliance/frameworks/independent_security_review_roadmap.md` §4 | Platform owner | High (engagement scope sensitive) |
| 8 | Drone hardware + SDK | DJI (M30T / M3T / Matrice 350 RTK); Skydio (X10 / X10D); Autel Robotics (EVO Max 4T); Parrot Anafi USA | (NEW: this framework §3.1) | Operator (drone fleet owner) | Medium (NDAA Section 1709 sensitivity for federal-utility tenants) |
| 9 | Camera + thermal sensor hardware | FLIR (Teledyne FLIR LLC — T-865; Zenmuse XT-S/H thermal cores); MicaSense / AgEagle (RedEdge-MX); Sentera (Double 4K); Workswell (GIS-320); DJI Zenmuse thermal payloads | (NEW: this framework §3.2) | Operator | Medium |
| 10 | Photogrammetry / processing software | Pix4D (Pix4D SA, Switzerland); DJI Terra (DJI); Agisoft Metashape (Agisoft LLC, Russia — sanctions sensitivity); OpenDroneMap (OSS community); Bentley ContextCapture | (NEW: this framework §3.3) | Operator IT team (cloud variants) + Operator (desktop licenses) | Medium (sanctions sensitivity for Agisoft) |
| 11 | Python runtime dependencies (pinned) | numpy; pandas; torch; shapely; rasterio; geopandas; streamlit; pip-audit; pytest; tifffile; opencv-python; Pillow; (full list in `requirements.txt`) | `requirements.txt` + `compliance/frameworks/vulnerability_management.md` | Operator IT team (consumer; vendors are PyPA / individual OSS communities) | Medium (CVE-driven risk) |
| 12 | Operating system | Microsoft Windows 11 | Operator IT team policy (out of platform scope) | Operator IT team | Low (operator-managed patching) |
| 13 | Insurance carriers | Cyber liability; Errors & Omissions; aviation / drone-operator liability; general commercial liability | Platform owner + operator's broker | Platform owner + operator | High (contractual risk transfer) |
| 14 | Audit firms (SOC 2 / ISO 27001) | TBD per `compliance/frameworks/independent_security_review_roadmap.md` §2 (SOC 2 Type II + ISO 27001 certification audit rows) | (Not yet engaged) | Platform owner | High (compliance attestation) |
| 15 | Web browser (operator review UI client) | Microsoft Edge; Google Chrome; Mozilla Firefox | Operator IT team policy (out of platform scope) | Operator IT team | Low |

### 2.0.1 Training-data vendors — cross-reference (added 2026-05-23 thirty-fifth follow-up)

Training-data vendors are a 16th implicit supplier category not
enumerated in the 15-category master table above (the master table
covers runtime / infrastructure / hardware / software / professional-
services / corporate-services categories; training-data sources are
a domain-specific surface that sits adjacent to Category 11 Python
runtime dependencies). Per-dataset training-data vendors are
documented in the per-domain real-data adoption ADRs:

- **Substation thermal anomaly**: `docs/adr/ADR-0004-substation-thermal-anomaly-real-data-adoption.md` enumerates six candidate datasets (EPRI; academic publications; per-tenant utility O&M; NIST / IEEE benchmarks; FLIR / Teledyne FLIR vendor imagery; synthetic-augmentation fallback) with per-candidate license posture + BCSI / CEII implications + supplier-relationships §4.1 alignment.
- **Agriculture plant counter**: `docs/adr/ADR-0005-agriculture-plant-counter-real-data-adoption.md` enumerates seven candidate datasets (Agriculture-Vision; TerraSentia derivatives; GWHD CC-BY 4.0; TasselNet family; Plant Phenotyping Datasets; per-tenant operator-collected farmer-confidential UAV imagery; synthetic-augmentation fallback) with per-candidate license posture + CIPSEA implications + supplier-relationships §4.1 alignment.

When a training-data vendor adoption ADR lands its per-dataset
follow-up (i.e., the selection is made and the vendor relationship
becomes commercial / contractual), the operator IT lead onboards the
vendor per §4.1 universal High-risk supplier criteria (SOC 2 Type II
OR ISO/IEC 27001 attestation; NDA per template; sub-processor
disclosure; data residency confirmation). At that point the next
annual review of this framework should consider whether to make
"Training-data sources" an explicit 16th category in the §2 master
table per the §7.4 review-cadence trigger ("a new supplier category
added (15 → 16+)").

### 2.1 Connectivity providers — Category 15 honest annotation

A sixteenth dimension (cellular / satellite connectivity for flight
operations) is recognised but is **operator's choice on a per-flight-
day basis** — the platform consumes whatever connectivity the operator
provides on flight day; there is no platform-internal contract with
T-Mobile / Verizon / Starlink / Iridium. This is documented as
"operator-IT-team scope, flight-ops only" and does not warrant a
dedicated framework section. Inclusion is noted here for
completeness.

### 2.2 Risk-level definitions

- **High**: vendor disruption or breach has a credible path to a
  tenant-affecting data confidentiality, integrity, or availability
  incident; vendor attestations are a customer-questionnaire
  load-bearing artefact (Categories 1, 2, 3, 5, 7, 13, 14).
- **Medium**: vendor disruption or breach affects platform
  operations but has limited direct path to tenant-data exposure;
  vendor attestations support but do not drive customer-
  questionnaire responses (Categories 4, 6, 8, 9, 10, 11).
- **Low**: vendor is the operator-IT-team's underlying infrastructure
  whose risk posture is governed by the operator's IT team's own
  program, not the platform's framework (Categories 12, 15).

### 2.3 Cross-references — the navigation hub posture

This framework is the **navigation hub** for supplier governance.
Per-category vendor lists, verification trails, attestation rows,
and selection criteria live in the per-category inventory documents
named in column 4 of the master table above. A tenant auditor
asking "what's your full vendor list for {category}?" gets pointed
to the appropriate per-category document; this framework's role is
to enumerate the categories themselves + the lifecycle procedure
that governs all categories uniformly.

---

## Section 3 — Newly-documented supplier categories

The three sub-sections below document Categories 8, 9, and 10 from
the Section 2 master table. They have not previously had a dedicated
framework anchor. Each sub-section follows the cloud-service-
governance Section 2 pattern: a vendor table with category + vendor +
country of origin + published security attestations + SDK / access
mechanism + data-flow posture + audit notes.

### 3.1 Drone hardware + SDK (Category 8)

The drone hardware vendor a tenant inspection mission uses controls
both the **data-collection posture** (telemetry, raw imagery,
mission XML formats) AND the **regulatory eligibility** (federal-
utility procurement under the American Security Drone Act of 2023
and the FY25 NDAA Section 1709). The two intersect — a tenant
whose contracting officer is bound by the Federal Acquisition
Regulation 52.240-1 (the ASDA implementation rule, effective
2025-12-22) may be prohibited from accepting imagery collected by
DJI-branded drones.

**Honest framing — NDAA Section 1709 sensitivity for DJI**:

- **DJI is currently NDAA-restricted under the American Security
  Drone Act of 2023** (signed into law as part of the FY24 NDAA,
  with enforcement provisions effective for federal procurement
  2025-12-22) AND under FY25 NDAA Section 1709 (which directed a
  national-security-agency audit; absent a clean audit by
  2025-12-23, the FCC adds DJI to its Covered List). DJI is on
  the U.S. Department of Defense's 1260H list of "Chinese military
  companies".
- DJI drones remain **legal for non-federal commercial use** today
  in the United States; the restriction is federal-procurement-
  specific. Many of the platform's expected tenant base (private
  utility companies; private agriculture operations; private
  midstream gas operators) can still use DJI drones — but a
  federal-customer tenant (e.g., a federal utility under DOE
  programs; a federal agency under EPA OOOOb compliance contracts)
  may not.
- **The platform does NOT handle this on the tenant's behalf.** The
  operator IT team must verify per-tenant whether the tenant's
  contracting posture permits acceptance of DJI-collected imagery.
  This is a contracting-officer determination, not a platform
  determination.

**Vendor table — drone hardware + SDK (Category 8)**:

| Vendor | Models in platform scope | Country of origin | NDAA-compliance status | Published security attestations / certifications | SDK access mechanism | Data flow (default) |
|---|---|---|---|---|---|---|
| **DJI (Shenzhen DJI Sciences and Technologies Ltd.)** | M30T (thermal); M3T (Mavic 3 Thermal); Matrice 350 RTK (with H20T / H30T payloads); Zenmuse XT-S/H thermal payloads (paired with M-series airframes) | China | **NDAA-RESTRICTED** under ASDA 2023 + FY25 NDAA Section 1709 + DoD 1260H list; restricted from federal procurement 2025-12-22 onward. Legal for non-federal commercial use today. | DJI publishes **Local Data Mode** (no internet transmission of flight data) and **AeroScope** (remote-ID broadcast); no SOC 2 / ISO 27001 at the corporate level for the platform sub-services. DJI Government Edition was offered for federal customers but is no longer marketed under the ASDA. | DJI Mobile SDK / DJI Onboard SDK; DJI Terra desktop processing app | Telemetry + raw imagery LOCAL by default in Local Data Mode; cloud upload to DJI Cloud is operator-opt-in |
| **Skydio Inc.** | X10 (enterprise); X10D (defense variant) | United States | **NDAA-COMPLIANT.** X10D is on the **Blue UAS Cleared List** (DIU/DoD). X10 enterprise is NDAA-compliant but not on the Blue UAS list. | Skydio publishes commitment to **Blue UAS / NDAA compliance**; **FedRAMP readiness** has been publicly discussed for Skydio's cloud services (Skydio Cloud) but FedRAMP authorisation status varies by SKU — operator must verify at engagement. IL5 readiness (DoD Impact Level 5) referenced in vendor materials for defense variants. | Skydio Cloud APIs; Skydio Autonomy Engine SDK | Telemetry to Skydio Cloud by default (configurable per-deployment); raw imagery LOCAL or to operator-chosen storage |
| **Autel Robotics (Autel Robotics USA LLC; parent: Autel Intelligent Technology Corp. Ltd., Shenzhen)** | EVO Max 4T (thermal); EVO II Dual 640T V3 | China (parent) / US (US subsidiary) | **AMBIGUOUS — FY25 NDAA Section 1709 also names Autel** alongside DJI; absent a clean security-audit verdict, Autel may also be added to the FCC Covered List. The platform treats Autel under the same NDAA-restricted posture as DJI for federal-procurement-bound tenants. | Limited public attestation list; operator must obtain on request. | Autel SDK (limited public availability vs DJI's broader SDK ecosystem) | Telemetry + raw imagery LOCAL by default; cloud upload opt-in |
| **Parrot SA (Parrot Anafi USA)** | Anafi USA; Anafi USA GOV (now succeeded by Parrot Anafi Ai for some federal SKUs) | France | **NDAA-COMPLIANT** (Anafi USA is an NDAA-compliant variant designed for US federal customers); on the Blue UAS Cleared List for prior variants. | Parrot publishes commitment to **NDAA / Section 848 compliance** and to FIPS-validated cryptography for Anafi USA. | Parrot Ground SDK + Air SDK | Telemetry + raw imagery LOCAL by default; cloud upload opt-in |

**Audit notes — Category 8**:

- The **NDAA-compliance column is the load-bearing column** for
  federal-utility tenants. A per-tenant onboarding step (operator
  IT team) verifies the tenant's contracting-officer determination
  on which vendors are permissible. The verification result goes
  into the per-tenant `compliance/agreements/<tenant>.yaml`.
- The platform consumes drone-side artefacts (telemetry CSVs,
  mission XMLs, raw imagery in JPEG / RAW / TIFF / radiometric-FLIR
  formats) AT INGEST and does not need a vendor SDK to be present
  on the platform's laptop at inference time. The vendor SDK is a
  flight-day artefact on the pilot's tablet / ground station; the
  platform consumes the OUTPUT of that flight-day processing.
- **No per-vendor contract is held by the platform.** Drone hardware
  is acquired by the OPERATOR (the drone fleet owner). The
  platform's supplier-management role on this category is to
  document the NDAA / sanctions sensitivity and to require the
  per-tenant onboarding verification — NOT to vendor-manage a
  contract.

### 3.2 Camera + thermal sensor hardware (Category 9)

The camera + thermal sensor a mission uses controls the
**radiometric extraction posture** of every thermal-domain
inspection (solar / substation / methane). The platform anchors
per-vendor emissivity calibration constants in
`thermography/extract/<domain>/emissivity.py` and per-vendor EXIF
tag conventions in `tnv/ingest_scrub.py`. Firmware updates on the
sensor are vendor-led and operator-managed; the platform does not
flash sensor firmware.

**Vendor table — camera + thermal sensor hardware (Category 9)**:

| Vendor | Models in platform scope | Country of origin | Published security attestations | Radiometric calibration anchor | Firmware update cadence | EXIF tag conventions (drives `tnv/ingest_scrub.py` deny-list) |
|---|---|---|---|---|---|---|
| **Teledyne FLIR LLC (Teledyne Technologies Inc., US)** | FLIR T-865 (handheld radiometric); FLIR Vue series (drone-mounted thermal cores); FLIR Tau series (OEM thermal cores often paired with DJI Zenmuse XT-S/H integrators); FLIR Boson | United States | Teledyne Technologies-level corporate compliance; FLIR product-specific attestations vary; ITAR-controlled for export of higher-resolution thermal cores. | Vendor-published emissivity tables; platform anchors per-target-material constants in `thermography/extract/*/emissivity.py`. | Vendor-led; typically quarterly to annually. Operator-managed. | FLIR-specific maker-note tags carry raw radiometric data; `MakerNote` is in the deny-list per `tnv/ingest_scrub.py` to scrub camera owner fields. |
| **MicaSense (AgEagle Aerial Systems Inc., US)** | RedEdge-MX (5-band multispectral); RedEdge-P (panchromatic + multispectral); Altum-PT (multispectral + thermal) | United States | AgEagle-level corporate compliance; no SOC 2 / ISO 27001 product-specific attestation. | Per-band radiometric calibration via panel-reflectance method; platform consumes the post-calibration data in the agriculture pipeline. | Operator-managed; firmware updates via vendor utility. | EXIF `Camera Owner Name` / `Body Serial Number` populated by some operator workflows; both in the platform's deny-list. |
| **Sentera Inc.** | Sentera Double 4K (4K RGB + multispectral); Sentera 6X | United States | No publicly-listed SOC 2 / ISO 27001 product attestations; corporate-level compliance only. | Per-band calibration via vendor utility. | Operator-managed. | EXIF `Author` / `Copyright` populated by some integrations; both in the platform's deny-list. |
| **DJI thermal payloads (Zenmuse XT-S / XT-H / H20T / H30T)** | XT-S (high-resolution); H20T (multi-sensor with thermal); H30T (current-gen multi-sensor with thermal) | China (paired with DJI airframes — see Category 8 NDAA note) | Same as Category 8 DJI row — NDAA-restricted federal-procurement posture; commercial use legal today; no SOC 2 / ISO 27001 product attestation. | Vendor-published emissivity table; platform anchors per-target-material constants. | Vendor-led firmware via DJI Pilot / DJI Terra; operator-managed. | DJI-specific maker-note tags; `MakerNote` in deny-list. |
| **Workswell s.r.o. (Czech Republic)** | Workswell GIS-320 (gas imaging thermal — methane / VOC detection); WIRIS Pro (radiometric thermal) | Czech Republic / EU | EU GDPR alignment at corporate level; no SOC 2 / ISO 27001 product-specific attestation. | Workswell GIS-specific OGI sensitivity calibration; platform anchors the methane-domain detection sensitivity in `ml/inference/oil_gas/methane/config.py` (the EPA OOOOb 100 kg/hr super-emitter threshold is regulator-anchored, NOT vendor-anchored — the vendor sensitivity floor is a separate calibration constant). | Vendor-led firmware. | Workswell-specific maker-note tags. |

**Audit notes — Category 9**:

- Sensor hardware is acquired by the OPERATOR. Vendor relationships
  are operator-IT-team scope; the platform's supplier-management
  role on this category is to document the radiometric calibration
  anchor + EXIF deny-list dependency, NOT to vendor-manage a
  contract.
- **No new audit-log event types** are required for this category;
  sensor-related events flow through the existing
  `ingest.exif_scrubbed` event when the EXIF deny-list strips a
  vendor-populated owner / serial field.
- ITAR considerations apply to higher-resolution FLIR thermal
  cores (per US Department of State export control); operator IT
  team must verify per-deployment that the sensor model meets the
  export-control posture required for the tenant's jurisdiction.
  Out of platform scope but documented as a sensitivity flag.

### 3.3 Photogrammetry / processing software (Category 10)

Photogrammetry / processing software vendors generate the
orthomosaics, digital surface models (DSMs), and point clouds that
the platform's geospatial pipeline consumes. Some are fully local
desktop apps (operator's laptop only); others require cloud upload
(per-tenant DPA implications cross-reference cloud-service
governance).

**Honest framing — OFAC sanctions sensitivity for Agisoft**:

- **Agisoft LLC is Russian-incorporated** (St. Petersburg, Russia).
  Agisoft Metashape is a desktop photogrammetry application widely
  used in academic + commercial photogrammetry workflows.
- **OFAC sanctions posture (as of 2026-05-23 web research)**: Agisoft
  is **NOT directly named on the OFAC SDN list** at the time of
  this framework authoring. However:
  - SWIFT-ban-era restrictions (post-2022 Russia sanctions) made
    license activation problematic for some periods.
  - US government and federal-contractor purchasers have reported
    being unable to procure Agisoft licenses under their
    procurement programs (operator must verify per-deployment).
  - Tenants subject to OFAC sanctions screening (federal-utility
    tenants; DOE-program tenants; financial-services-adjacent
    tenants) **should consult counsel** before approving Agisoft
    as a per-tenant processing-software supplier.
- **The platform does NOT interpret OFAC exposure on a tenant's
  behalf.** Per the platform's hard-rule "no legal advice" posture,
  the operator IT team + tenant counsel determine sanctions
  eligibility. The framework documents the sensitivity flag
  transparently; the determination is contracting-officer scope.

**Vendor table — photogrammetry / processing software (Category 10)**:

| Vendor | Software | Country of incorporation | License model | Data residency | Per-tenant DPA implications | Sensitivity flags |
|---|---|---|---|---|---|---|
| **Pix4D SA** | Pix4Dmapper (desktop); Pix4Dcloud (cloud) | Switzerland | Per-seat commercial license (desktop); subscription (cloud) | Pix4Dmapper: fully local (operator's laptop). Pix4Dcloud: vendor-hosted (EU regions available). | Pix4Dcloud variant requires per-tenant DPA acknowledgment per Category 1 cloud sub-service treatment (cross-reference `cloud_service_governance.md` §5 vendor risk-assessment criteria). Pix4Dmapper desktop: no DPA implication. | None known. |
| **DJI (DJI Terra)** | DJI Terra (desktop processing app) | China | Per-seat commercial license | Desktop / fully local. | Tied to DJI airframe / payload procurement; NDAA Section 1709 sensitivity inherits from Category 8 DJI row for federal-utility tenants. | Same NDAA / DoD 1260H posture as Category 8 DJI. |
| **Agisoft LLC** | Agisoft Metashape Professional (desktop); Agisoft Metashape Standard (desktop) | **Russia (St. Petersburg)** | Per-seat commercial license (perpetual + annual maintenance) | Fully local desktop. | **OFAC sanctions sensitivity** for US federal-contractor tenants. Operator IT team + tenant counsel must verify before approval. | **Russia incorporation + OFAC-screening sensitivity for federal-utility / federal-program tenants.** |
| **OpenDroneMap (OSS community)** | OpenDroneMap (ODM); WebODM (web UI); NodeODM (compute backend) | OSS community (US-based maintainer organisation; OpenDroneMap LLC) | Apache 2.0 open source | Fully local (or operator-hosted server). | None — OSS. | None known (OSS supply-chain risk: pinned dependency review per Category 11 / SCA tooling per Category 4). |
| **Bentley Systems Inc. (Bentley ContextCapture / iTwin Capture Modeler)** | Bentley iTwin Capture Modeler (the current-generation rename of ContextCapture); cloud variant | United States | Per-seat commercial license; cloud variant via subscription | Desktop / fully local for the on-premises product; cloud variant via Bentley's hosted infrastructure. | Cloud variant: per-tenant DPA acknowledgment per Category 1 treatment. Desktop: no DPA implication. | None known. |

**Audit notes — Category 10**:

- Photogrammetry software is acquired by the OPERATOR or the
  OPERATOR IT TEAM (when cloud variants implicate per-tenant DPA
  scope). Vendor relationships are operator scope; the platform's
  supplier-management role is to document the data-residency
  posture + DPA implications + sanctions sensitivity, NOT to
  vendor-manage a contract.
- **Cross-reference: when the cloud variant is in use** (Pix4Dcloud
  or Bentley iTwin Capture Modeler cloud), the vendor moves into
  Category 1 (cloud sub-services) treatment AND triggers the
  cloud-service governance §4 per-tenant opt-in procedure.
- The OpenDroneMap row's supply-chain risk is the OSS-community-
  dependency risk pattern — pinned dependency review is governed
  by Category 4 (SCA) + Category 11 (Python runtime deps),
  applied to whatever Python or compiled dependencies ODM pulls in
  on the operator's laptop.

---

## Section 4 — Supplier lifecycle

This section is the per-supplier procedure that governs every
category from Section 2. Each sub-section is one phase of the
lifecycle; per-category specifics are cross-referenced (not
duplicated).

### 4.1 Onboarding

The seven-step onboarding procedure for any new supplier:

1. **Identify need + supplier candidate.** A team member (operator,
   reviewer, IT lead, sales engineering, or platform owner)
   identifies a need that a new supplier would address. The
   candidate is documented with: vendor name, vendor jurisdiction,
   service category (one of the fifteen from Section 2), proposed
   data scope (what platform data, if any, the vendor will see),
   proposed contract holder (per the Section 2 master table column
   5).

2. **Risk classification per Section 2.2 (High / Medium / Low).**
   The category-default risk level from Section 2 is the starting
   point; per-deployment risk MAY be HIGHER (e.g., a Category 4
   SCA tool deployed with vendor-cloud-side aggregation of source
   code metadata is HIGH, not Medium). The classification is the
   risk-level entry in the supplier register row.

3. **Per-category onboarding criteria.** Cross-reference the
   per-category inventory document for the criteria specific to
   that category:
   - Category 1 (cloud sub-services): per `cloud_service_governance.md`
     §5 six-criterion vendor risk assessment.
   - Category 2 (secrets managers): per `access_control_policy.md`
     §3.6.1 — attestations on the six-vendor table.
   - Category 3 (PAM tools): per `access_control_policy.md` §6.5.4
     — attestations on the seven-vendor table.
   - Category 4 (SCA): per `vulnerability_management.md` §2.
   - Category 5 (monitoring / SIEM): per `monitoring_activities.md`
     §4 — attestations on the seven-vendor table.
   - Category 6 (cloud storage egress): per
     `data_leakage_prevention.md` §2 channel 4 row.
   - Category 7 (pen-test / code review): per
     `independent_security_review_roadmap.md` §4 six criteria.
   - Categories 8 / 9 / 10: per this framework's Section 3
     vendor tables.
   - Category 11 (Python deps): per `vulnerability_management.md`
     §3 + the per-PR `reviewer` agent review for new dep additions.
   - Categories 12 / 15: operator IT team policy.
   - Category 13 (insurance): platform owner + broker.
   - Category 14 (audit firms): per
     `independent_security_review_roadmap.md` §2 (SOC 2 + ISO
     27001 rows).

   **For High-risk suppliers (default for Categories 1, 2, 3, 5,
   7, 13, 14) the following universal criteria apply across all
   categories**:
   - **SOC 2 Type II OR ISO/IEC 27001 (2013 or 2022) attestation
     within 12 months of issuance.**
   - **Data residency confirmation matching the strictest tenant's
     domicile** (e.g., for an EU tenant, vendor must offer EU
     region; for a federal-utility tenant, US-only region).
   - **Sub-processor disclosure**: vendor publishes a sub-processor
     list and commits in writing to notify ≥30 days before any
     change.
   - **Contract terms**: DPA / BAA / equivalent on file; **mutual
     NDA executed from
     `compliance/agreements/non_disclosure_agreement_template.md`
     (v1.0, 2026-05-23) per Section 2 recital 1 (sub-processor
     onboarding engagement form) — required for any High-risk
     supplier touching Confidential Information as defined in NDA
     Section 3, with NDA reference ID `NDA-YYYY-MM-DD-<seq>`
     recorded in the supplier register row (added 2026-05-23
     twenty-fourth follow-up)**; insurance minimum (per Category 7
     selection criterion 4 / Category 13 per platform owner's
     cyber liability minimum); breach notification commitment
     matching the strictest state-law clock per
     `compliance/jurisdictions/us_state_breach_notification_matrix.md`
     (NDA Section 5 obligation 6 72-hour clock aligns).

4. **Per-tenant approval where applicable.** For Categories where
   per-tenant approval is required (1, 5, 6 with cloud sub-service
   semantics, 10 cloud variants), the operator follows the
   per-category opt-in / approval procedure:
   - Category 1: per `cloud_service_governance.md` §4.1 (enablement)
     — per-tenant opt-in form counter-signed.
   - Category 5: per `monitoring_activities.md` §3 (operator-side
     ingestion procedure) — tenant scoping configured in the
     chosen backend.
   - Category 6 + Category 10 cloud variants: per DPA §10 / §11
     per-tenant fill-in.

5. **Add to `compliance/audit/supplier_register.md`.** The register
   is the system of record for active suppliers (Section 5). A new
   row is added with: vendor name, category, risk level, contract
   start date, attestation expiry, last review date, next review
   due (12 months from add date), opt-in status (per-tenant where
   applicable), notes.

6. **First quarterly review scheduled.** The supplier's first
   quarterly review enters the operator IT team's calendar at the
   appropriate cadence (per Section 4.2).

7. **Audit-log integration.** For Category 1 suppliers, the
   `cloud_service.enabled` event fires per `cloud_service_governance.md`
   §4.1 step 4. For other categories, **no per-onboarding audit
   event is required** — the existing 21 `KNOWN_EVENT_TYPES`
   members suffice (cross-reference Section 7.3 honest scope).

### 4.2 Ongoing review

Three review surfaces:

1. **Quarterly per-category review.** A category lead conducts a
   quarterly review of all active suppliers in their category:
   - Category 1 / 2 / 3 / 5 / 6: operator IT lead.
   - Category 4: `reviewer` agent + operator (SCA scan output is
     the artefact).
   - Category 7 / 14: platform owner.
   - Category 8 / 9 / 10: operator (with operator IT lead for the
     cloud-variant subset of Category 10).
   - Category 11: `reviewer` agent + operator (the pip-audit weekly
     scan is the primary cadence; the quarterly review is the
     roll-up).
   - Category 13: platform owner + operator's broker.

   The quarterly review verifies the supplier register row is
   current (attestation dates, opt-in status, notes).

2. **Annual attestation refresh.** Verify each High-risk vendor's
   published compliance attestations are within 12 months of
   issuance. Flag any expirations within the next 60 days. The
   `compliance/audit/cloud_service_vendor_attestations.md` row for
   Category 1 vendors is updated; equivalent rows in the
   per-category inventory documents are updated for Categories 2 /
   3 / 5.

3. **Vendor breach monitoring.** Two paths feed vendor-breach
   intelligence:
   - **Threat-intel runbook §4 (vendor security bulletins)**:
     `compliance/runbooks/threat_intelligence_consumption.md`
     escalation matrix routes vendor bulletins affecting any
     active supplier to the IR runbook (§C.6 for credential-level
     impact; §E.5 for vendor SDK / dependency impact). The TI
     runbook is the structured feed-ingestion surface.
   - **Sub-processor change monitoring**: a vendor's published
     sub-processor list change (Section 4.1 onboarding criterion 3)
     triggers a re-review. The vendor's notification (≥30 days
     before change) is the trigger; the operator IT team checks
     whether the new sub-processor changes the tenant-data flow
     posture and updates the supplier register row.

   When a vendor breach is severe enough to disable the supplier,
   the platform routes to Section 4.3 (decommissioning).

**Cross-reference (added 2026-05-23 twenty-sixth follow-up):**
Quarterly per-category review activities (supplier register
refresh; annual attestation refresh with 90-day expiry flag;
sub-processor list refresh per active tenant; vendor breach
monitoring summary) are consolidated at
`compliance/runbooks/quarterly_self_assessment.md` §3.2 alongside
the seven other quarterly cadences scattered across the framework +
runbook corpus. The substance of the supplier-review activities
remains anchored in this §4.2; the quarterly self-assessment
runbook is the unifying schedule.

### 4.3 Decommissioning

The six-step decommissioning procedure for any supplier exit:

1. **Trigger.** One of:
   - Contract termination (vendor-side or operator-side).
   - Attestation expiry without renewal (the operator cannot
     counter-sign new per-tenant opt-ins citing an expired
     attestation; if the vendor does not renew, the supplier
     becomes ineligible).
   - Vendor breach severe enough to disable (per Section 4.2 vendor
     breach monitoring + IR runbook §C.6 / §E.5 verdict).
   - Tenant request (a tenant requests removal of a sub-processor
     touching their data).

2. **Data export per vendor's documented procedure.** Per category:
   - Category 1: per `cloud_service_governance.md` §4.2 step 3
     (vendor data export — W&B project export; MLflow registry
     export).
   - Categories 2 / 3 / 5 / 6: per the vendor's documented export
     workflow (vendor-side admin console).
   - Categories 8 / 9 / 10: data export is N/A for hardware /
     local desktop software (the operator's local archive is the
     system of record).

3. **Vendor deletion confirmation** (the destruction-certificate-
   template companion). For categories where tenant data flowed to
   the vendor (Categories 1, 5, 6, 10-cloud-variants), the operator
   requests written deletion attestation from the vendor; the
   attestation reference goes into the `data.destroyed` and / or
   `cloud_service.disabled` audit events. Cross-reference
   `compliance/agreements/destruction_certificate_template.md` for
   the certificate format when the vendor-side data export becomes
   part of the destruction-certificate evidence chain at end-of-
   tenancy.

4. **Credential revocation per access-control policy §5.3.** The
   operator IT team revokes vendor API keys, SDK tokens, SSO
   credentials, and PAM-broker-managed access from the supplier.
   Per `access_control_policy.md` §5.3 revocation paths.

5. **Audit event.**
   - Category 1: `cloud_service.disabled` per `cloud_service_governance.md`
     §4.2 step 5.
   - Other categories: no dedicated audit event is required by the
     existing 21 `KNOWN_EVENT_TYPES`. The decommissioning is
     recorded in the supplier register (Section 5) and, for
     Categories 4 / 7 / 14 where the supplier's findings have
     been remediated, the `external_review.finding_remediated`
     event captures the relevant evidence.

6. **Update supplier register.** The supplier's row in
   `compliance/audit/supplier_register.md` is updated:
   `status: terminated`; `terminated_date: <YYYY-MM-DD>`;
   `vendor_deletion_attestation_reference: <ref>` where applicable.
   The row is preserved in the register for the regulator-audit-
   trail floor (life-of-platform); it is moved to a "Terminated"
   section if the register format requires it but never deleted
   outright.

---

## Section 5 — Supplier register

The platform maintains a single supplier register at
`compliance/audit/supplier_register.md` (NEW per this framework).
The register lists every active supplier with:

| Field | Description |
|---|---|
| `name` | Vendor name as it appears in the vendor's published trust portal. |
| `category` | One of the 15 categories from Section 2. |
| `risk_level` | High / Medium / Low per Section 2.2. |
| `contract_start_date` | The contract effective date (where applicable; N/A for OSS-community / operator-IT-team-policy categories). |
| `attestation_expiry` | The earliest expiry across the vendor's High-risk-relevant attestations (SOC 2 Type II, ISO 27001, FedRAMP, HIPAA). Used for the 60-day expiry alert per Section 4.2. |
| `last_review_date` | The last quarterly review (per Section 4.2). |
| `next_review_due` | 12 months from `contract_start_date` OR 3 months from `last_review_date` (whichever is sooner). |
| `opt_in_status` | For Categories 1 / 5 / 6 / 10-cloud: per-tenant status (`enabled` / `disabled` / `pending` per the per-tenant opt-in form). For other categories: N/A. |
| `notes` | Free-form: known sensitivity flags (NDAA / OFAC); known issues / waivers (from per-category inventory documents); cross-references. |

**Honest scope** — the supplier register IS the **sub-processor
list** that customers will ask for under DPA §6 (sub-processors)
and §10 (cloud sub-services). The operator IT team maintains it;
the platform's commitment is to document the format and the
per-category review cadence. Section 6 documents how the
customer-facing list is derived from this register.

---

## Section 6 — Customer-facing sub-processor list

A sub-processor list is a customer-facing artefact derived from
the supplier register (Section 5), filtered to vendors that touch
tenant data. The derivation procedure:

1. **Filter the supplier register** to vendors where per-tenant
   opt-in is `enabled` for the customer's tenant (Categories 1 /
   5 / 6 / 10-cloud) OR where the category default brings the
   vendor into the tenant-data flow (Categories 2 / 3 / 5 / 13 if
   the vendor handles tenant-relevant credentials or insurance
   coverage). The filter is operator-IT-team-applied per tenant.

2. **Exclude vendors not touching tenant data** — e.g., a
   monitoring tool that ingests only operator-side metadata (the
   `audit_log.exported_masked` event after operator-internal log
   processing); a SCA tool whose scope is the platform's
   `requirements.txt` and not the tenant's data. The exclusion is
   documented in the per-tenant sub-processor list with a
   rationale row.

3. **Deliver to customer** via the channel documented in DPA §10
   (typically: customer portal upload OR email-with-DPA-attachment).
   The delivery is itself a deliverable egress under the DLP
   framework (`compliance/frameworks/data_leakage_prevention.md`)
   and emits a `deliverable.egressed` event.

4. **Update on every cloud-service-governance §4 opt-in or disable
   event.** When a per-tenant `cloud_service.enabled` or
   `cloud_service.disabled` event fires (Category 1), the
   sub-processor list for that tenant is refreshed and delivered
   per step 3.

A sub-processor list template lives at
`compliance/agreements/sub_processor_list_template.md` (NEW per
this framework). The template is a per-tenant fill-in form:
header (tenant + DPA reference + list version + last updated);
per-sub-processor row (name + category + scope + jurisdiction +
attestation summary); counter-signature lines (tenant authorises
continued use; expires per DPA terms).

---

## Section 7 — Honest scope statement + document control

### 7.1 What "Implemented (basic)" means for this control cluster

| Dimension | Basic (this framework) | Advanced (not implemented) |
|---|---|---|
| Supplier categorisation | Unified 15-category Section 2 master table | Continuously-updated TPRM platform with auto-discovery |
| Per-category vendor lists | Cross-reference to existing per-category inventories | Centralised vendor database with single source of truth |
| Lifecycle procedure | Documented onboarding / review / decommissioning (Section 4) | Workflow-automated TPRM platform (Vanta / Drata / SecureFrame / OneTrust) |
| Supplier register | Documented format + manual maintenance | Automated register with vendor-attestation expiry alerts |
| Sub-processor list | Per-tenant fill-in template + manual derivation | Automated per-tenant filtering with self-service tenant portal |
| Attestation expiry tracking | Quarterly per-category review + 60-day flag | Automated continuous monitoring with alert-on-expiry |
| Sub-processor change monitoring | Vendor's notification triggers re-review | Automated detection via vendor RSS / API |
| Audit-log integration | Existing 21 `KNOWN_EVENT_TYPES` cover the lifecycle (`cloud_service.enabled` / `cloud_service.disabled` / `data.destroyed` / `data.destruction_certificate_issued` / `external_review.finding_remediated` / `dependency.cve_found` / `change.merged`) | New per-supplier-action audit events |

**Honest scope sentence**: the platform's role is **documentation +
cross-reference**; the operator IT team is the **contract-holder**
for most categories; **no automated TPRM platform is on the
roadmap**. The "basic" verdict reflects exactly the platform's
posture: a unified framework + register format + lifecycle
procedure + cross-references to the per-category inventory
documents — NOT an automated supplier-management surface.

### 7.2 What is NOT closed by this framework

- **A platform-internal contract management system.** The
  per-supplier contract is held by the operator IT team / operator /
  platform owner per Section 2 column 5; the platform does not
  store the contracts themselves.
- **Automated sub-processor change detection.** The framework
  relies on vendor-side notification (per onboarding criterion 3);
  the platform does not poll vendor sub-processor lists.
- **Automated NDAA / OFAC screening.** The Section 3 sensitivity
  flags (DJI NDAA-restricted; Agisoft Russia-incorporated /
  OFAC-screening) are honestly documented; the per-tenant
  determination is operator IT team + tenant counsel scope.
- **Insurance carrier registry.** Category 13 is recognised as a
  category but the platform does not maintain the per-policy
  details (cyber liability limits, E&O coverage, aviation
  liability) — those are held by the platform owner's broker.

### 7.3 No new audit-log event types

This framework's hard scope constraint is **no new audit-log event
types**. The existing 21 `KNOWN_EVENT_TYPES` cover the supplier
lifecycle:

| Lifecycle phase | Existing audit event(s) |
|---|---|
| Cloud sub-service per-tenant onboarding | `cloud_service.enabled` (event #16) |
| Cloud sub-service per-tenant decommissioning | `cloud_service.disabled` (event #17) |
| Vendor breach surfaced via dependency CVE | `dependency.cve_found` (event #19) |
| Vendor pen-test / code-review finding remediation | `external_review.finding_remediated` (event #18) |
| Vendor sub-processor data deletion | `data.destroyed` (event #14) + `data.destruction_certificate_issued` (event #15) |
| Supplier-related code or config change | `change.merged` (event #21) |
| Sensor / drone-side EXIF scrub (per-vendor maker-note coverage) | `ingest.exif_scrubbed` (event #12) |
| Deliverable egress to a vendor (e.g., cloud sub-service upload) | `deliverable.egressed` (event #20) |

The framework documents the lifecycle in terms of these existing
events; no new event is registered.

### 7.4 Version

- **Current version**: v1.0
- **Last reviewed**: 2026-05-23
- **Next scheduled review**: 2027-05-23 (annual minimum); earlier
  on any of: a new supplier category added (15 → 16+), a new
  vendor added to any per-category inventory, an attestation
  expiry within 60 days, a vendor breach affecting any active
  supplier, a new tenant requesting supplier-list amendments per
  DPA.

### 7.5 Change log

| Version | Date | Author | Summary |
|---|---|---|---|
| v1.0 | 2026-05-23 | `compliance` agent | Initial authored framework. Closes ISO/IEC 27001:2022 A.5.19 + A.5.20 + A.5.21 + A.5.22 (and the 2013 predecessors A.15.1.1 / A.15.1.2 / A.15.1.3 / A.15.2.1 / A.15.2.2) from **Partial** to **Implemented (basic)**. Seven sections: purpose & scope (honest-opening platform-role-is-documentation statement); 15-category master table (Section 2 navigation hub cross-referencing per-category inventory documents); three newly-documented categories (drone hardware + SDK / camera + thermal sensor hardware / photogrammetry software — Section 3 sub-sections with vendor tables); supplier lifecycle (Section 4 onboarding / ongoing review / decommissioning); supplier register format (Section 5); customer-facing sub-processor list derivation (Section 6); honest scope statement (Section 7). NDAA Section 1709 sensitivity flagged for DJI + Autel (federal-procurement-restricted as of 2025-12-22); OFAC-screening sensitivity flagged for Agisoft Metashape (Russian-incorporated). Companion artefacts: `compliance/audit/supplier_register.md` (NEW); `compliance/agreements/sub_processor_list_template.md` (NEW). No new audit-log event types — the existing 21 `KNOWN_EVENT_TYPES` cover the lifecycle via `cloud_service.enabled` / `cloud_service.disabled` / `dependency.cve_found` / `external_review.finding_remediated` / `data.destroyed` / `change.merged` / `deliverable.egressed`. |

### 7.6 Approval log

| Role | Name | Date | Signature |
|---|---|---|---|
| Operator IT lead | `<TODO: assign>` | | |
| Compliance lead | `<TODO: assign>` | | |
| Platform owner | `<TODO: assign>` | | |

---

## Cross-references

- `compliance/frameworks/cloud_service_governance.md` — Category 1
  (cloud sub-services); §2 vendor inventory; §4 enablement /
  disablement procedure; §5 vendor risk assessment criteria.
- `compliance/audit/cloud_service_vendor_attestations.md` —
  Category 1 vendor attestation registry.
- `compliance/frameworks/access_control_policy.md` §3.6 — Category
  2 (secrets managers — six-vendor inventory); §6.5 — Category 3
  (PAM tooling — seven-vendor inventory).
- `compliance/frameworks/vulnerability_management.md` §2 —
  Category 4 (SCA tools — five-vendor inventory); §3 — Category 11
  cadence.
- `compliance/frameworks/monitoring_activities.md` §4 — Category 5
  (monitoring backends — seven-vendor inventory).
- `compliance/frameworks/data_leakage_prevention.md` §2 channel 4 —
  Category 6 (cloud storage egress).
- `compliance/frameworks/independent_security_review_roadmap.md`
  §2 + §4 — Category 7 (pen-test / code review) + Category 14
  (audit firms).
- `compliance/agreements/data_processing_addendum_template.md` §10
  (cloud sub-services) + §11 (DLP egress) — per-tenant fill-in
  surfaces governing Categories 1 / 6.
- `compliance/runbooks/threat_intelligence_consumption.md` §4 —
  vendor-breach trigger (Section 4.2 vendor-breach-monitoring
  step).
- `compliance/runbooks/incident_response.md` §C.6 (credential
  compromise) + §E.5 (vendor SDK breakage) — IR routing for
  vendor breaches.
- `compliance/audit/supplier_register.md` (NEW) — the active
  supplier register.
- `compliance/agreements/sub_processor_list_template.md` (NEW) —
  per-tenant sub-processor list template.
- `requirements.txt` — Category 11 (Python runtime dependencies).
- `compliance/frameworks/iso_27001_control_map.md` — the ISO
  control map; Section 1 A.15 family (2013) and Section 2.4
  A.5.19-A.5.22 (2022) carry the verdict transitions anchored to
  this framework.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
  twenty-second follow-up — parent audit document recording this
  deliverable.
