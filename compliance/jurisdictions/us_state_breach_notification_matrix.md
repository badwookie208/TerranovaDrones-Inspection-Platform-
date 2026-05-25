# US state breach-notification matrix — TerranovaDrones Inspection Platform

> **Per-tenant audit cross-reference (2026-05-22)**: this matrix is the
> authoritative state-law floor. The **per-tenant** trigger calculus —
> which state's clock fires on a SPECIFIC tenant's exposure scope —
> lives in `compliance/audit/per_tenant_trigger_surface.md` (framework
> + worked example) and is operationalised at onboarding via
> `compliance/audit/per_tenant_onboarding_checklist.md`.

| Field | Value |
|---|---|
| Document version | v1.0 — 2026-05-22 |
| Document owner | `compliance` agent |
| Authoring trigger | `docs/compliance/regulatory-threshold-audit-2026-05-22.md` "sixth follow-up"; closes the `<verify>` placeholders in `compliance/runbooks/incident_response.md` §C.5 and the generic state-law reference in `compliance/agreements/data_processing_addendum_template.md` §6 / §8 |
| Last verified | 2026-05-22 (all 10 rows below) |
| Review cadence | Annual minimum; immediately upon enactment of any amendment to a covered state's statute |

---

## 0. Preamble — NOT LEGAL ADVICE

**This matrix is a sales-engineering reference; not legal advice.** Every
customer engagement requires per-tenant counsel review. The breach-
notification regime is the *floor*; contract terms with the customer
may layer additional obligations (shorter clocks, broader trigger
definitions, mandatory cyber-insurance notice rails, mandatory tenant-
side concurrent notice).

The matrix is maintained by the `compliance` agent persona and is
**not** a model answer to a customer questionnaire — questionnaire
templates live in
`compliance/questionnaires/caiq_v4_response_template.md` and
`compliance/questionnaires/sig_lite_response_template.md`.

## 1. Purpose

This file is the authoritative platform-side reference for the
state-law breach-notification clocks that apply when the
TerranovaDrones Inspection Platform (the "Platform") suffers a
data security incident touching personal information of residents of
a covered state. It is referenced from:

- `compliance/runbooks/incident_response.md` §C.1-C.6 (data security
  incidents) — every C-row in the runbook cross-references this file.
- `compliance/agreements/data_processing_addendum_template.md` §6 / §8
  (incident response; state-law alignment).
- `compliance/jurisdictions/us_state_examples.md` — broader state
  regulatory landscape (ag privacy, utility commission rulings,
  methane rules); this matrix is the **authoritative** breach-
  notification reference and `us_state_examples.md` cross-references
  here for breach matters.

## 2. Scope

**In scope** (10 states): the states matching the Platform's primary
customer footprint as of 2026-05-22:

1. Texas — Permian Basin oil & gas (methane), substation utilities.
2. California — solar farms, agriculture, utility.
3. Colorado — methane (oil & gas + state methane rule), agriculture.
4. New Mexico — methane (Permian Basin overlap).
5. Iowa — agriculture (corn, soy).
6. Indiana — agriculture.
7. New York — substation utility.
8. Illinois — utility, agriculture.
9. Washington — agriculture, utility.
10. Florida — agriculture.

**Out of scope** (40 other US states + DC + territories): all 50 US
states, DC, and several territories have breach-notification laws
(every state enacted such a law by 2018, with Alabama and South Dakota
being the last two in early 2018). This matrix does NOT enumerate them.
**For a customer outside the in-scope list, escalate to the operator's
counsel and the customer's IT-security contact before the first
delivery.**

## 3. Methodology

Each row was verified on 2026-05-22 against, in order of preference:

1. The state legislature's official statute portal (e.g.
   `statutes.capitol.texas.gov`, `leginfo.legislature.ca.gov`,
   `app.leg.wa.gov`, `nysenate.gov`, `ilga.gov`, `flsenate.gov`,
   `legis.iowa.gov`).
2. Cornell LII or Justia mirrors of the state code (where the
   legislature's portal was unavailable or older than 2024 — marked
   `(secondary source)` in the citation row).
3. Reputable law-firm secondary sources for recent amendments
   (Davis Wright Tremaine state summaries, Perkins Coie security-
   breach notification charts, Hunton, Alston, Pillsbury, Ogletree
   alerts), marked `(secondary source)` where used to confirm a
   2024-2025 amendment effective date that the primary portal had
   not yet incorporated as of verification time.
4. The state AG's office portal where the AG publishes a breach-
   reporting form (e.g. `texasattorneygeneral.gov`,
   `iowaattorneygeneral.gov`, `coag.gov`, `in.gov/attorneygeneral`).

Where two sources disagreed on a numeric deadline, the legislature's
official statute portal controlled.

---

## 4. Per-state rows

Each section uses the same 9-element structure:

1. Statute citation (exact section + name of the Act).
2. Notification deadline to affected individuals.
3. Notification deadline to state AG / regulator (if any).
4. Notification deadline to credit reporting agencies (if any).
5. Trigger threshold ("personal information" definition; Platform
   verdict on whether tenant_id + GPS + EXIF qualifies).
6. Substantive content requirements for the notification.
7. Enforcement / penalties.
8. Citation URL.
9. Last verified date.

---

### 4.1 Texas

| # | Element | Value |
|---|---|---|
| 1 | **Statute citation** | Tex. Bus. & Com. Code § 521.053 ("Notification Required Following Breach of Security of Computerized Data"); definitions at § 521.002. Texas Data Privacy and Security Act (TDPSA, HB 4, effective 2024-07-01) interacts at the privacy-rights layer but does not displace § 521.053 for breach-notification mechanics. |
| 2 | **Deadline to individuals** | Without unreasonable delay and **not later than the 60th day** after the date on which the person determines that the breach occurred. Tex. Bus. & Com. Code § 521.053(b). |
| 3 | **Deadline to state AG** | If the breach involves **at least 250 Texas residents**, notify the Texas AG "as soon as practicable and **not later than the 30th day**" after determination. Amended by SB 768 effective 2023-09-01 (previously 60 days). Electronic submission via the OAG's Data Breach Report form is mandatory. |
| 4 | **Deadline to CRAs** | If notification is required to **more than 10,000 persons at one time**, notify consumer reporting agencies "without unreasonable delay" (no specific day-count). Tex. Bus. & Com. Code § 521.053(h). |
| 5 | **Trigger threshold** | "Sensitive personal information" = name + (SSN / driver's license / financial-account-with-access-code / health information / health-insurance ID) OR biometric data (fingerprint, voiceprint, retina/iris image). Geolocation alone is **NOT** SPI under § 521.002. Platform verdict: **a TerranovaDrones tenant_id + mission GPS + EXIF breach alone does NOT trigger § 521.053**; it would only trigger if the breach also includes operator or farmer names tied to SSN / DL / financial / biometric data — e.g. operator HR records in the same exposure scope. |
| 6 | **Content requirements** | The statute does not codify a minimum content list; general practice (and AG portal guidance) requires: date of breach (or range), categories of PII affected, mitigation steps, contact information, and identity-theft-protection options where SSN was exposed. |
| 7 | **Enforcement / penalties** | AG-only enforcement (no private right of action). Civil penalty at least $2,000 and not more than $50,000 per violation; up to $100 per affected resident per day for failure-to-notify, capped at $250,000 per breach. |
| 8 | **Citation URL** | <https://statutes.capitol.texas.gov/GetStatute.aspx?Code=BC&Value=521.053> (primary); AG portal <https://www.texasattorneygeneral.gov/consumer-protection/data-breach-reporting>. |
| 9 | **Last verified** | 2026-05-22. |

---

### 4.2 California

| # | Element | Value |
|---|---|---|
| 1 | **Statute citation** | Cal. Civ. Code § 1798.82 ("Disclosure of Breach of Security of System") for breach notification; Cal. Civ. Code § 1798.81.5 (reasonable security); CCPA / CPRA (Cal. Civ. Code § 1798.100 et seq.) for broader privacy rights and the private right of action for breaches of certain data classes. **Material 2025 amendment**: SB 446 (signed 2025-10-03; effective **2026-01-01**) added a hard 30-day clock. |
| 2 | **Deadline to individuals** | Under SB 446 (effective 2026-01-01): "in the most expedient time possible and without unreasonable delay" but in any event **no later than 30 calendar days** after discovery of the breach (or when the person reasonably should have discovered it). Pre-SB-446 standard ("in the most expedient time possible and without unreasonable delay" with no numeric cap) remained the rule through 2025-12-31. Law-enforcement-delay and scope-determination exceptions remain. |
| 3 | **Deadline to state AG** | For breaches affecting **more than 500 California residents**: SB 446 added a **15-calendar-day** clock from the date of the individual notification — i.e. AG notice is due no later than the individual-notice deadline + 15 days (effective 2026-01-01). The pre-SB-446 standard was a single AG-copy filing concurrent with individual notice. |
| 4 | **Deadline to CRAs** | CCPA / § 1798.82 does not impose a specific CRA-notification clock; federal FACT Act provisions apply where relevant. |
| 5 | **Trigger threshold** | "Personal information" under § 1798.82(h): name + (SSN / DL or CA-ID / financial-account-with-access-code / medical / health-insurance / biometric / genetic / username-or-email-with-credentials). Geolocation alone is **NOT** in the § 1798.82 trigger set (though CPRA defines "precise geolocation" as "sensitive personal information" for privacy-rights purposes — that is a CCPA scope question, not a breach-notification trigger). Platform verdict: **tenant_id + mission GPS + EXIF alone does NOT trigger § 1798.82**; trigger only when a breach also discloses a name + a triggering element (SSN, DL, financial, biometric, credential pair). Co-presence of operator HR data in the same exposure does trigger. |
| 6 | **Content requirements** | § 1798.82(d) codifies a mandatory content list including: name and contact info of the reporting entity; types of personal information; date / estimated date / date range of the breach; whether notification was delayed by law enforcement; a general description of the incident; toll-free numbers and addresses of credit reporting agencies and the FTC. For SSN / DL / CA-ID exposures: identity-theft-prevention services offered for **at least 12 months** at no cost. Notice must be in plain language with a defined typographic format. |
| 7 | **Enforcement / penalties** | AG enforcement under § 1798.84; **private right of action** for breaches of certain "personal information" under CCPA § 1798.150 with statutory damages of $100-$750 per consumer per incident OR actual damages, whichever is greater. The CCPA private right of action is narrower than the § 1798.82 trigger set — it requires unauthorised access plus failure to implement reasonable security per § 1798.81.5. |
| 8 | **Citation URL** | <https://leginfo.legislature.ca.gov/faces/codes_displaySection.xhtml?lawCode=CIV&sectionNum=1798.82> (primary). SB 446 amendment text: California Legislative Information portal (Senate Bill No. 446, 2025-2026 session). |
| 9 | **Last verified** | 2026-05-22. |

---

### 4.3 Colorado

| # | Element | Value |
|---|---|---|
| 1 | **Statute citation** | Colo. Rev. Stat. § 6-1-716 ("Notification of Security Breach"). Colorado Privacy Act (CPA) at § 6-1-1301 et seq. governs broader privacy rights (and defines "precise geolocation data" as sensitive data effective 2025-10-01 amendments) but does not displace § 6-1-716 for breach-notification mechanics. |
| 2 | **Deadline to individuals** | "In the most expedient time possible and without unreasonable delay" but **not later than 30 days** after the date of determination that a security breach occurred. Colo. Rev. Stat. § 6-1-716(2)(a). |
| 3 | **Deadline to state AG** | If the breach is reasonably believed to affect **500 or more Colorado residents**, notify the Colorado AG in the most expedient time possible and without unreasonable delay, but **not later than 30 days** after determination. § 6-1-716(2)(g). |
| 4 | **Deadline to CRAs** | If notification is required to **more than 1,000 Colorado residents**, notify CRAs without unreasonable delay (no specific day-count). § 6-1-716(2)(g). |
| 5 | **Trigger threshold** | "Personal information" = (a) first name or first initial and last name in combination with at least one of: SSN, student-or-military-or-passport ID, DL or state-ID, medical, health-insurance, biometric, employer ID with required security/access code; OR (b) username or e-mail with credentials; OR (c) account or credit/debit card number with credentials. Geolocation alone is **NOT** in the § 6-1-716 trigger set. Platform verdict: **tenant_id + mission GPS + EXIF alone does NOT trigger § 6-1-716**; same name-plus-identifier rule as TX / CA. CPA "precise geolocation" sensitive-data designation is a privacy-rights gate, not a breach trigger. |
| 6 | **Content requirements** | Notice content must include: date / range of breach; description of personal info acquired; contact information for the entity; toll-free numbers and addresses for CRAs and FTC; instructions for changing credentials if username/credential breach. |
| 7 | **Enforcement / penalties** | AG-only enforcement; violations are unfair / deceptive acts under the Colorado Consumer Protection Act (§ 6-1-105) with civil penalties up to $20,000 per violation (cap $500,000 for a series of related violations against the same consumer). |
| 8 | **Citation URL** | <https://codes.findlaw.com/co/title-6-consumer-and-commercial-affairs/co-rev-st-sect-6-1-716/> (secondary source — FindLaw mirror; primary Colorado General Assembly portal also confirmed). Colorado AG resource page: <https://coag.gov/resources/data-protection-laws/>. |
| 9 | **Last verified** | 2026-05-22. |

---

### 4.4 New Mexico

| # | Element | Value |
|---|---|---|
| 1 | **Statute citation** | NMSA 1978 § 57-12C-1 through § 57-12C-12 ("Data Breach Notification Act"). |
| 2 | **Deadline to individuals** | In the most expedient time possible, but **not later than 45 calendar days** following discovery of the breach. NMSA § 57-12C-6. |
| 3 | **Deadline to state AG** | If notification is required to **more than 1,000 New Mexico residents**, notify the NM AG in the most expedient time possible but not later than **45 days** after discovery. NMSA § 57-12C-10. |
| 4 | **Deadline to CRAs** | If notification is required to **more than 1,000 NM residents**, notify the major CRAs in the most expedient time possible but not later than **45 days** after discovery. NMSA § 57-12C-10. |
| 5 | **Trigger threshold** | "Personal identifying information" = name + (SSN / DL or government-issued ID / account number or credit/debit card with required access code / biometric data). Geolocation alone is **NOT** in the § 57-12C-2 trigger set. Platform verdict: **tenant_id + mission GPS + EXIF alone does NOT trigger NMSA § 57-12C-6**; same name-plus-identifier rule. |
| 6 | **Content requirements** | The notification must include: name and contact info of the notifying person; categories of PII affected (if known); date / estimated date / range of the breach (if known); a general description of the incident; toll-free numbers for CRAs and FTC; advice to review account statements. NMSA § 57-12C-6. |
| 7 | **Enforcement / penalties** | AG enforcement only; civil penalties up to $25,000 per violation OR up to $10 per instance of failed notification (capped at $150,000). NMSA § 57-12C-11. |
| 8 | **Citation URL** | <https://law.justia.com/codes/new-mexico/chapter-57/article-12c/section-57-12c-6/> (secondary source — Justia mirror, 2025 Code). New Mexico Compilation Commission primary portal also referenced. |
| 9 | **Last verified** | 2026-05-22. |

---

### 4.5 Iowa

| # | Element | Value |
|---|---|---|
| 1 | **Statute citation** | Iowa Code § 715C.1 (definitions) and § 715C.2 (breach notification) — "Personal Information Security Breach Protection". Iowa Code Chapter 715D (Iowa Consumer Data Protection Act, ICDPA, effective 2025-01-01) is the broader privacy statute and does not displace § 715C for breach mechanics. |
| 2 | **Deadline to individuals** | "In the most expeditious manner possible and without unreasonable delay" — Iowa uses **indeterminate language** with **no numeric cap**. Iowa Code § 715C.2(1). |
| 3 | **Deadline to state AG** | If notification is required to **more than 500 Iowa residents**, written notice to the Director of the Consumer Protection Division of the Iowa AG's office **within 5 business days** after notice to consumers. Iowa Code § 715C.2(8). |
| 4 | **Deadline to CRAs** | Not codified at § 715C.2; federal FACT Act applies where relevant. |
| 5 | **Trigger threshold** | "Personal information" = name + (SSN / DL or state ID / financial-account with access code / unique electronic identifier with credential / unique biometric data — fingerprint, retina, iris, etc.). Geolocation alone is **NOT** in the § 715C.1 trigger set. ICDPA (Chapter 715D) classifies "precise geolocation data" (within 1,750 ft) as sensitive data, but this is a privacy-rights designation, not a breach-notification trigger. Platform verdict: **tenant_id + mission GPS + EXIF alone does NOT trigger § 715C.2**; same name-plus-identifier rule. |
| 6 | **Content requirements** | The notification must include: description of breach; type of PII affected; contact information; advice to remain vigilant; toll-free CRA and FTC numbers. Iowa Code § 715C.2(5). |
| 7 | **Enforcement / penalties** | AG-only enforcement (no private right of action). Treated as an unlawful practice under the Iowa Consumer Fraud Act (Iowa Code § 714.16); civil penalty up to $40,000 per violation. |
| 8 | **Citation URL** | <https://www.legis.iowa.gov/docs/code/715C.2.pdf> (primary — Iowa Legislature). |
| 9 | **Last verified** | 2026-05-22. |

---

### 4.6 Indiana

| # | Element | Value |
|---|---|---|
| 1 | **Statute citation** | Ind. Code § 24-4.9-3-1 ("Disclosure of Breach"); chapter 24-4.9-3 ("Disclosure and Notification Requirements"). Notification deadline added by HEA 1341 (effective 2022-07-01). |
| 2 | **Deadline to individuals** | "Without unreasonable delay" but **not later than 45 days** after discovery of the breach. Ind. Code § 24-4.9-3-3. |
| 3 | **Deadline to state AG** | If notice is provided to one or more Indiana residents, the Indiana AG must also be notified — within the same **45-day** outer limit. Ind. Code § 24-4.9-3-1(c). |
| 4 | **Deadline to CRAs** | If notification is required to more than **1,000 Indiana residents**, CRAs must be notified without unreasonable delay. Ind. Code § 24-4.9-3-1(d). |
| 5 | **Trigger threshold** | "Personal information" = SSN; OR an individual's name in combination with (DL number / state-ID / credit-card number / financial-account number / debit-card number — the latter four requiring a security code). 2024 amendment expanded to include information collected under Indiana's age-verification law (IC 24-4-23). Geolocation and biometric data are **NOT** in the § 24-4.9-2-10 trigger set. Platform verdict: **tenant_id + mission GPS + EXIF alone does NOT trigger Ind. Code § 24-4.9**; this is the narrowest of the 10 in-scope states. |
| 6 | **Content requirements** | The statute does not codify a minimum content list as prescriptively as CA / FL; AG portal guidance directs: description of incident; type of PII; date / range of breach; mitigation steps; contact information. |
| 7 | **Enforcement / penalties** | AG-only enforcement (no private right of action). Civil penalty up to **$150,000 per deceptive act**. Ind. Code § 24-4.9-4-2. |
| 8 | **Citation URL** | <https://law.justia.com/codes/indiana/title-24/article-4-9/chapter-3/section-24-4-9-3-1/> (secondary source — Justia 2025 mirror). Indiana AG portal: <https://www.in.gov/attorneygeneral/consumer-protection-division/id-theft-prevention/security-breaches/>. |
| 9 | **Last verified** | 2026-05-22. |

---

### 4.7 New York

| # | Element | Value |
|---|---|---|
| 1 | **Statute citation** | N.Y. Gen. Bus. Law § 899-aa ("Notification; person without valid authorization has acquired private information"); also § 899-bb (data security). SHIELD Act (Stop Hacks and Improve Electronic Data Security Act, S5575B, effective 2020-03-21) substantially expanded scope. **Material 2024 amendment**: signed 2024-12-21, effective immediately, added a hard 30-day clock and an expanded "private information" definition. |
| 2 | **Deadline to individuals** | "In the most expedient time possible and without unreasonable delay" provided that such notification is **within 30 days** after the breach has been discovered (post 2024-12-21 amendment). Law-enforcement-delay exception preserved; the prior "scope-investigation" delay was **eliminated** by the 2024 amendment. |
| 3 | **Deadline to state AG / DOS / NYSP** | Concurrent notification to **three** state offices — the NY Attorney General, the NY Department of State (Division of Consumer Protection), and the NY State Police — required without numeric clock independent of the 30-day individual-notice clock (i.e., the state-offices notice tracks the individual-notice clock). For NY DFS-regulated entities (banks, insurers), a separate **72-hour** clock applies under 23 NYCRR 500.17. |
| 4 | **Deadline to CRAs** | If **more than 5,000 NY residents** are affected, notify consumer reporting agencies as to the timing, distribution, and content of the notices. § 899-aa(8)(b). |
| 5 | **Trigger threshold** | "Private information" = (a) name + (SSN / DL / financial-account with security code / biometric data — fingerprint, voiceprint, retina/iris image / username-or-email + credentials) OR (b) standalone username-or-email + credentials. Effective 2025-03-21, expanded to include medical and health-insurance information per 2024 amendment. Geolocation alone is **NOT** in the § 899-aa(1)(b) trigger set. Platform verdict: **tenant_id + mission GPS + EXIF alone does NOT trigger § 899-aa**; same name-plus-identifier rule, BUT NY's broad biometric trigger means that any platform handling of facial imagery or voice recordings (e.g. operator audio annotations attached to a mission) materially raises the trigger surface. |
| 6 | **Content requirements** | Notice must include: contact information for the reporting entity; phone numbers / web sites of state and federal agencies that provide information regarding security breaches and identity theft; a description of the PII categories accessed; date / estimated date / range of breach. |
| 7 | **Enforcement / penalties** | AG enforcement; civil penalties of the greater of $5,000 OR up to $20 per instance of failed notification (capped at $250,000). No statutory private right of action under § 899-aa itself. |
| 8 | **Citation URL** | <https://www.nysenate.gov/legislation/laws/GBS/899-AA> (primary). |
| 9 | **Last verified** | 2026-05-22. |

---

### 4.8 Illinois

| # | Element | Value |
|---|---|---|
| 1 | **Statute citation** | 815 ILCS 530 et seq. ("Personal Information Protection Act", PIPA). The Biometric Information Privacy Act (740 ILCS 14, BIPA) is a separate biometric-data statute with its own enforcement regime; this matrix covers PIPA breach-notification mechanics only. |
| 2 | **Deadline to individuals** | "In the most expedient time possible and without unreasonable delay" — **indeterminate language, no numeric cap** for private-sector data collectors. 815 ILCS 530/10(a). |
| 3 | **Deadline to state AG** | If notification is required to **more than 500 Illinois residents**, notify the Illinois AG — concurrent with consumer notice (no separate day-count beyond the individual-notice clock). 815 ILCS 530/10(b-5). For **state agencies specifically**, a stricter **45-day** clock applies. |
| 4 | **Deadline to CRAs** | If notification is required to **more than 1,000 Illinois residents**, notify CRAs without unreasonable delay. 815 ILCS 530/12. |
| 5 | **Trigger threshold** | "Personal information" = name + (SSN / DL or state-ID / financial-account or credit/debit-card with security code / medical information / health-insurance / unique biometric data) OR standalone username-or-email + credentials. Geolocation alone is **NOT** in the 815 ILCS 530/5 trigger set. Platform verdict: **tenant_id + mission GPS + EXIF alone does NOT trigger PIPA**; same name-plus-identifier rule. PIPA does include biometric data, so the platform's handling of any biometric ingest raises the trigger surface (relevant if substation operators' facial / fingerprint scans are co-located with platform data). |
| 6 | **Content requirements** | Content includes: toll-free numbers and addresses for CRAs and FTC; the type of PII affected; mitigation steps. The full content list lives at 815 ILCS 530/10(a). |
| 7 | **Enforcement / penalties** | AG enforcement under the Illinois Consumer Fraud and Deceptive Business Practices Act (815 ILCS 505). Civil penalties under 815 ILCS 505/7 up to $50,000 per violation; no statutory private right of action under PIPA itself (BIPA private right of action is separate and only applies to biometric data). |
| 8 | **Citation URL** | <https://www.ilga.gov/legislation/ilcs/ilcs3.asp?ActID=2702&ChapterID=67> (primary — Illinois General Assembly). |
| 9 | **Last verified** | 2026-05-22. |

---

### 4.9 Washington

| # | Element | Value |
|---|---|---|
| 1 | **Statute citation** | Wash. Rev. Code § 19.255.010 ("Personal information — Notice of security breaches"); definitions at § 19.255.005. HB 1071 (2019) significantly expanded scope and tightened the clock effective 2020-03-01. |
| 2 | **Deadline to individuals** | "In the most expedient time possible and without unreasonable delay" — but **not more than 30 calendar days** after the breach was discovered. RCW § 19.255.010(8). Law-enforcement-delay exception preserved. |
| 3 | **Deadline to state AG** | If notification is required to **more than 500 Washington residents**, notify the Washington AG **no more than 30 days** after the breach was discovered. RCW § 19.255.010(16)(a). |
| 4 | **Deadline to CRAs** | Not codified at § 19.255.010; federal FACT Act applies. |
| 5 | **Trigger threshold** | "Personal information" — broadest of the 10 in-scope states — includes name + (SSN / DL / financial-account with security code / health-insurance ID / medical / biometric — fingerprint, voiceprint, eye retinas/irises / student or military or **passport** ID number / electronic signature / username-or-email + credentials) OR standalone username-or-email + credentials. Geolocation alone is **NOT** in the § 19.255.005 trigger set even after the 2019/2020 expansion. Platform verdict: **tenant_id + mission GPS + EXIF alone does NOT trigger § 19.255.010**, BUT Washington's inclusion of passport / military / student ID and broad biometric coverage materially expands what counts as a triggering co-presence vs. TX / IN. Operator passport scans, military-base-issued IDs, or biometric badge data co-located with platform data **does** trigger. |
| 6 | **Content requirements** | § 19.255.010(15) codifies a mandatory content list: name and contact info of the reporting entity; description of categories of PII affected; toll-free CRA / FTC numbers; identity-theft information; description of how the notice was provided to the consumer. |
| 7 | **Enforcement / penalties** | AG enforcement under the Consumer Protection Act (RCW 19.86); **private right of action** under RCW 19.255.040 — Washington is one of only a small number of states with an explicit private right of action for breach-notification failures. Damages: actual damages plus injunctive relief; treble damages possible under the underlying CPA. |
| 8 | **Citation URL** | <https://app.leg.wa.gov/rcw/default.aspx?cite=19.255.010> (primary — Washington Legislature). |
| 9 | **Last verified** | 2026-05-22. |

---

### 4.10 Florida

| # | Element | Value |
|---|---|---|
| 1 | **Statute citation** | Fla. Stat. § 501.171 ("Security of confidential personal information"). Florida Information Protection Act (FIPA, effective 2014-07-01, materially amended by Chapter 2023-201 to expand the definition of "personal information"). Florida Digital Bill of Rights (FDBR, effective 2024-07-01) is separate. |
| 2 | **Deadline to individuals** | "As expeditiously as practicable and without unreasonable delay" but **no later than 30 days** after determination of a breach or reason to believe a breach occurred. Fla. Stat. § 501.171(4)(a). A **15-day extension** is available where the covered entity provides good cause for delay in writing to the Florida Department of Legal Affairs within the original 30-day window — making the absolute outer limit 45 days. |
| 3 | **Deadline to state AG / DLA** | If the breach affects **500 or more Florida residents**, notice to the Florida Department of Legal Affairs as expeditiously as practicable but **not later than 30 days** after determination (15-day extension available on the same conditions). Fla. Stat. § 501.171(3)(a). |
| 4 | **Deadline to CRAs** | If the breach affects **more than 1,000 Florida residents at a single time**, notify CRAs without unreasonable delay. Fla. Stat. § 501.171(6). |
| 5 | **Trigger threshold** | "Personal information" under § 501.171(1)(g): name + (SSN / DL or state-ID / financial-account with credentials / medical / health-insurance / **biometric** — as defined at § 501.702 — OR ANY INFORMATION REGARDING AN INDIVIDUAL'S GEOLOCATION) OR standalone username-or-email + credentials. The 2023 amendment (Ch. 2023-201) **explicitly added geolocation** to the personal-information definition. Platform verdict: **YES — FLORIDA IS THE OUTLIER**. A TerranovaDrones breach involving a name (operator, farmer, sole-proprietor) co-located with GPS coordinates may qualify under Fla. Stat. § 501.171's geolocation prong. tenant_id alone is still pseudonymous, but the combination of a real-name field anywhere in the breach scope + mission GPS qualifies as "personal information" under § 501.171(1)(g) since 2023. This is the single most material divergence in the 10-state matrix. |
| 6 | **Content requirements** | Notice to individuals must include: date / range of breach; description of PII categories; description of incident; whether notification was delayed by law enforcement; toll-free CRA / FTC numbers. AG notice must additionally include: synopsis of events; number of FL residents affected; services offered to affected; copy of the consumer notice; contact information for further communication. Fla. Stat. § 501.171(3)(b). |
| 7 | **Enforcement / penalties** | AG enforcement under § 501.171(9) as an unfair / deceptive trade practice under Fla. Stat. Ch. 501 Part II. **No private right of action** under FIPA. Civil penalties: **$1,000 per day** up to 30 days; thereafter **$50,000 per 30-day period** up to 180 days; if violation continues past 180 days, **up to $500,000**. Florida has the highest cap of the 10 in-scope states. |
| 8 | **Citation URL** | <https://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0500-0599%2F0501%2FSections%2F0501.171.html> (primary — Florida Legislature). |
| 9 | **Last verified** | 2026-05-22. |

---

## 5. Comparative summary

### 5.1 Deadlines to affected individuals — compact view

| State | Deadline to individuals | Statute |
|---|---|---|
| Texas | **60 days** | Tex. Bus. & Com. Code § 521.053 |
| California | **30 days** (effective 2026-01-01 under SB 446) | Cal. Civ. Code § 1798.82 |
| Colorado | **30 days** | Colo. Rev. Stat. § 6-1-716 |
| New Mexico | **45 days** | NMSA § 57-12C-6 |
| Iowa | "Most expeditious manner possible" — no numeric cap | Iowa Code § 715C.2 |
| Indiana | **45 days** | Ind. Code § 24-4.9-3-3 |
| New York | **30 days** (effective 2024-12-21) | N.Y. Gen. Bus. Law § 899-aa |
| Illinois | "Most expedient time possible" — no numeric cap | 815 ILCS 530/10 |
| Washington | **30 days** | RCW § 19.255.010 |
| Florida | **30 days** (with 15-day good-cause extension → 45 outer) | Fla. Stat. § 501.171 |

### 5.2 Patterns

- **30-day-cap club** (5 states): CA (effective 2026-01-01), CO, NY, WA, FL.
- **45-day-cap club** (2 states): NM, IN.
- **60-day-cap club** (1 state): TX.
- **Indeterminate language** (2 states): IA, IL.

### 5.3 AG notification clocks

- **5 business days after consumer notice** (above 500 affected): IA.
- **30 days after determination** (with resident-count thresholds): TX (≥250), CO (≥500), WA (≥500), FL (≥500).
- **45 days after discovery** (above 1,000): NM.
- **Concurrent with consumer notice** (above 500): IL.
- **Three-office notice** (AG + DOS + NYSP) tracking the 30-day individual clock: NY.
- **Concurrent with consumer notice** (any breach with consumer notice): IN.
- **15 days after consumer notice** (above 500, effective 2026-01-01 under SB 446): CA.

### 5.4 Private right of action

- **Explicit private right of action** for breach-notification failures: WA (RCW 19.255.040).
- **Narrow private right of action** under a sister statute: CA (CCPA § 1798.150 for breach of a sub-set of personal-information types where reasonable security was not implemented).
- **AG-only enforcement** (no private right of action): TX, CO, NM, IA, IN, NY, IL, FL.

### 5.5 Geolocation as a trigger

- **YES** (geolocation can trigger when co-located with a real-name field): **FL** (only state of the 10 in scope, since the 2023 amendment).
- **NO** (geolocation alone or geolocation + tenant_id is not a trigger): TX, CA, CO, NM, IA, IN, NY, IL, WA. (Several of these — CA, CO, IA — designate "precise geolocation" as **sensitive data** under their privacy-rights statutes, but that is a privacy-rights gate, not a breach-notification trigger.)

---

## 6. TerranovaDrones-specific risk verdict

A typical TerranovaDrones data breach contains: tenant_id (pseudonymous
under the platform's pseudonymisation module from the fifth follow-up
in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`); mission
GPS coordinates; operator EXIF data (which may or may not include
operator name depending on the camera / mission configuration); and
domain-specific detection artefacts (methane plume images, panel
thermal images, substation thermography, NDVI rasters). The matrix
verdict on whether each in-scope state's regime fires on this exposure
profile **as-is** (without co-presence of a name + SSN/DL/credential
combination):

| State | Triggered by "tenant_id + GPS + EXIF" alone? | Notes |
|---|---|---|
| Texas | **NO** | Trigger requires name + SSN / DL / financial / biometric. Pseudonymous tenant_id and GPS do not satisfy. |
| California | **NO** | Same name-plus-identifier rule. Note CCPA "precise geolocation" designation is a privacy-rights matter, not a § 1798.82 breach trigger. |
| Colorado | **NO** | Same name-plus-identifier rule. |
| New Mexico | **NO** | Same name-plus-identifier rule. |
| Iowa | **NO** | Same name-plus-identifier rule. |
| Indiana | **NO** | Narrowest trigger set (no biometric, no geolocation, no health). |
| New York | **NO** | Same name-plus-identifier rule. **Caveat**: if a mission includes any facial or voice biometric (e.g. crew audio recordings), trigger fires under § 899-aa(1)(b)(ii) biometric prong. |
| Illinois | **NO** | Same name-plus-identifier rule. **Caveat**: BIPA separately governs biometric data with its own private right of action. |
| Washington | **NO** | Same name-plus-identifier rule. **Caveat**: passport / military ID inclusion materially expands co-presence triggers. |
| Florida | **YES** | Only outlier. Since the 2023 amendment, § 501.171(1)(g) includes geolocation. If ANY real-name field is co-present anywhere in the breach scope — including operator EXIF "Author" / "Copyright" tags, farmer billing records co-mingled with mission data, sole-proprietor utility-customer names — the geolocation prong fires. |

**Cross-state summary**: **9 NO, 1 YES** for a stripped-down
tenant_id-and-GPS-only breach. **All 10 YES** for any breach where a
name + SSN/DL/financial/biometric is present in the exposure scope
(the realistic case for an operator-laptop loss per
`compliance/runbooks/incident_response.md` §C.5, which typically
co-locates a Windows user profile, operator payroll records, and
tenant data on the same device).

### 6.1 Pseudonymisation safe-harbour caveat

The platform's masking module (fifth follow-up in
`docs/compliance/regulatory-threshold-audit-2026-05-22.md`) provides
SHA-256 pseudonymisation of `tenant_id` and reviewer fields. **Whether
this pseudonymisation qualifies for any state's encryption / redaction
safe harbour is statute-specific**:

- **TX § 521.053**: safe harbour applies only to data that is
  "encrypted" — i.e. cryptographically reversible only with a key.
  SHA-256 hashing is a one-way function and likely qualifies as
  encryption-equivalent under TX's broad reading, but no Texas case
  has squarely held this.
- **CA § 1798.82**: safe harbour applies to "encrypted" data; explicit
  carve-out where the encryption key was also compromised. Same TX
  analysis applies.
- **CO § 6-1-716**: safe harbour for "encrypted" data; key-compromise
  carve-out.
- **NM § 57-12C-2**: explicit statutory definition of "encrypted" as
  "rendered unusable, unreadable, or indecipherable through a security
  technology or methodology generally accepted in the field of
  information security." SHA-256 pseudonymisation arguably qualifies.
- **IA § 715C.1**: safe harbour for "encrypted, redacted, or otherwise
  altered by any method or technology in such a manner that the
  personal information is unreadable."
- **IN § 24-4.9-2-2**: safe harbour for "encrypted" data with the same
  key-compromise carve-out.
- **NY § 899-aa**: safe harbour limited to "encrypted" data, but
  expressly extends to "data the entity has rendered into a form that
  cannot be reverse engineered" under SHIELD Act 2019 amendments —
  most explicit pseudonymisation-friendly language of the 10 states.
- **IL 815 ILCS 530/5**: safe harbour for "encrypted or redacted"
  data; key-compromise carve-out.
- **WA § 19.255.010**: safe harbour for data that is "secured by
  encryption or any other method or technology that renders the
  personal information unreadable, unusable, or undecipherable."
  Pseudonymisation-friendly.
- **FL § 501.171**: safe harbour for "encrypted, secured, or modified
  by any other method or technology that removes elements that
  personally identify an individual or that otherwise renders the
  information unusable." Pseudonymisation-friendly **but** the 2023
  geolocation amendment broadens the trigger surface enough that
  state-by-state counsel review is warranted before relying on the
  safe harbour for a FL exposure.

**Counsel sign-off is required per tenant before relying on
pseudonymisation as a safe-harbour defense.** The matrix does not
opine on whether the platform's specific SHA-256 implementation
satisfies the encryption / redaction standards of any given state.

---

## 7. Cross-references

- `compliance/runbooks/incident_response.md` §C.1-C.6 — incident-
  response procedures for data-security incidents that reference this
  matrix for state-law clocks.
- `compliance/agreements/data_processing_addendum_template.md` §6 / §8
  — references this matrix for the state-law breach-notification
  framework.
- `compliance/jurisdictions/us_state_examples.md` — broader state
  regulatory landscape (ag privacy, utility commission rulings,
  methane rules); breach-notification matters now live in THIS file.
- `compliance/audit_log_retention.md` — retention class for incident-
  response records (7-year) and audit-log entries (10-year) that are
  the evidentiary backbone of a defensible state-AG notification.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md` "Sixth
  follow-up" — the parent audit that closed the `<verify>` placeholder.

## 8. Change log

| Version | Date | Author | Summary |
|---|---|---|---|
| v1.0 | 2026-05-22 | `compliance` agent | Initial matrix. 10 in-scope states (TX, CA, CO, NM, IA, IN, NY, IL, WA, FL) verified against primary sources where available; secondary sources cited where the legislature's portal was unavailable or older than the most recent material amendment. Closes the `<verify>` placeholders in `compliance/runbooks/incident_response.md` §C.5 and the generic state-law boilerplate in `compliance/agreements/data_processing_addendum_template.md` §6 / §8. |
