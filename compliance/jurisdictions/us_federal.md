# US Federal regulatory landscape — TerranovaDrones Inspection Platform

Audit date: 2026-05-22
Owner: `compliance` agent (this file)
Status: scaffold reference. Numeric thresholds in this document are normative
to the platform; configuration files (`ml/inference/*/config.py`,
`config/iec_thresholds.toml`) are kept in sync and cite back to this doc.

This file covers the federal-level regulatory surface that touches the
platform across all four domains. State-level analogues live in
`us_state_examples.md`. Jurisdiction-specific tenant notes go under
`compliance/jurisdictions/<jurisdiction>/<tenant>.md` once a real tenant
agreement lands.

## Aviation — FAA Part 107 (14 CFR Part 107)

Applies to: every flight the platform plans, regardless of domain.

- **Daylight ops by default**: civil twilight rules unless night-ops waiver
  on file (anti-collision lighting visible to 3 statute miles required).
- **VLOS** unless §107.31 BVLOS waiver on file. The platform's
  `flight-ops` agent verifies waiver scope (corridor / altitude / time-of-
  day) at mission-plan time.
- **Altitude ceiling**: 400 ft AGL (or 400 ft above structure when
  inspecting a tall structure, per §107.51).
- **Ground speed ceiling**: 100 mph.
- **No flight over people** without category waiver (§107.39) AND a
  qualified drone (Cat 1-4 per §107.110).
- **LAANC** required for controlled airspace. Check before EVERY mission.
- **Recordkeeping**: Part 107 does NOT publish a single record-retention
  rule. Operationally the platform retains all mission records (flight
  log, telemetry, LAANC ref #, waiver references) for **3 years minimum**.
  This aligns with how the FAA typically requests records during airspace
  reviews or post-incident investigations. See `audit_log_retention.md`.

## Critical infrastructure — NERC CIP

Applies to: every substation engagement.

- **CIP-011-3** (Cyber Security — Information Protection, effective
  2024-01-01) requires Responsible Entities to implement a documented
  Information Protection Program for **BES Cyber System Information**
  (BCSI). BCSI is a *data* classification, not a *device* classification.
  Substation imagery that reveals cyber-asset configuration, layout, or
  condition information typically meets the BCSI test.
- **CIP-004-7** (Personnel & Training) covers access authorisation to
  BCSI; the platform's audit log must record every access to BCSI-classified
  imagery for the utility's CIP-004-7 evidence package.
- **CIP-008-6** (Incident Reporting) sets the incident-handling cadence
  applicable to BCSI exposure; the platform's incident runbook references
  this for any unauthorised-access event on substation imagery.
- **Retention**: NERC does not set a single retention period; utility
  audit cycles run on 3-year and 6-year windows under the CIP Compliance
  Monitoring Enforcement Program (CMEP). Platform default is 3-year
  minimum retention of access logs and detection records, extendable
  per tenant.

## Critical infrastructure — FERC CEII (18 CFR § 388.113)

Applies to: substation, pipeline, and certain wide-area utility imagery.

- CEII (Critical Energy/Electric Infrastructure Information) is defined
  as "specific engineering, vulnerability, or detailed design information
  about proposed or existing critical infrastructure that:
    1. relates details about the production, generation, transportation,
       transmission, or distribution of energy;
    2. could be useful to a person in planning an attack on critical
       infrastructure;
    3. is exempt from mandatory disclosure under the Freedom of
       Information Act, 5 U.S.C. § 552; and
    4. does not simply give the general location of the critical
       infrastructure."
- Substation thermal/UV imagery that identifies a bay AND reveals
  component condition (degradation, hotspots, corona) typically meets
  the CEII test. Pipeline thermal imagery showing valve / compressor
  station layout typically meets the test.
- CEII classification on the platform: `nerc_cip_classification = "CEII"`
  on the substation extraction contract; pipeline imagery does not yet
  have a CEII flag — TODO see Methane scaffold review.

## EPA methane — 40 CFR Part 60 Subparts OOOOb and OOOOc

Applies to: every oil & gas methane mission.

- **Subpart OOOOb** (final rule signed 2024-03-08): standards of
  performance for crude oil and natural gas facilities for which
  construction, modification or reconstruction commenced after
  2022-12-06. Includes the Super Emitter Program at **40 CFR 60.5371b**.
- **Super-emitter event** definition (40 CFR 60.5371b): a quantified
  emission rate of **>= 100 kg/hr methane** detected by EPA-approved
  remote sensing.
- **Super-emitter response program** provisions become applicable
  **2027-01-22** (per the 2025-07-31 deadline extension Federal Register
  notice). Until then, the platform CAN detect super-emitters but EPA
  is not yet certifying third-party notifiers.
- **Owner/operator response clock** once EPA notifies them of a
  super-emitter event:
    - 5 calendar days to initiate investigation;
    - 15 days to submit investigation report.
- **Third-party notifier requirements** (40 CFR 60.5371b(b)(2)):
  notification to EPA must include the quantified emission rate AND
  associated uncertainty bounds (e.g. 1-σ). The platform's
  `MethaneDetection` schema must carry this uncertainty before any
  third-party notification workflow can be enabled.
- **Subpart OOOOc** (Emissions Guidelines for existing sources): state
  plan-based regulation of existing oil & gas facilities. State plans
  due to EPA following the 2024 final rule timetable; implementation
  varies state-by-state.
- **Recordkeeping** (40 CFR 60.5420b and equivalents): operator records
  retained at least 5 years; platform retention matches or exceeds.

## PHMSA pipeline safety — 49 CFR Parts 191, 192, 195

Applies to: every oil & gas methane mission on a pipeline ROW.

- **49 CFR Part 192**: gas pipelines. Includes the **Gas Pipeline Leak
  Detection and Repair Final Rule** (submitted to Federal Register
  2025-01-17) requiring instrument-based leak detection at **5 ppm
  methane sensitivity when measured within 5 ft of the pipeline**.
- **49 CFR Part 191** incident reporting: operator must report
  unintentional releases of **>= 3 MMCF** of gas as incidents. (This is
  event-volume, not mass-rate — does not map cleanly to the platform's
  kg/hr scale.)
- **49 CFR Part 195**: hazardous liquid pipelines. Not currently in
  scope for methane work but flagged here because cross-domain pipeline
  inspection is on the roadmap.

## Privacy / data — federal

- **No federal omnibus privacy law** applicable to drone imagery as of
  2026-05-22. The federal landscape is sectoral.
- **USDA NASS / CIPSEA**: per-farm reported data is protected by
  **7 U.S.C. § 2276** and the **Confidential Information Protection
  and Statistical Efficiency Act of 2018 (CIPSEA, Pub. L. 115-435)**.
  Per-farm data submitted to NASS is non-disclosable; willful
  disclosure carries criminal penalties up to a $250,000 fine and 5
  years' imprisonment per employee/agent. The platform does NOT submit
  data to NASS automatically; tenant isolation is the operational
  control.
- **USDA APHIS noxious-weeds**: 7 CFR Part 360 Federal Noxious Weed
  Regulations. Species-level identification on platform output is NOT
  currently produced — operator-side species ID is required before any
  APHIS workflow.
- **FAA UAS imagery**: no federal privacy rule restricts the platform
  beyond ordinary state tort / Part 107 operating rules. State laws
  apply (TX, CA, FL specific drone-privacy statutes — see
  `us_state_examples.md`).
- **Facial recognition / license plates**: not currently a platform
  output. Hard rule from the compliance agent persona: never put faces
  or plates into training datasets without documented blurring/consent.

## Solar PV — IEC standards (de facto regulator-equivalent)

Not a US federal regulator, but the IEC technical specifications govern
PV thermographic inspection in the US market via NREL / DOE references
and module-warranty contracts.

- **IEC TS 62446-3:2017** Outdoor infrared thermography of PV modules
  and plants. Acquisition conditions §6.2: irradiance > 600 W/m²,
  wind ≤ 28 km/h (~7.8 m/s), cloud < 2 octas, sun elevation > 30°.
- **IEC 62446-1:2016+AMD1:2018** Documentation, commissioning tests,
  inspection.
- **IEA PVPS Task 13 Report T13-10** (2018, "Review on infrared and
  electroluminescence imaging for PV field applications") — industry
  good-practice reference.

## Substation thermography — NETA / IEC / IEEE / ISO / ASTM

- **ANSI/NETA MTS-2019** Standard for Maintenance Testing Specifications,
  §9 Thermographic Survey, Table 100.18 "Suggested Actions Based on
  Temperature Rise".
- **IEC 62271 series** High-voltage switchgear and controlgear (component
  taxonomy basis).
- **ISO 18434-1:2019** Condition monitoring and diagnostics of machines
  — thermography (general procedures). 5 m/s wind ceiling.
- **ASTM E1934-99a(2021)** Standard Guide for Examining Electrical and
  Mechanical Equipment with Infrared Thermography (solar reflection
  check near solar noon).
- **IEEE Std 62.2-2016** Diagnostic field testing of electric power
  apparatus.
- **IEEE Std 4-2013** Standard techniques for high-voltage testing.
- **IEC 60270** High-voltage test techniques — partial discharge
  measurements (background only; UV corona screening does NOT satisfy).
- **IEEE Std 1584-2018** Arc flash incident energy.
- **NESC (ANSI/IEEE C2)** National Electric Safety Code, Rule 232
  (vegetation clearance).
- **29 CFR § 1910.269 Table R-6** OSHA minimum approach distance.
- **NERC FAC-003-5** Transmission Vegetation Management Standard.

## Cross-domain — change management

Per platform `compliance` agent persona:

- **SOC 2 Type II** trust principles: Security, Availability,
  Processing Integrity, Confidentiality, Privacy. Every threshold
  change in `config.py` is a change-managed update with ADR
  documentation and reviewer sign-off.
- **ISO/IEC 27001:2022** Annex A controls: A.5 (information security
  policies), A.8 (asset management — data classification), A.12
  (operational security), A.16 (incident management). The platform's
  audit log structure is sized to back A.12.4 (logging and
  monitoring) and A.16.1 (incident response).
