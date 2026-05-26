# Solar Per-Tenant Onboarding Playbook — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-06-25 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead; per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Compliance agent | `compliance` (Anthropic Claude Code agent persona) |
| Authoring trigger | ADR-0025 §"Reallocated capacity targets" Priority 3 (solar Cand 6 per-tenant onboarding). Second compliance-framework-layer commit post-strategic-pivot; companion to the NERC CIP customer playbook (`nerc_cip_customer_playbook.md`; Priority 2 / ADR-0027). Together the two cover the IN-FOCUS domain pair's customer-onboarding surface. |
| Companion artefacts | `compliance/frameworks/nerc_cip_customer_playbook.md` (substation analog; ADR-0027 — many sections cross-reference each other); `compliance/frameworks/intellectual_property.md` §4.2 (training-data IP rows; per-corpus); `compliance/frameworks/supplier_relationships.md` §4.1 (operator IT lead onboarding); `compliance/frameworks/data_leakage_prevention.md` §2 (egress channels); `compliance/agreements/data_processing_addendum_template.md` (per-tenant DPA template); `compliance/runbooks/incident_response.md` (incident reporting); `compliance/questionnaires/caiq_v4_response_template.md` (CAIQ STA domain); `compliance/jurisdictions/us_federal.md` (Part 107 + Section 7708 applicability); `docs/adr/ADR-0001-solar-irsad-real-data-adoption.md` (Stage 1 IRSAD adoption); `docs/adr/ADR-0012-solar-real-data-adoption.md` (Stage 2 framework + Cand 5 per-tenant path); `docs/adr/ADR-0021-solar-hotspot-stage-2-selection.md` (retrospective honest-negative; preserves the diagnostic for future comparison); `docs/adr/ADR-0025-platform-focus-solar-substation.md` (strategic pivot landing this playbook); `docs/adr/ADR-0028-solar-per-tenant-onboarding-playbook.md` (this playbook's adoption ADR). |
| Review cadence | Annual minimum; sooner on any of: IEC TS 62446-3 version bump; ASTM E2848 revision; platform control-surface change affecting solar deliverable routing (`tnv/detect.py` publishability gate); new utility-scale solar tenant raising novel question; right-to-audit exercise. |
| Standards referenced | IEC TS 62446-3:2017 (thermography for PV inspection); IEC TS 63019 (information model for PV inspection — relevant where O&M reporting requires structured data exchange); ASTM E2848-13 (performance test for PV power plants — basis for production-loss attribution); IEEE 1547 (interconnection — informational; utility-side concern); NEC 690 (NFPA 70 Article 690 — operator's concern; not platform); EN 50380 (datasheet + nameplate information); FAA Part 107 (sUAS operations — same as substation playbook); American Security Drone Act of 2023 / NDAA Section 1709 (drone hardware sourcing — cross-reference to `compliance/frameworks/supplier_relationships.md`). |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before any specific deployment relies on this playbook
in a customer-facing attestation. Most solar inspections are CONTRACTUAL
rather than REGULATORY in their compliance surface — the platform
SUPPORTS the asset owner's contractual obligations (to lender / insurer
/ module manufacturer / PPA off-taker) but DOES NOT itself hold those
contracts.**

**Honest opening — solar compliance is mostly commercial-confidential
rather than critical-infrastructure-classified.**

Unlike substation imagery (NERC CIP-applicable per ADR-0013 + NERC CIP
customer playbook), solar farm imagery typically carries:

- **No NERC CIP applicability** for the typical sub-100MW commercial /
  utility-scale solar farm interconnected at distribution voltage (most
  common case).
- **NERC CIP applicability** for very-large utility-scale solar farms
  (>100MW transmission-connected) classified as Medium-Impact BES
  Cyber Systems under CIP-002-5.1a. **In that case, switch to the NERC
  CIP customer playbook AS WELL** — both playbooks apply.
- **Significant commercial-confidential surface**: production data tied
  to PPA economics; module-level defect data tied to warranty claims;
  site-level layouts tied to physical security.

This playbook DEFAULTS to the commercial-confidential framing; the
NERC CIP overlay is invoked explicitly per Section 1.3 when applicable.

---

## 1. Scope + applicability

### 1.1 What this playbook covers

- Drone-collected solar farm imagery (visual + thermal_radiometric)
  per `thermography/extract/solar/` + the solar `hotspot_unet`
  candidate at `ml/inference/solar/thermal/_version.py`.
- Mission plans authored against solar arrays via
  `flight_ops/targets/solar_array.py` (Mission planner landed
  2026-06-22 per ADR-0026 §"Forward work").
- Detection records produced by `ml/inference/solar/thermal/` heads
  (`hotspot_unet-0.2.0-candidate` IRSAD-trained per ADR-0001;
  `0.3.0a-diagnostic` retained per ADR-0021's honest-negative
  pattern).
- Customer deliverables routed through `tnv/detect.py`.
- Audit logs covering the lifecycle.

### 1.2 What this playbook does NOT cover

- Substation inspection (`ml/inference/substation/*` +
  `tnv/substation.py`). Use the NERC CIP customer playbook for that
  domain.
- Methane + agriculture work — both in stewardship mode per ADR-0025.
- Non-imagery solar data (production SCADA, weather sensors, etc.) —
  out of scope.

### 1.3 NERC CIP overlay (rare but possible)

If the in-scope solar farm IS NERC CIP-applicable (Medium-Impact BES
or higher per CIP-002-5.1a — typically transmission-connected
utility-scale farms >100MW), the NERC CIP customer playbook applies
IN ADDITION to this one. The operator IT lead's onboarding checklist
covers both:

1. This playbook's Sections 2-11 for commercial-confidential aspects.
2. NERC CIP playbook's Sections 2-11 for BES-categorized aspects.

Where the two playbooks differ on a specific control, **the stricter
applies** (e.g., NERC CIP's 1-hour BCSI incident notification overrides
this playbook's 24-hour commercial-confidential default).

### 1.4 Tenant-side prerequisites

Before a solar-asset owner / operator engages the platform:

1. Identify the asset owner of record (entity that holds title to the
   farm).
2. Identify the O&M contractor of record (if separate from the owner).
3. Identify any third parties with contractual interest in inspection
   results: project finance lender (covenant review); insurance
   carrier (production warranty); module manufacturer (warranty claim
   processor); PPA off-taker (typically the local utility).
4. Determine the inspection's primary deliverable purpose: O&M
   punchlist / lender covenant compliance / insurance attestation /
   warranty claim packaging / pre-acquisition due diligence.
5. Authorize the operator IT lead to upload mission specifications.

The platform refuses to process mission specifications where the asset
owner of record is not declared (defensive: per-tenant tenant_id
field validated at multiple control surfaces).

---

## 2. Classification model

Solar imagery + detection records carry a 3-tier confidentiality
classification (vs the substation 4-tier model with BCSI/CEII overlay):

| Classification | Origin | Platform handling | Customer-deliverable? |
|---|---|---|---|
| `public` | Asset owner explicitly approves non-confidential treatment (e.g. press releases, marketing imagery, public-disclosure regulatory filings) | Standard handling | YES |
| `commercial_confidential` | Default for all asset-owner-generated inspection imagery + detection records | Restricted to asset owner + designated O&M / lender / insurer / warranty-processor recipients per DPA; encryption at rest enforced; egress logging amplified | YES (within DPA recipient list) |
| `unknown` | Default state when asset owner has not yet declared | Platform processes for testing but refuses customer delivery; surfaces operator-readable error pointing to this playbook §1.4 | NO |

**Where the classification flows** (solar-specific):

```
SolarArrayMissionSpec ← operator declares tenant_id + site_id
       ↓
(operator flies mission via flight_ops/adapters/<vendor>)
       ↓
SolarThermalExtraction.provenance["tenant_id"]   ← captures into extraction
       ↓
SolarDetection.tenant_id   ← propagates through inference
       ↓
tnv/detect.py publishability gate   ← refuses scaffold-stage + tenant-id-empty
```

The classification field itself is currently IMPLICIT for solar (vs
substation's explicit `nerc_cip_classification`). The 3-tier model
above is the OPERATOR INTENT recorded in the DPA addendum (§5); the
platform does NOT carry an explicit `confidentiality_classification`
field on `SolarDetection` at v1.0. **Future refinement** (named in §11):
add `confidentiality_classification` field for symmetry with substation.

---

## 3. Customer onboarding flow

Ten steps from asset-owner / operator inquiry to first customer-
deliverable inspection. Cadence is typically faster than the substation
NERC CIP flow (4-6 weeks vs 4-8 weeks) because the regulatory surface
is lighter.

| # | Step | Owner | Reference |
|---|---|---|---|
| 1 | Asset owner / operator expresses interest in solar drone inspection | Customer procurement | — |
| 2 | Platform sends NDA + this playbook + CAIQ response | Operator IT lead | `compliance/agreements/mutual_nda_template.md` + `compliance/questionnaires/caiq_v4_response_template.md` |
| 3 | Customer's security team reviews + sends standard questionnaire (often less formal than utility NERC CIP) | Customer security | Section 4 below |
| 4 | Platform responds to questionnaire from canonical answer set | Operator IT lead + compliance agent | Section 4 below |
| 5 | Customer's contracts team identifies in-scope sites + any third-party-contractual constraints (lender / insurer / warranty processor) | Customer contracts | §1.4 above |
| 6 | Per-tenant DPA negotiated + signed (incl. solar addendum per Section 5; NERC CIP addendum ALSO if §1.3 applies) | Operator legal + customer legal | `compliance/agreements/data_processing_addendum_template.md` + Section 5 below |
| 7 | Operator IT lead onboards customer per supplier-relationships §4.1 | Operator IT lead | `compliance/frameworks/supplier_relationships.md` §4.1 |
| 8 | Customer's authorized representative authors first mission spec via `flight_ops/targets/solar_array.py` | Customer ops + operator IT lead | `flight_ops/targets/solar_array.py` + Section 6.1 |
| 9 | First flight executed; extraction + detection + audit trail produced | Operator + platform | Section 6.2-6.4 |
| 10 | First customer deliverable routed through `tnv/detect.py` publishability gate | Operator + platform | Section 6.4 |

Steps 2-7 are typically 3-5 weeks; steps 8-10 are typically 1-2 weeks
per mission once onboarding completes.

---

## 4. Standard customer questionnaire — canonical responses

Common asset-owner / lender / insurer security + capability questions
+ the platform's verbatim answers.

### 4.1 IEC TS 62446-3 alignment

> **Q**: Does the platform produce inspection results aligned with
> IEC TS 62446-3?
>
> **A**: Yes. The solar thermal head's defect taxonomy
> (`hotspot_unet`; see model card at `ml/cards/solar/thermal/hotspot_unet.md`)
> maps to IEC TS 62446-3 §6.4 defect categories: hot-cell / hot-string
> / hot-module / bypass-diode / soiling / cracking. Severity
> classification per the ΔT thresholds in IEC TS 62446-3 §7.2; ambient-
> compensated where ambient telemetry is available per
> `thermography/extract/solar/` capture metadata. **Caveat per ADR-0021
> honest-negative pattern**: the class-semantic limitation surfaced
> by the 59th audit-doc follow-up (4.07% false-positive rate on
> negative-class chips in IRSAD val) remains unaddressed at v0.2.0;
> the platform discloses this caveat at customer attestation time.

### 4.2 ASTM E2848 performance attribution

> **Q**: Can you tie defect findings to production-loss estimates per
> ASTM E2848?
>
> **A**: Partially. The platform produces module-level + string-level
> defect detections with per-defect production-impact estimates based
> on IEC TS 62446-3 §6.4 severity bins. **Caveat**: ASTM E2848 requires
> coordinated weather + performance data that the platform does NOT
> ingest at v0.2.0. Customer's O&M / asset management team must
> combine the platform's per-defect output with their SCADA /
> performance data to produce ASTM-aligned production-loss reports.
> Future platform work (per ADR-0025 forward priorities) may automate
> this combination.

### 4.3 Drone airworthiness + Part 107

> **Q**: What are your drone-operations credentials?
>
> **A**: Per `compliance/jurisdictions/us_federal.md`, all platform-
> commissioned flights operate under FAA Part 107 Remote Pilot
> Certificate held by the flight operator. BVLOS waivers + LAANC
> authorizations per-site via the platform's pre-flight gate
> (`tnv/flight_ops.py` + `flight_ops/geofence.py` — see ADR-0026 +
> the geofence + LAANC scaffold landed 2026-06-23). NDAA Section 1709
> compliance per `compliance/frameworks/supplier_relationships.md` —
> drone hardware sourcing aligned with American Security Drone Act of
> 2023; current fleet detail per supplier register.

### 4.4 Incident notification commitments

> **Q**: Incident reporting commitments for solar tenant data?
>
> **A**: Per `compliance/runbooks/incident_response.md`, the platform
> commits to: (a) **24 hours** for any security incident affecting
> commercial-confidential tenant data; (b) **48 hours** for incidents
> affecting public-classified data only. Solar tenants typically do
> NOT have the 1-4 hour BCSI/CEII windows that apply to NERC CIP-
> applicable substation tenants — UNLESS the solar farm itself is
> NERC CIP-applicable per §1.3, in which case the NERC CIP playbook's
> tighter timelines apply.

### 4.5 Module manufacturer warranty claim packaging

> **Q**: Can you produce warranty-claim packages aligned with module
> manufacturer requirements?
>
> **A**: The platform produces per-defect detection records with
> location + image + severity + camera-calibration metadata sufficient
> to support module-manufacturer warranty claims. Specific manufacturer
> claim-form alignment (e.g., First Solar's Warranty Claim Process,
> Trina Solar's QC Procedure) is documented per-tenant in the DPA
> addendum Section 5; the platform's standard output is mapped to
> common warranty-claim fields automatically. Per-manufacturer custom
> forms require operator-IT-lead-managed mapping at onboarding time.

### 4.6 Insurance carrier / project finance attestations

> **Q**: Can the platform's inspection results be used in insurance
> claim filings or lender covenant attestations?
>
> **A**: Yes for standard production-loss + defect-inventory reporting.
> **Caveat**: at v0.2.0 the solar thermal head's class-semantic
> limitation (per ADR-0021 + the 59th audit-doc follow-up) is disclosed
> in customer deliverables. Lender + insurer counsel may require
> additional validation steps (independent third-party review;
> ground-truth verification of a sample); the platform supports both
> via the audit-trail export procedure (§7).

---

## 5. Per-tenant DPA addendum — solar fields

The base `compliance/agreements/data_processing_addendum_template.md`
covers general data-protection terms. The solar addendum extends it
with:

| Field | Type | Notes |
|---|---|---|
| `asset_owner_of_record` | Legal entity holding title | Mandatory; validated at tenant onboarding |
| `om_contractor_of_record` | Legal entity holding the O&M contract | Mandatory; may equal asset owner |
| `sites_in_scope` | List of site IDs + nameplate capacity + interconnect voltage | Used by §1.3 to determine NERC CIP applicability |
| `nerc_cip_overlay_required` | Boolean | True iff any site exceeds the §1.3 NERC CIP applicability threshold |
| `default_classification` | `commercial_confidential` (default) / `public` (rare; promotional only) | Per-asset-owner default |
| `authorized_recipients` | List of recipient identities + roles (asset_owner / om_contractor / asset_manager / lender / insurer / warranty_processor / ppa_offtaker) | Each recipient + role pairing requires asset-owner sign-off |
| `inspection_deliverable_purpose` | Primary purpose (O&M / lender_covenant / insurance_claim / warranty_claim / due_diligence) | Drives which deliverable templates apply |
| `commercial_confidential_retention_days` | Retention duration after delivery | Default 365 days for commercial_confidential; deletion certificates per `compliance/runbooks/destruction_certificate.md` |
| `incident_notification_contacts` | Asset owner's incident response coordinator + (if applicable) lender / insurer notification contacts | Two contacts minimum |
| `right_to_audit_terms` | Frequency + scope of asset owner's right to audit platform controls | Default annual; tighter for lender-covenant scope |
| `data_residency` | `us_only` / `us_or_canada` / `unrestricted` | Default `us_only`; per-tenant may relax |
| `module_warranty_mapping` | Per-module-manufacturer claim-form mapping if custom required | Operator-IT-lead-managed at onboarding |

---

## 6. Platform control surfaces (solar-specific)

### 6.1 Mission planning (`flight_ops/targets/solar_array.py`)

- Asset owner's boundary GeoJSON → boustrophedon grid Mission per
  ADR-0026's solar_array target planner.
- Tenant isolation enforced at SolarArrayMissionSpec construction
  (empty `tenant_id` / `mission_id` / `site_id` rejected).
- Mission specs recorded in audit log per
  `compliance/frameworks/monitoring_activities.md` §4.

### 6.2 Capture + extraction (`thermography/extract/solar/`)

- `SolarThermalExtraction.provenance["tenant_id"]` is populated at
  extraction time.
- Quality flags (per `thermography/extract/solar/quality.py`) include
  saturated / nuc_stale / wind_too_high; blocking flags refuse
  detection processing.
- IEC TS 62446-3 §5.2 inspection conditions (irradiance > 600 W/m²;
  wind < 5 m/s; clear-sky preferred) enforced at the quality layer.

### 6.3 Detection (`ml/inference/solar/thermal/record.py`)

- `SolarDetection.tenant_id` propagates from extraction provenance.
- `model_version` field carries the canonical
  `<name>-<semver>-<stage>` string; current default
  `hotspot_unet-0.2.0-candidate` (IRSAD).
- Per ADR-0021's honest-negative pattern, the `0.3.0a-diagnostic`
  checkpoint is retained on disk for future architecture-revision
  comparison; NOT in the registry.

### 6.4 Customer delivery (`tnv/detect.py`)

- Publishability gate: refuses to publish detections from
  `-scaffold` model versions (gate split per the M1 reviewer fix
  on `+refine:` formats; carried forward per the 65th audit-doc
  follow-up).
- Tenant cross-check between site.toml + extraction provenance;
  mismatch raises hard.
- Honest-negative diagnostic check: if model_version is the
  `0.3.0a-diagnostic` artifact, the gate refuses publication
  (diagnostic-only retention per ADR-0021).

---

## 7. Audit trail availability

| Artifact | Source | Audit retention |
|---|---|---|
| Per-mission audit log | `flight_ops/` + `tnv/audit_log.py` | Per DPA; default 7 years |
| Per-extraction provenance (camera + calibration + tenant) | `SolarThermalExtraction.provenance` | Same |
| Per-detection model version + tenant | `SolarDetection` | Same |
| Per-delivery publishability decision + reasons | `tnv/detect.py` summary JSON | Same |
| Access logs | Per `access_control_policy.md` §5 | Same |
| Egress logs | Per `data_leakage_prevention.md` §2.3 | Same |
| Incident timeline (if any) | Per `incident_response.md` | Indefinite |

All artifacts exported on request via the per-tenant audit-trail export
procedure (forward work — operator-IT-lead-managed currently; future
tooling per ADR-0025 priorities).

---

## 8. Incident response coordination

1. **Detection**: per `compliance/runbooks/incident_response.md` §B,
   monitoring detects anomalies in tenant-data access patterns.
2. **Initial notification**: per §4.4 of this playbook, 24-hour /
   48-hour windows (or NERC CIP playbook timelines if §1.3 overlay
   applies).
3. **Investigation cooperation**: platform provides incident timeline
   + audit log excerpts on request.
4. **Forensic preservation**: per `data_processing_addendum_template.md`
   §12, artifacts preserved beyond normal retention until customer's
   investigation closes.
5. **Lessons-learned coordination**: post-incident review per
   `incident_response.md` §E.

---

## 9. Data residency

Default for solar tenants: `us_only`. Per-tenant DPA may relax (e.g.,
multi-jurisdictional asset portfolios spanning US + Canada + Mexico).
Implementation per `compliance/frameworks/cloud_service_governance.md`
§3.

---

## 10. Right-to-audit

- **Frequency**: annual minimum per DPA; tighter for lender-covenant
  scope (some lenders require semi-annual or quarterly).
- **Scope**: access controls; incident response; information
  protection (commercial-confidential handling); supply chain
  (drone hardware + sub-processors).
- **Mechanism**: customer's auditor (in-house or third-party)
  receives read-only access to relevant artifacts + can interview
  operator IT lead + compliance agent (the latter being the Claude
  Code agent; documented per
  `compliance/agreements/data_processing_addendum_template.md` §15).
- **Findings**: platform commits to remediation timelines per
  `independent_security_review_roadmap.md` §6.

---

## 11. Review cadence + supersession

- **Annual review**: full playbook walked through against current IEC
  TS 62446-3 + ASTM E2848 versions + platform control-surface
  inventory.
- **Triggered review**: IEC / ASTM revision; solar Stage 2 advancement
  (currently retrospective honest-negative per ADR-0021 — future
  advancement would trigger this playbook update); new tenant
  onboarding raises novel question; right-to-audit finding requires
  posture change.
- **Supersession**: a future v2.0 of this playbook supersedes v1.0;
  v1.0 preserved under `compliance/frameworks/archive/`.

### Forward refinements (not in v1.0)

1. **Explicit `confidentiality_classification` field on `SolarDetection`** for symmetry with substation's `nerc_cip_classification`. Currently the 3-tier model is operator-intent recorded in DPA; v2.0 may codify it in the data model.
2. **ASTM E2848 automation**: automatic combination of platform detections + customer SCADA / weather data to produce ASTM-aligned production-loss reports.
3. **Per-module-manufacturer warranty claim-form templates**: ship operator-IT-lead-managed mapping as platform templates rather than per-onboarding custom work.
4. **ADR-0021 honest-negative architecture-revision retry**: when a Stage 2 corpus selection lands operator-side (per ADR-0012 Cand 5 path), retry the class-aware mask synthesis OR alternative architecture; supersedes the `0.3.0a-diagnostic` artifact when successful.

---

## Cross-references

- ADR-0001: solar IRSAD Stage 1 real-data adoption — establishes the platform's solar detection capability.
- ADR-0012: solar real-data adoption framework — Cand 5 per-tenant path (operator-collected data) is what this playbook enables.
- ADR-0021: solar Stage 2 retrospective honest-negative selection — the diagnostic artifact preserved; this playbook §6.4 references its publishability discipline.
- ADR-0025: platform-focus strategic pivot — names this playbook as Priority 3.
- ADR-0026: flight-ops module scaffold — provides the `flight_ops/targets/solar_array.py` planner this playbook §6.1 cites.
- ADR-0027: NERC CIP customer playbook — companion artifact for the substation domain; this playbook §1.3 invokes when overlap.
- ADR-0028: this playbook's adoption ADR. Records the strategic posture decisions encoded.
- `compliance/frameworks/intellectual_property.md` §4.2: training-data IP rows.
- `compliance/frameworks/supplier_relationships.md` §4.1: operator IT lead onboarding flow.
- `compliance/agreements/data_processing_addendum_template.md`: per-tenant DPA template; Section 5 of this playbook extends it.
- `compliance/runbooks/incident_response.md`: 24/48-hour notification windows.
- `compliance/questionnaires/caiq_v4_response_template.md`: CAIQ response template.
- `flight_ops/targets/solar_array.py`: Mission planner.
- `thermography/extract/solar/`: extraction layer.
- `ml/inference/solar/thermal/`: solar thermal head.
- `tnv/detect.py`: publishability gate.
