# US State-level regulatory examples — TerranovaDrones Inspection Platform

Audit date: 2026-05-22
Owner: `compliance` agent
Status: representative examples only. NOT a comprehensive state-by-state
survey. Add a per-state entry below only when a real tenant lands in the
jurisdiction; never invent state-statute numbers.

## Scope vs. the breach-notification matrix

**Breach-notification specifics now live in
`compliance/jurisdictions/us_state_breach_notification_matrix.md`**
(authoritative for TX, CA, CO, NM, IA, IN, NY, IL, WA, FL; verified
2026-05-22). This file's role is the **broader** state regulatory
landscape — agriculture privacy, public-utility-commission inspection
cycles, state methane / venting / flaring rules, drone-imagery
privacy statutes. The breach-notification rows that previously lived
here have been migrated to the matrix; this file now cross-references
the matrix rather than duplicating the citation work.

## Oil & gas — state methane / venting / flaring rules

### Colorado — Energy & Carbon Management Commission (formerly COGCC)

- **Rule 903** (2 CCR 404-1) of the "900 Series — Environmental Impact
  Prevention" prohibits routine flaring and venting and requires
  metering and reporting of flared / vented gas. Source verified
  2026-05-22 via Colorado Secretary of State CCR system.
- **Aerial methane monitoring**: Colorado supports operator use of
  aerial monitoring but does NOT publish a mass-rate kg/hr threshold
  that maps onto the platform's `REGULATORY_CLASS_THRESHOLDS_KG_HR`
  bins.
- **Recovered Methane Rule** (Colorado Department of Public Health
  and Environment): credits methane recovery; not a detection
  threshold.
- TODO: confirm against current Colorado ECMC rule text before any
  Colorado-tenant -prod release. Specifically: any LDAR-frequency
  thresholds keyed off facility throughput.

### New Mexico — Energy, Minerals and Natural Resources Department (EMNRD)

- **19.15.27 NMAC** (Venting and Flaring of Natural Gas) declares
  venting and flaring of natural gas to be waste and prohibits it with
  limited exceptions. Source verified 2026-05-22.
- **Aerial monitoring frequency**: discrete waste-reduction practice
  reviews require the operator to use aerial methane monitoring at
  least twice per year for qualifying facilities.
- No mass-rate kg/hr bin edge published by NMAC that maps onto the
  platform's bins.
- TODO: confirm against current 19.15.27 NMAC text before any
  New Mexico-tenant -prod release.

### Texas — Railroad Commission of Texas (RRC) Statewide Rules

- **16 TAC § 3.32** ("Gas Well Gas and Casinghead Gas Shall Be
  Utilized for Legal Purposes") and the broader Texas Natural
  Resources Code Chapter 86 govern flaring and venting in Texas.
  Texas's rules are less prescriptive than Colorado / New Mexico on
  routine venting.
- No state-level mass-rate methane threshold.
- TODO: confirm against current RRC statewide rule text before any
  Texas-tenant -prod release.

### California — SB-1383 and CARB Oil & Gas Methane Regulation

- **SB-1383** (2016, codified at Health and Safety Code § 39730.5)
  directs CARB to reduce methane emissions by 40 % below 2013 levels
  by 2030.
- **CARB Oil and Gas Methane Regulation** (17 CCR § 95665-95677)
  imposes equipment-specific leak detection and repair requirements.
- TODO: confirm against current 17 CCR text before any California-
  tenant -prod release.

## Substation / utility — state Public Utility Commissions

State PUCs do not generally publish thermography severity tables that
would compete with NETA Table 100.18; they regulate at the
rate-recovery and reliability-standard level. NERC FERC-jurisdictional
standards (CIP, FAC, TPL) dominate.

- **California Public Utilities Commission (CPUC) — General Order
  165**: inspection cycles for distribution facilities. Does NOT set
  thermography severity tiers; references industry-standard practice
  (NETA / IEEE).
- **California — AB-1054**: post-2018 wildfire-fund framework. Drives
  significant utility-side investment in vegetation management and
  asset inspection (the platform's substation + vegetation outputs
  are operationally relevant evidence here).
- **Texas PUC Substantive Rules § 25.96**: distribution system
  resiliency plans. References industry-standard inspection practice.

## Agriculture / farmer-data privacy

### Federal baseline

- **CIPSEA 2018** + **7 U.S.C. § 2276** protect per-farm data
  submitted to USDA NASS. See `us_federal.md`.
- **AFBF "Privacy and Security Principles for Farm Data" (2014)** —
  industry de-facto standard. Most ag-tech vendor contracts reference
  these. Not a statute.

### State examples

- **California — California Consumer Privacy Act (CCPA, Cal. Civ.
  Code § 1798.100 et seq.)** / **California Privacy Rights Act
  (CPRA)**: general-purpose privacy law; applies to "personal
  information" of California residents. Farm-business operational
  data is generally NOT "personal information" but a sole-proprietor
  farm's data MAY be in scope. TODO confirm with privacy counsel
  before any California-tenant -prod release. For breach-notification
  mechanics under Cal. Civ. Code § 1798.82 (the breach-notice section
  separate from CCPA's privacy-rights provisions), see the matrix at
  `compliance/jurisdictions/us_state_breach_notification_matrix.md`
  row 4.2.
- **Texas — Texas Data Privacy and Security Act (HB 4, effective
  2024-07-01)**: general-purpose privacy law. Same farm-business vs
  sole-proprietor analysis applies. Breach-notification mechanics
  under Tex. Bus. & Com. Code § 521.053 are in the matrix row 4.1.
- **Iowa**: no specific farm-data privacy statute as of 2026-05-22.
  Iowa's noxious-weed authority is at **Iowa Code § 317.1** et seq.
  Iowa Consumer Data Protection Act (Chapter 715D, effective
  2025-01-01) and breach-notification under Iowa Code § 715C.2 are
  in the matrix row 4.5.
- **Indiana**: no specific farm-data privacy statute as of
  2026-05-22. The platform-side control is the contractual DPA.
  Breach-notification under Ind. Code § 24-4.9-3 is in the matrix
  row 4.6.
- TODO: full state-by-state survey of **non-breach** privacy /
  agriculture-specific statutes before any multi-state ag rollout.
  Most states default to common-law trade-secret protection plus the
  tenant's MSA / DPA.

## Drone / UAS imagery privacy (state)

### Texas

- **Texas Government Code Chapter 423** ("Use of Unmanned Aircraft"):
  the most-cited state drone-imagery statute. Originally restrictive;
  has been litigated and amended. As of 2026-05-22 the operative
  rules are narrower than the original statute. Specific lawful
  purposes carve out most commercial inspection use. Always confirm
  the tenant's purpose maps onto one of the lawful purposes before
  flight.
- TODO: confirm against current Texas Government Code Chapter 423
  text and recent case law (Nat'l Press Photographers Ass'n v.
  Paxton litigation outcome).

### California

- **California Civil Code § 1708.8** (physical and constructive
  invasion of privacy by aircraft, drones included since 2015).
- Drone-specific overflight of private residential property is the
  primary risk. The platform's flight planner must flag any mission
  footprint that includes private residential parcels.

### Florida

- **Florida Statutes § 934.50** ("Freedom from Surveillance Act") —
  restricts drone surveillance of private property. Specific
  exceptions for licensed surveyors / utility operators / etc.
- TODO: confirm against current Fla. Stat. § 934.50 text before any
  Florida-tenant -prod release.

## Format note

When a real tenant lands in a state not listed above, create a stub
under `compliance/jurisdictions/<state-code>.md` and link the relevant
statutes. Use the same "TODO confirm against current <citation> before
-prod release" pattern — never inline a numeric threshold without a
verified source.
