# Incident Response Runbook — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-22 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead (primary first-responder for cyber/data); per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Compliance agent | `compliance` (Anthropic Claude Code agent persona) |
| Authoring trigger | `compliance/frameworks/soc2_type_ii_scope.md` "Known gaps" §3; `docs/compliance/regulatory-threshold-audit-2026-05-22.md` follow-up |
| Review cadence | Annual minimum; after every P1 incident; after every P2 incident; after any material regulatory change |

## 1. Header

### 1.1 Purpose

This runbook is the authoritative incident-response procedure for the
TerranovaDrones Inspection Platform. It tells an operator (and the
operator's IT / sales-engineering / compliance staff) exactly what to do
when something goes wrong — a flight emergency, a missed regulatory
detection, a data exposure, a regulator inquiry, a software fault.

### 1.2 Scope

This runbook covers incidents touching:

- Any of the four operational domains: **methane (oil & gas)**,
  **solar (PV thermography)**, **substation (NERC CIP)**, **agriculture
  (CIPSEA-aligned)**.
- **Per-tenant data** of any classification (`public`, `internal`,
  `client-confidential`, `BCSI`, `CEII`, `farmer_confidential`,
  `aggregated_anonymized`).
- **Regulator-anchored thresholds** (EPA OOOOb super-emitter 100 kg/hr;
  PHMSA Part 191 incident volume; NETA MTS-2019 critical-tier severity;
  IEC TS 62446-3 acquisition gates).
- **Flight operations** under 14 CFR Part 107, including BVLOS / OOP /
  night-ops waiver scope.

### 1.3 Audience

- **Drone operator** (Remote Pilot in Command — RPIC) — first responder
  for in-flight and on-site incidents.
- **Operator's IT team** — second responder for cyber / data / endpoint
  incidents. The platform has no dedicated SOC; the operator's IT is
  the platform's cyber incident-response capability.
- **Sales engineering / compliance lead** — customer-notification and
  regulator-inquiry workflow.
- **Executive sponsor** — P1 escalation point and external-communication
  approver.

### 1.4 Applicability statement

Applies to any incident touching the four operational domains, per-tenant
data of any classification, regulator-anchored thresholds, or flight
operations. Where the platform's capability ends and the operator's IT
environment begins (Windows laptop, IdP, storage destination,
network), the runbook is explicit about the boundary and points to the
operator's own incident-response process for those layers.

### 1.5 Cross-references to the documents that name this runbook

This runbook closes the following named gaps:

| Source document | Reference | Gap closed |
|---|---|---|
| `compliance/frameworks/iso_27001_control_map.md` | A.16.1.1 (Incident management responsibilities and procedures) | "Partial — runbook not yet authored" → Implemented |
| `compliance/frameworks/soc2_type_ii_scope.md` | CC9 (Risk mitigation); "Known gaps" §3 | "No formal incident-response runbook" → authored |
| `compliance/questionnaires/caiq_v4_response_template.md` | SEF-01 (Is there a documented incident-response plan?); SEF-03 | "Partial" → references this file |
| `compliance/questionnaires/sig_lite_response_template.md` | C.1.1 (Is there an incident-response plan?) | "Partial" → references this file |
| `compliance/agreements/data_processing_addendum_template.md` | §8 (Incident response) | "TODO link once authored" → linked to this file |

### 1.6 Related platform documents

- `compliance/audit_log_retention.md` — retention matrix for the
  audit-trail preservation step in every per-incident sub-section.
- `compliance/jurisdictions/us_federal.md` — regulator-specific
  citations referenced throughout §3.
- `compliance/runbooks/postmortem_template.md` — the postmortem
  template referenced from every "Postmortem trigger" row.

---

## 2. Incident severity classification

**Real-time alerting is documented separately in
`compliance/frameworks/monitoring_activities.md` §5 alert-rule
library** (six starter rules — NERC CIP classification change /
Critical CVE / Rejected detection in deliverable / BCSI or CEII via
Prohibited channel / Pipeline failure during P1/P2 window / Cloud
sub-service enabled without DPA — each routing into the IR runbook
sections below). This section documents the response procedure
*after* the alert fires; the monitoring framework documents the
alert rules that fire.

**Vendor-breach incidents** enter via the supplier-relationships
framework §4.2 vendor-breach-monitoring step + IR runbook §C.6
(credential compromise) / §E.5 (vendor SDK breakage), as
appropriate. See `compliance/frameworks/supplier_relationships.md`
for the 15-category supplier inventory + the per-category quarterly
review cadence.

Three tiers. Times below are wall-clock from the moment the operator
*detects* the incident, not the moment it began.

| Tier | Definition | Response begins | Written report | Notification |
|---|---|---|---|---|
| **P1 — Critical** | Immediate threat to life, property, or environment, OR an active data breach, OR a regulator-reportable methane super-emitter while EPA OOOOb super-emitter response provisions are in effect (post 2027-01-22). Examples: in-flight emergency / flyaway, active collision, methane release exceeding the 100 kg/hr threshold, ongoing exfiltration of BCSI, NERC CIP-008-6 Reportable Cyber Security Incident. | Within **15 minutes** of detection | Within **24 hours** | On-call notified immediately; executive sponsor within 1 hour |
| **P2 — High** | Regulator-reportable but not life-threatening. Examples: post-incident discovery of a missed defect that subsequently caused a regulatory event; BCSI / CEII disclosure to an unauthorised party; lost laptop containing customer detection artefacts; credential compromise; cross-tenant data leak. | Within **4 hours** of detection | Within **24 hours** | On-call within 1 hour; executive sponsor within 4 hours |
| **P3 — Moderate** | Containable internal incident with no regulator exposure. Examples: corrupted `analysis/*_detections.json`; scaffold-tagged record surfaced to customer in error; `model_version` drift detected post-publish; CI invariant suite failure on the operator's laptop. | Within **1 business day** | Postmortem within **1 week** | Internal email; compliance lead notified at postmortem |

### 2.1 On-call capacity — honest statement

The platform today is a **single-laptop-per-operator** tool. There is
**no dedicated 24/7 on-call rotation, no PagerDuty, no SOC, no NOC**.
"On-call" everywhere in this runbook means the operator team itself —
typically the RPIC, the operator's IT contact, and the platform owner
(see `<TODO: assign>` in the document control section). For a small
operator, weekend / night response is **best-effort**, not guaranteed.
The runbook intentionally does **not** assert response SLAs the
platform cannot meet. The P1 "15-minute response" target is a goal,
not a contractual SLA. Where a regulator-set deadline is short
(NERC CIP-008-6 "1 hour to determine and notify E-ISAC"), the runbook
calls out that gap explicitly so it does not get treated as
already-handled.

**Business-continuity recovery procedures are documented separately
in `compliance/runbooks/business_continuity_plan.md`** (BCP one-pager,
v1.0 2026-05-22). The BCP picks up where this IR runbook hands off:
the IR runbook handles containment + breach notification; the BCP
handles recovery of work product (per-deliverable-class RTO/RPO,
laptop-loss procedure, vendor-SDK contingency, network-outage
contingency, drill cadence). For C.5 (lost/stolen laptop) and E.5
(vendor SDK breakage) the two documents run in parallel.

**Audit log as the platform's continuous monitoring surface (added
2026-05-22)**: The structured audit log at
`<site_dir>/analysis/audit_log.jsonl` is the platform's continuous
monitoring surface. Every pipeline run, quality gate, publishability
decision, deliverable write, and review-state change is recorded as a
structured JSON event in this file. For incidents discovered after-hours,
operators replay the audit log to reconstruct the timeline:

```powershell
# Tail the audit log during an active incident
.\bin\tnv-audit-tail.ps1 -SiteDir sites\<slug>-<date>

# Filter to only error/critical events
.\bin\tnv-audit-tail.ps1 -SiteDir sites\<slug>-<date> -EventType pipeline.run_failed
```

The audit log is append-only and cannot be modified by the pipeline.
It is the first artifact to pull during investigation (step 4 of every
per-incident runbook above). The `tnv/audit_log.py::read_events()`
function is available for programmatic replay with filtering by
event_type, domain, severity, and time range. The log's retention
follows the 10-year policy in `compliance/audit_log_retention.md`.
Note: this is a local per-site file, not a centralised SIEM. SIEM
aggregation across sites remains an operator-side responsibility.

---

## 3. Per-incident runbooks

Each sub-section below uses the same nine-row structure:

1. **Detection signal**
2. **Severity**
3. **Containment (first 15 min for P1)**
4. **Investigation (first 4 hours)**
5. **Notification chain**
6. **Regulatory reporting**
7. **Recovery actions**
8. **Audit-trail preservation**
9. **Postmortem trigger**

### A — Flight operations

#### A.1 Flyaway (aircraft beyond C2 link, beyond visible range, uncommanded flight)

1. **Detection signal** — RPIC observes the aircraft (a) breach the
   geofenced operating area; (b) fail to respond to inputs; (c) leave
   visual line of sight while still appearing to hold altitude /
   heading inconsistent with the mission plan.
2. **Severity** — **P1**. Treat as in-flight emergency until recovered
   or located.
3. **Containment (first 15 min)** —
   - Attempt last-resort C2 commands: Return-to-Home, motor cutoff,
     parachute deploy (if equipped).
   - Visually track and note last-known position (lat / lon / alt /
     heading) immediately in writing or voice memo.
   - Clear ground personnel from any predicted impact area.
   - If the aircraft is over people or moving toward populated areas,
     call 911 / local emergency services.
4. **Investigation (first 4 hours)** —
   - Pull telemetry logs from the controller and the flight log
     (DJI / Autel / vendor-specific path) — preserve raw `.DAT` /
     `.txt` log files unmodified.
   - Capture screenshots of LAANC authorisation and waiver scope.
   - Photograph the launch site, conditions, and any recovered debris.
   - If aircraft is unrecovered, contact local law enforcement to
     log a found-aircraft request and search the predicted-impact
     area.
5. **Notification chain** —
   - RPIC → operator IT contact → platform owner → tenant POC
     (within 1 hour, even if no damage is yet known).
   - Insurer — within 24 hours.
   - Executive sponsor for P1.
6. **Regulatory reporting** —
   - **FAA 14 CFR § 107.9 Safety event reporting**: within
     **10 calendar days** if the event involves (a) serious injury or
     loss of consciousness to any person, OR (b) damage to property
     other than the aircraft in excess of **$500** (cost to repair or
     fair market value, whichever is lower). Reportable via the FAA
     Regional Operations Center, online, or by telephone.
     [14 CFR 107.9 (eCFR)](https://www.ecfr.gov/current/title-14/chapter-I/subchapter-F/part-107/subpart-A/section-107.9).
   - **NTSB 49 CFR Part 830**: "immediately, by the most expeditious
     means available," if the event meets the unmanned aircraft
     **accident** definition — i.e. death / serious injury OR the
     aircraft holds an airworthiness certificate AND sustains
     substantial damage. NTSB Response Operations Center
     **844-373-9922** or **202-314-6290**.
     [49 CFR Part 830 (eCFR)](https://www.ecfr.gov/current/title-49/subtitle-B/chapter-VIII/part-830).
   - Form **NTSB 6120.1** (Pilot/Operator Accident/Incident Report) due
     within 10 days if NTSB-reportable.
7. **Recovery actions** — Replace airframe, recalibrate any sensors
   on the replacement, re-test the geofence configuration, and
   re-confirm the mission plan with the tenant before the next flight
   at that site.
8. **Audit-trail preservation** — Per `compliance/audit_log_retention.md`:
   - Flight log + telemetry: **3-year** mission-record retention class.
   - Incident response records: **7-year** retention class.
   - Any audit-log entries with `event_type = "incident"`: **10-year**
     retention class.
   - Snapshot: `missions/<site>/<mission_id>/flight_logs/*`, the
     mission's `manifest.json`, LAANC authorisation receipt, waiver PDF.
9. **Postmortem trigger** — Always required for P1. Use
   `compliance/runbooks/postmortem_template.md`. Include the FAA /
   NTSB submission references in the postmortem's regulator-
   communication log.

#### A.2 Lost-link (C2 link interrupted; aircraft executes its programmed Lost-Link procedure)

1. **Detection signal** — RPIC controller shows "RC signal lost" /
   "no link" while the aircraft is still in flight.
2. **Severity** — **P2** if the aircraft executes its programmed
   Lost-Link procedure (Return-to-Home / hover / land) and is
   recovered safely. **P1** if the Lost-Link procedure fails or the
   aircraft does not return — escalates to a Flyaway (A.1).
3. **Containment (first 15 min)** —
   - Move to a position where line-of-sight can be re-established;
     wait for the aircraft to execute its programmed Lost-Link
     behaviour.
   - Notify any nearby manned-aviation traffic if relevant (CTAF in
     uncontrolled airspace).
4. **Investigation (first 4 hours)** —
   - Pull RC and aircraft logs; identify the duration of the link loss
     and any auto-actions taken.
   - Check for environmental causes (RF interference, signal
     obstruction, battery depletion at the controller).
5. **Notification chain** —
   - RPIC → operator IT contact (RF interference may be operator-
     site-specific).
   - If the lost-link occurred in controlled airspace: notify the
     LAANC USS that authorised the flight.
6. **Regulatory reporting** — Only if the lost-link escalates to a
   flyaway or causes an accident (see A.1). A clean lost-link with
   normal Return-to-Home recovery is not by itself reportable.
7. **Recovery actions** — Re-pair the controller; rerun a known-good
   short test flight before resuming the mission. Note RF environment
   anomalies in `missions/<site>/<mission_id>/flight_logs/notes.md`.
8. **Audit-trail preservation** — Mission flight log; 3-year retention.
9. **Postmortem trigger** — Only if escalated to P1.

#### A.3 Near-miss with crewed aircraft

1. **Detection signal** — RPIC visually observes a crewed aircraft
   closer than the threshold for safe separation (operator-set,
   typically 500 ft horizontal / 100 ft vertical) OR a manned-aviation
   complaint reaches the operator after the fact.
2. **Severity** — **P1** if reported during flight; **P2** if surfaced
   post-flight.
3. **Containment (first 15 min)** —
   - Immediately yield right-of-way: descend, move laterally away
     from the manned aircraft's track, land if necessary
     (14 CFR § 107.37 right-of-way rule).
   - Note time, aircraft type, registration if visible, heading.
4. **Investigation (first 4 hours)** —
   - Pull flight log + LAANC + waiver evidence.
   - Cross-check ADS-B / FlightAware for nearby manned traffic at the
     time and altitude.
5. **Notification chain** —
   - RPIC → platform owner → tenant POC → insurer.
   - If the near-miss occurred near an airport or in controlled
     airspace: notify the ATC facility that controls that airspace
     and the LAANC USS.
6. **Regulatory reporting** —
   - Voluntary reporting to the **FAA ASRS** (Aviation Safety Reporting
     System) at <https://asrs.arc.nasa.gov/> is encouraged.
   - 14 CFR § 107.9 only if the near-miss resulted in injury or > $500
     property damage.
   - NTSB Part 830 if any aircraft sustained substantial damage.
7. **Recovery actions** — Review the airspace-deconfliction step in
   the pre-flight checklist; if the near-miss happened in a corridor
   the waiver covers, re-examine the waiver scope with `flight-ops`.
8. **Audit-trail preservation** — Flight log + screenshots of LAANC /
   ADS-B; 3-year mission record + 7-year incident record.
9. **Postmortem trigger** — Required.

#### A.4 Collision with infrastructure (substation, pipeline, solar array)

1. **Detection signal** — RPIC observes the impact; OR ground crew /
   tenant facility staff report contact with energised / pressurised
   asset.
2. **Severity** — **P1** if the contact is with energised electrical
   infrastructure or a pressurised pipeline asset; otherwise **P2**.
3. **Containment (first 15 min)** —
   - **Do not approach** the impact site if the asset is energised /
     pressurised. Substations: minimum approach distances per
     **29 CFR § 1910.269 Table R-6** apply.
   - Clear all personnel to a safe distance.
   - Notify the tenant's control room immediately so they can
     de-energise / isolate the affected bay or section.
   - If fire / smoke / arcing observed → call 911.
4. **Investigation (first 4 hours)** —
   - Coordinate with the tenant's incident commander; do not enter
     the substation / ROW without tenant escort.
   - Photograph the impact from a safe distance.
   - Preserve telemetry up to and including the moment of impact.
5. **Notification chain** —
   - RPIC → tenant control room → platform owner → insurer →
     executive sponsor (all within 1 hour for energised contact).
   - For substation: if the tenant suspects a BES Cyber System
     impact, the tenant must initiate its own CIP-008-6 process
     (see C.1).
6. **Regulatory reporting** —
   - **FAA § 107.9 / NTSB Part 830**: as in A.1 if injury or > $500
     damage thresholds are met.
   - For a **pipeline-asset** collision releasing gas: tenant must
     report to PHMSA under **49 CFR § 191.5** within **1 hour**
     of confirmed discovery. National Response Center
     **800-424-8802**. [49 CFR 191.5 (eCFR)](https://www.ecfr.gov/current/title-49/subtitle-B/chapter-I/subchapter-D/part-191/section-191.5).
     The 30-day written follow-up uses **PHMSA F 7100.2** per
     **49 CFR § 191.15**. The platform's role is to preserve evidence;
     the tenant operator is the regulated reporter.
   - For a **substation-asset** collision: tenant must determine
     whether it meets the **NERC Event Analysis Process** reportable
     event threshold; platform supports tenant by preserving evidence.
7. **Recovery actions** — Stand down all flights at the site until the
   tenant's safety review clears resumption. Update the site clearance
   file (`clearances/<site>.yaml`) with any new restrictions.
8. **Audit-trail preservation** —
   - All telemetry up to impact: 7-year incident record.
   - Substation-classified imagery from the mission: per CIP-011 /
     CIP-008 schedule, **6-year** access-log retention.
   - Pipeline imagery: 7-year platform default; tenant may extend.
9. **Postmortem trigger** — Always required for P1.

#### A.5 Unauthorized airspace entry (Class B/C/D incursion)

1. **Detection signal** — LAANC USS alert; tenant facility / airport
   noise complaint; RPIC observation post-flight that mission track
   exited authorised polygon.
2. **Severity** — **P2** by default; **P1** if the incursion occurred
   during an active TFR or restricted area.
3. **Containment (first 15 min)** — Land immediately. Do not relaunch
   until airspace authorisation is reconfirmed.
4. **Investigation (first 4 hours)** —
   - Extract the actual flight track from telemetry and overlay on the
     LAANC authorisation polygon.
   - Identify whether the incursion was a planning error, a GPS drift,
     or a manual deviation.
5. **Notification chain** —
   - RPIC → platform owner → LAANC USS.
   - If incursion was into a TFR, restricted area, or near a
     manned-aircraft track: notify the FAA Regional Operations Center.
6. **Regulatory reporting** —
   - **14 CFR Part 107 deviations** (§ 107.21 emergency deviation
     reporting): a written report on request of the Administrator if
     the operator deviated under emergency provisions.
   - **14 CFR § 107.9** only if injury / property damage thresholds met.
7. **Recovery actions** — Re-verify LAANC submission and mission-plan
   geofencing; have `flight-ops` review the polygon ingestion path.
8. **Audit-trail preservation** — LAANC ref #, mission plan, actual
   telemetry track; 3-year + 7-year incident record.
9. **Postmortem trigger** — Required.

### B — Detection-output incidents

#### B.1 Missed super-emitter methane event later identified by EPA Super Emitter Program (third-party notifier)

1. **Detection signal** — EPA notifies the tenant operator of a
   super-emitter event in an area / time-window where the platform
   surveyed; OR tenant operator forwards an EPA notification asking
   "why didn't your platform detect this?".
2. **Severity** — **P2**. Not a platform safety incident but a
   defensibility-of-detection event with regulatory implications.
3. **Containment (first 15 min)** — Confirm the event coordinates,
   timestamp, and emission rate provided by EPA. Lock the relevant
   mission's `analysis/*_summary.json`, all source imagery, and the
   model artifacts referenced by that mission's `model_version` —
   do **not** delete, overwrite, or re-process.
4. **Investigation (first 4 hours)** —
   - Pull the model card for the active `model_version` on that
     mission.
   - Pull the per-detection uncertainty (1-σ) from the summary JSON.
   - Re-examine raw imagery for the location at the timestamp the EPA
     event indicates — was there a capture at that time / location?
     What did the model output and what was the publishability gate
     result?
   - If the location was outside the surveyed corridor: document the
     mission plan's coverage scope.
5. **Notification chain** —
   - Compliance lead → tenant POC (within 4 hours) → platform owner.
   - Tenant operator is the EPA-facing notifier under
     **40 CFR 60.5371b**.
6. **Regulatory reporting** —
   - **EPA OOOOb 40 CFR 60.5371b** super-emitter response: once
     notified by EPA, the **owner/operator** (the tenant) has
     **5 calendar days** to initiate an investigation and
     **15 calendar days** to submit the investigation report through
     the Super-Emitter Program Portal. Super-emitter response
     provisions become effective **2027-01-22** per the
     2025-07-31 Federal Register deadline extension.
     [40 CFR 60.5371b (eCFR)](https://www.ecfr.gov/current/title-40/chapter-I/subchapter-C/part-60/subpart-OOOOb/section-60.5371b).
   - The platform itself is **never** the regulator-facing
     notifier. The compliance hard rule (`automated submission to a
     regulator: never`) holds.
7. **Recovery actions** — File a defect ticket against the affected
   model_version; if the missed detection reflects a real model
   limitation, file a `cv-ml` review item and route through the
   model-version stage gate (`scaffold -> candidate -> shadow -> prod`).
8. **Audit-trail preservation** —
   - Mission `analysis/*_summary.json` + raw imagery: **7-year**
     EPA OOOOb supporting-evidence class.
   - Model card + training-data manifest + eval metrics: life of
     every detection backed by the model.
   - `audit_log` events for the investigation (`event_type =
     "incident"`): 10-year retention.
9. **Postmortem trigger** — Required. Address whether a model-card
   intended-use bound was exceeded and whether a public
   `extracted_intended_use_violation` flag should be added.

#### B.2 Customer challenges a delivered detection (false positive or false negative dispute)

1. **Detection signal** — Tenant emails / portals a written challenge
   referencing a specific `detection_id` or `summary.json` row.
2. **Severity** — **P3** by default; escalate to **P2** if the
   disputed detection drives a regulator action (e.g. a NETA-critical
   substation tier the tenant rejects, or a methane event a tenant
   intends to report under OOOOb).
3. **Containment (first 15 min)** — Acknowledge receipt. Tag the
   `audit_log` with a `dispute_received` annotation. Do **not** edit
   the original detection record — corrections are emitted as new
   audit-log entries referencing the disputed `event_id`.
4. **Investigation (first 4 hours)** —
   - Pull the full provenance chain: `raw_sha256`, `model_version`,
     ambient conditions, calibration freshness, `extraction_provenance`.
   - Re-run the relevant inference on the raw imagery using the same
     `model_version`; verify reproducibility.
   - For substation NETA tier disputes: re-examine the
     `severity_tier`, `reference_frame`, `phase_reference_temp_c`,
     and `load_context.load_percent` against the NETA Table 100.18
     row driving the tier (per `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
     "What still requires human regulator-side review").
5. **Notification chain** —
   - Sales engineering → tenant POC (within 1 business day) with the
     provenance pull.
6. **Regulatory reporting** — None unless the dispute escalates to a
   tenant regulator filing.
7. **Recovery actions** — If the dispute reveals a real model defect,
   route through `cv-ml` and the model-version stage gate. If the
   dispute reveals a defensible detection, document the response in
   the tenant-facing record.
8. **Audit-trail preservation** — Disputed detection record (10-year
   classification-change retention if classification involved); dispute
   correspondence (7-year incident retention).
9. **Postmortem trigger** — Required if the dispute leads to a
   model-version retraction or a classification change.

#### B.3 Scaffold/candidate-tagged record accidentally surfaced to customer despite the publishability gate

1. **Detection signal** — Tenant reports receiving an output flagged
   `scaffold` / `candidate` / `shadow`; OR the operator's own
   pre-delivery review notices it; OR the publishability gate logs
   show an override.
2. **Severity** — **P2**. Violation of working agreement #4 and the
   publishability hard rule.
3. **Containment (first 15 min)** —
   - Withdraw the deliverable from the tenant (request deletion /
     return).
   - Lock the source `analysis/*_summary.json` and the build pipeline
     that produced it.
4. **Investigation (first 4 hours)** —
   - Determine how the non-`-prod` `model_version` passed the
     publishability gate (`_is_publishable_model_version` in
     `tnv/<domain>.py`).
   - Pull the `audit_log` `model_promote` and `export` event chain.
5. **Notification chain** —
   - Compliance lead → tenant POC → platform owner (within 4 hours).
6. **Regulatory reporting** — None directly. Becomes a feeder
   incident for B.1 if the affected detection turns out to have been
   regulator-relevant.
7. **Recovery actions** — Re-issue the deliverable with a `-prod`
   `model_version`. Patch the publishability gate; add a pytest
   invariant case if the bypass was caused by a code path not
   currently exercised in `tests/test_invariants.py`.
8. **Audit-trail preservation** — Both the original (non-`-prod`) and
   the re-issued (`-prod`) summary JSONs; `audit_log` chain; 10-year
   classification-change retention for the publishability-gate event.
9. **Postmortem trigger** — Always required.

#### B.4 Model_version drift detected post-publish

1. **Detection signal** — A delivered `summary.json` references a
   `model_version` checkpoint that has since been **retracted** in
   `ml/inference/<domain>/_version.py`'s `MODEL_VERSION_REGISTRY`,
   OR the model card has been superseded.
2. **Severity** — **P2** if a retraction is involved (suggests known
   defect); **P3** if only a supersession (newer-better model exists
   but the older one is not defective).
3. **Containment (first 15 min)** — Identify all tenant deliverables
   referencing the affected `model_version`. Lock them.
4. **Investigation (first 4 hours)** —
   - Pull the retraction / supersession ADR.
   - Determine whether any tenant decision was made on the affected
     deliverables (a published regulator submission, a maintenance
     work order, a warranty claim).
5. **Notification chain** —
   - Compliance lead → affected tenant POCs (within 1 business day).
6. **Regulatory reporting** — None directly; becomes a feeder
   incident for B.1 / D.x if any tenant submission was affected.
7. **Recovery actions** — Re-run the affected deliverables under the
   superseding `model_version`; issue corrected deliverables with a
   pointer to the original.
8. **Audit-trail preservation** — Model card history; both versions
   of summary JSON (original + corrected); `audit_log`
   `model_promote` events. 7-year detection-record retention covers
   both.
9. **Postmortem trigger** — Required for any P2 retraction.

### C — Data security incidents

**Per-class PII context** — see
`compliance/frameworks/privacy_pii_protection.md` §2 (added
2026-05-23 twenty-third follow-up) for the 9-class PII inventory
that informs the per-incident exposure analysis. Each of the
§C.1-§C.6 incidents below maps to one or more classes from the
framework's Section 2 master table: §C.1 (BCSI disclosure) →
class 7; §C.2 (CEII disclosure) → class 8; §C.3 (farmer data
breach) → class 6; §C.4 (cross-tenant leak) → classes 4 + 5
primarily; §C.5 (lost / stolen laptop) → all 9 classes; §C.6
(credential compromise) → class 1 + 2 primarily. The framework's
Section 3 per-class lifecycle is the post-incident remediation
reference for the affected class.

**State-law clocks** — see `compliance/jurisdictions/us_state_breach_notification_matrix.md`
for the per-state breach-notification regime applicable to your
tenant's domicile. The matrix is authoritative for the 10 states
matching the platform's primary customer footprint
(TX, CA, CO, NM, IA, IN, NY, IL, WA, FL). For tenants outside this
list, escalate to operator's counsel before the first delivery.

**Trigger-surface audit cross-reference (added 2026-05-22)** — the
**determinant of which state-law clocks apply per incident** is the
per-tenant trigger-surface audit at
`compliance/audit/per_tenant_trigger_surface.md`. That audit
enumerates, per tenant, which real-name fields the platform handles
(operator EXIF Author/Copyright tags, farmer billing records,
sole-proprietor utility-customer names) and whether those co-locate
with GPS or biometric data in the platform's exposure scope. The
audit's per-state trigger matrix (§3) and pseudonymisation safe-
harbour verdict (§4) drive the Florida-FIPA / Washington-broad-PII /
NY-biometric trigger calculus for THIS tenant — without consulting
the audit, the runbook's per-state clocks below may understate or
overstate the obligation. For any incident under §C.1-C.6 below,
the first investigation step is to pull the affected tenant's audit
sign-off page from the onboarding checklist
(`compliance/audit/per_tenant_onboarding_checklist.md`) to confirm
which state clocks fire on the exposure scope.

#### C.1 BCSI inadvertent disclosure under NERC CIP-011-3

**Preventative control (added 2026-05-22)**: The platform's primary
preventative control for this incident category is the **masking
policy** configured via `site.toml [masking]`. Before delivering any
substation export to a recipient not on the CIP-004-7 authorised list,
operators should enable `redact_metadata_keys = ["bay_id", "bay_name"]`
and `coordinate_precision_m = 100` in the site's `[masking]` block.
Every export with an active masking policy emits a `data.masked` audit
event. To confirm whether a specific deliverable was masked at write
time, replay the audit log: `read_events(site_dir, event_type="data.masked")`.

**DLP egress-channel framework (added 2026-05-23)**: The platform's
authored DLP egress-channel framework at
`compliance/frameworks/data_leakage_prevention.md` (v1.0, 2026-05-23)
is the **controlling preventative artefact** for egress-side BCSI
disclosure. The framework's Section 3 (per-classification × channel
matrix) marks email (channel 1), cloud-storage shared link (channel
4), and cloud sub-service (channel 6) as **Prohibited** for BCSI /
CEII — with NERC CIP-011-3 R1 cross-referenced for each cell. The
only Permitted egress paths for BCSI are SFTP to a CIP-004-7-
authorised endpoint (channel 2), the utility's own portal (channel
3), physical media with chain-of-custody (channel 5), API / webhook
with TLS 1.3 + signed payloads + CIP-004-7-authorised recipient
(channel 7 — Restricted), and FERC eFiling for CEII-marked
submissions (channel 8). The framework's Section 4 (eight-item
pre-flight egress checklist) is the operator's mandatory pre-egress
discipline; an egress-side BCSI disclosure that arrives at this §C.1
is, structurally, a pre-flight-checklist-failure incident.

1. **Detection signal** — Operator observes BCSI-classified imagery
   in an email / shared drive / portal accessible to a principal not
   on the tenant's CIP-004-7 authorised list; OR the tenant's BCSI
   monitoring tooling alerts; OR the recipient self-reports.
2. **Severity** — **P1** if the disclosure is to a clearly
   unauthorised external party; **P2** if to an internal-but-not-
   CIP-authorised party.
3. **Containment (first 15 min)** —
   - Recall / revoke access to the disclosed artefact (delete the
     email, revoke the share link, remove from the shared drive).
   - Confirm in writing with the recipient that they have not
     forwarded / printed / cached the material.
   - Tag the affected `detection_id`s with a `bcsi_disclosure` audit
     event.
4. **Investigation (first 4 hours)** —
   - Pull the `audit_log` chain for every `access` and `export` event
     on the affected resource. **Check for `data.masked` events**: if
     a `data.masked` event exists for the deliverable path with
     `redact_metadata_keys` containing `bay_id` / `bay_name` and a
     non-null `coordinate_precision_m`, the location and bay topology
     were protected at export time, which materially reduces the
     exposure scope.
   - Identify the principal who shared, the channel, and the recipient.
   - Cross-reference `compliance/agreements/<tenant>.yaml` (BCSI
     handling agreement) and `clearances/<site>.yaml` to confirm the
     authorised list.
5. **Notification chain** —
   - Operator IT contact → tenant CIP compliance officer → platform
     owner → compliance lead → executive sponsor (within 1 hour for
     P1; 4 hours for P2).
   - Tenant determines whether the event is a Reportable Cyber
     Security Incident under CIP-008-6.
6. **Regulatory reporting** —
   - **NERC CIP-008-6 R4**: if the tenant determines the event is a
     **Reportable Cyber Security Incident**, the tenant must notify
     the **E-ISAC** within **1 hour** of that determination
     (preliminary notice — phone, email, or web-based; does not need
     to be a complete report). Reporting is the tenant's obligation;
     the platform provides supporting evidence.
     [CIP-008-6 (NERC)](https://www.nerc.com/pa/Stand/Reliability%20Standards/CIP-008-6.pdf).
   - **Honest gap**: the platform's single-laptop posture cannot
     guarantee a within-1-hour evidence delivery to a tenant at a
     weekend / night. The audit log is captured continuously and the
     evidence is preserved; what's best-effort is the *human*
     response to a tenant phone call.
7. **Recovery actions** — Re-run the access-control review for the
   affected tenant; if the disclosure happened via the operator's
   transport channel (email, USB), update the operator's policy for
   that channel. Going forward, ensure the site's `[masking]` block
   is configured before generating deliverables for non-CIP-004-7
   recipients.
8. **Audit-trail preservation** —
   - Affected detection records (BCSI): per CIP-011-3 retention,
     platform default **3-year** minimum; tenant may extend.
   - Access log: NERC CMEP **6-year** retention class.
   - Incident response record: **7-year**.
   - Classification-change events: **10-year**.
   - `data.masked` audit events: **10-year** (same as audit log).
9. **Postmortem trigger** — Always required.

#### C.2 CEII inadvertent disclosure under 18 CFR § 388.113

**Preventative control (added 2026-05-22)**: Same as C.1. Masking
policies in `site.toml [masking]` are the platform's preventative
control for CEII inadvertent disclosure. The `data.masked` audit events
allow an auditor to replay and confirm whether a deliverable was masked
at write time — i.e., whether the CEII-sensitive coordinate and
topology fields were redacted before the file left the platform.

**DLP egress-channel framework (added 2026-05-23)**: Same as C.1 —
`compliance/frameworks/data_leakage_prevention.md` Section 3 marks
email / cloud-storage shared link / cloud sub-service as **Prohibited**
for BCSI / CEII (controlling: 18 CFR § 388.113 + the cloud-vendor-link
audit trail is not under utility control). FERC eFiling for CEII-
marked submissions is the channel-8 permitted path; the framework's
Section 4 pre-flight checklist is the operator's mandatory pre-egress
discipline.

1. **Detection signal** — As C.1 but for `nerc_cip_classification =
   "CEII"` or pipeline imagery meeting the CEII test.
2. **Severity** — **P2** (CEII is FERC-defined and does not carry
   the NERC mandatory-reporting cadence that BCSI does, but may
   trigger tenant-side FOIA exemption defense).
3. **Containment (first 15 min)** — Same as C.1.
4. **Investigation (first 4 hours)** — Same as C.1. Check for
   `data.masked` events in the audit log for the affected deliverable
   to determine whether coordinates and bay topology were protected
   at export time.
5. **Notification chain** — Operator IT → tenant CEII coordinator
   (typically FERC compliance officer) → platform owner → compliance
   lead.
6. **Regulatory reporting** —
   - **18 CFR § 388.113**: FERC defines CEII and the FOIA exemption
     defense. There is no codified federal **reporting** deadline
     for an inadvertent CEII disclosure equivalent to CIP-008-6.
     Tenant decides whether to brief FERC. Platform supports tenant.
     [18 CFR § 388.113 (eCFR)](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-X/part-388/section-388.113).
7. **Recovery actions** — As C.1. Enable masking policy for all future
   deliverables to non-CEII-cleared recipients.
8. **Audit-trail preservation** — CEII detection records: 3-year
   platform default; 7-year incident retention. `data.masked` events:
   10-year (audit log retention class).
9. **Postmortem trigger** — Required.

#### C.3 Farmer data confidentiality breach (agriculture; CIPSEA / 7 U.S.C. § 2276)

**DLP egress-channel framework (added 2026-05-23)**: The platform's
authored DLP egress-channel framework at
`compliance/frameworks/data_leakage_prevention.md` (v1.0, 2026-05-23)
is the **controlling preventative artefact** for egress-side farmer
data disclosure. The framework's Section 3 marks cloud sub-service
egress (channel 6 — W&B / Databricks Managed MLflow) as **Prohibited**
for farmer-confidential data without explicit DPA + counsel review
(controlling: CIPSEA / 7 U.S.C. § 2276 mirror). Email (channel 1) is
Restricted to encrypted email with the recipient as an explicit DPA
party; cloud-storage shared link (channel 4) is Restricted to
encrypted + recipient-list + link-expiry-≤7-days configurations and
ONLY `aggregated_anonymized` (never per-farm raw). Permitted paths
for farmer data: SFTP to per-tenant endpoint (channel 2), tenant's
own customer portal (channel 3), encrypted physical media with chain-
of-custody (channel 5), USDA NASS portal for regulator submission
(channel 8 — operator submits per CIPSEA-mirror procedure; no auto-
submit per compliance hard rule). The framework's Section 4 pre-flight
checklist is the operator's mandatory pre-egress discipline.

1. **Detection signal** — `farmer_confidential` data observed in a
   shared destination accessible beyond the tenant boundary; OR an
   `aggregated_anonymized` deliverable found to contain re-identifiable
   farm identifiers.
2. **Severity** — **P2**.
3. **Containment (first 15 min)** —
   - Recall / revoke access; confirm non-forwarding.
   - Tag affected `detection_id`s with a `data_classification_change`
     event (escalate from `aggregated_anonymized` back to
     `farmer_confidential` if re-identification was the failure).
4. **Investigation (first 4 hours)** —
   - Pull `audit_log` `export` events for the affected resource.
   - Cross-check `tenant_id` isolation invariants in
     `tests/test_invariants.py`.
5. **Notification chain** —
   - Compliance lead → tenant POC → platform owner (within 4 hours).
   - State Attorney General notice may apply under state breach laws
     (TX HB 4 / CA CCPA / etc.) — see `compliance/jurisdictions/us_state_examples.md`.
6. **Regulatory reporting** —
   - **CIPSEA / 7 U.S.C. § 2276** governs *NASS-collected* data. The
     platform does **not** submit to NASS automatically (per DPA
     §3.6). CIPSEA does not impose a private-sector breach-reporting
     deadline by itself.
   - State breach-notification laws apply per the per-customer DPA
     and the relevant state statute. **Authoritative reference**:
     `compliance/jurisdictions/us_state_breach_notification_matrix.md`
     covers the 10 states matching the platform's primary customer
     footprint. Verified clocks for the most likely ag-tenant
     jurisdictions: **Texas** Tex. Bus. & Com. Code § 521.053 —
     60 days to individuals + 30 days to AG (if ≥250 residents);
     **California** Cal. Civ. Code § 1798.82 — 30 days to
     individuals + 15 days to AG (if >500 residents), effective
     2026-01-01 under SB 446; **Iowa** Iowa Code § 715C.2 —
     "most expeditious manner possible" (no numeric cap) + 5
     business days to AG (if >500 residents); **Indiana** Ind. Code
     § 24-4.9-3-3 — 45 days to individuals and AG; **Illinois**
     815 ILCS 530/10 — "most expedient time possible" (no numeric
     cap) + concurrent AG notice (if >500 residents).
   - **CISA voluntary reporting** at <https://www.cisa.gov/report>
     where the breach involves critical-infrastructure-adjacent
     data.
7. **Recovery actions** — Strengthen the aggregation / anonymisation
   pipeline (`tnv/agriculture.py`); add a pytest case for the
   re-identification scenario if applicable.
8. **Audit-trail preservation** — `farmer_confidential` records:
   12-month operational + 7-year USDA RMA reference retention;
   incident record 7-year; classification-change events 10-year.
9. **Postmortem trigger** — Required.

#### C.4 Cross-tenant data leak (working agreement #2 violation)

1. **Detection signal** — Tenant A receives an artefact containing
   Tenant B's `tenant_id` / data; OR pytest invariant suite catches
   a `tenant_id` rejection failure (the `_ISOLATION_CASES` in
   `tests/test_invariants.py`); OR a customer complains.
2. **Severity** — **P1**. This is the most severe data incident on
   the platform's threat model. Working agreement #2 is "non-
   negotiable."
3. **Containment (first 15 min)** —
   - Recall the affected deliverable from Tenant A.
   - Halt **all** new exports across **all** tenants until root
     cause is established.
   - Lock the source `summary.json` and the build pipeline.
4. **Investigation (first 4 hours)** —
   - Pull the `audit_log` chain for the affected `export` events.
   - Run the pytest invariant suite locally; identify if the bug is
     in tenant scoping at the dataclass level, the storage path, or
     the summary-JSON construction.
5. **Notification chain** —
   - Platform owner → compliance lead → executive sponsor (within
     30 minutes — P1).
   - Tenant A POC (the recipient) and Tenant B POC (the data owner)
     within 1 hour.
   - Insurer within 24 hours.
6. **Regulatory reporting** —
   - If Tenant B's leaked data was BCSI: per C.1 (CIP-008-6 1-hour
     E-ISAC notification by Tenant B).
   - If Tenant B's leaked data was `farmer_confidential`: per C.3
     (state breach-notification laws).
   - State breach-notification laws apply for any PII contained
     (incidental PII in substation imagery). **Authoritative
     reference**: `compliance/jurisdictions/us_state_breach_notification_matrix.md`
     covers TX, CA, CO, NM, IA, IN, NY, IL, WA, FL. The 30-day-cap
     club (CA, CO, NY, WA, FL) is the most aggressive clock for a
     cross-tenant leak with PII present.
7. **Recovery actions** — Add an invariant case to
   `tests/test_invariants.py` covering the specific failure mode;
   route the fix through `reviewer`; do not resume tenant exports
   until the fix is in `-prod`.
8. **Audit-trail preservation** — All `export` events across the
   build pipeline; **10-year** audit-log retention.
9. **Postmortem trigger** — Always required. Postmortem must include
   how the working-agreement-#2 invariant was bypassed.

#### C.5 Lost/stolen operator laptop containing customer detection artefacts

1. **Detection signal** — Operator reports laptop missing; OR the
   operator's IT team's MDM tooling reports the device out of contact.
2. **Severity** — **P2** if disk is encrypted (BitLocker / equivalent)
   and the device is reported within a reasonable window; **P1** if
   disk encryption is unconfirmed.
3. **Containment (first 15 min)** —
   - Operator's IT team initiates remote-wipe via Intune / MDM if
     available.
   - Revoke the operator's credentials for all tenant-shared portals.
   - Force password / MFA reset on every account active on the device.
4. **Investigation (first 4 hours)** —
   - Identify which tenant data was on the device (recent
     `missions/<site>/` directories, locally-cached
     `analysis/*_summary.json`, model artifacts).
   - Pull `audit_log` `access` events to enumerate what the operator
     touched in the prior 30 days.
5. **Notification chain** —
   - Operator → operator IT → platform owner → compliance lead.
   - Tenant POC for every tenant whose data was on the device
     (within 4 hours).
   - Local law enforcement (file police report).
   - Insurer.
6. **Regulatory reporting** —
   - If BCSI was on the device: tenant determines CIP-008-6
     reportability (C.1).
   - State breach-notification laws apply per the residency of
     affected individuals. **Authoritative reference**:
     `compliance/jurisdictions/us_state_breach_notification_matrix.md`.
     The 10 in-scope state clocks (apply per the residency of any
     affected individual):
       - **Texas** Tex. Bus. & Com. Code § 521.053 — 60 days to
         individuals; 30 days to AG if ≥250 TX residents.
       - **California** Cal. Civ. Code § 1798.82 — 30 days to
         individuals (effective 2026-01-01 under SB 446); 15 days
         to AG if >500 CA residents.
       - **Colorado** Colo. Rev. Stat. § 6-1-716 — 30 days to
         individuals and AG (if ≥500 CO residents).
       - **New Mexico** NMSA § 57-12C-6 — 45 days to individuals;
         45 days to AG and CRAs if >1,000 NM residents.
       - **Iowa** Iowa Code § 715C.2 — "most expeditious manner
         possible"; 5 business days to AG after consumer notice
         (if >500 IA residents).
       - **Indiana** Ind. Code § 24-4.9-3-3 — 45 days to
         individuals and AG.
       - **New York** N.Y. Gen. Bus. Law § 899-aa — 30 days to
         individuals (effective 2024-12-21); concurrent notice to
         AG + Department of State + State Police.
       - **Illinois** 815 ILCS 530/10 — "most expedient time
         possible"; concurrent AG notice if >500 IL residents.
       - **Washington** RCW § 19.255.010 — 30 days to individuals
         and AG (if >500 WA residents); **explicit private right of
         action** under § 19.255.040.
       - **Florida** Fla. Stat. § 501.171 — 30 days to individuals
         and DLA (+15-day good-cause extension); the **only** in-
         scope state where geolocation alone (co-located with a
         real-name field) triggers breach-notification under the
         2023 Ch. 2023-201 amendment.
     For tenants outside these 10 states: **escalate to counsel
     before sending any notice**.
   - **CISA voluntary reporting**: <https://www.cisa.gov/report>.
7. **Recovery actions** — Replace device; re-issue tenant
   credentials; document on the tenant agreement file that the
   device has been retired.
8. **Audit-trail preservation** — 7-year incident record;
   classification-change events 10-year (if data classifications had
   to be re-evaluated post-loss).
9. **Postmortem trigger** — Always required.

**Preventive control note (added 2026-05-22)**: The primary EXIF-carried
operator-name leakage vector for the C.5 scenario is `Author`, `Copyright`,
`Artist`, `OwnerName`, `CameraOwnerName`, and `BodySerialNumber` tags in
raw JPEG frames, plus `MakerNote` (which some FLIR / DJI firmware populates
with pilot-credential context). The `tnv/ingest_scrub.py` module is the
preventive control: it strips these tags at ingest time, before any
platform-internal artifact sees the file. A reviewer investigating a C.5
incident can replay `<site_dir>/analysis/audit_log.jsonl` and filter for
`ingest.exif_scrubbed` events to verify the scrub ran on every raw frame
before the device was lost. If `ingest.exif_scrubbed` events are absent,
the investigator should assume the raw JPEG byte stream may still contain
operator-name tags and triage accordingly.

#### C.6 Credential compromise (operator's Windows account or any cloud service the operator uses for transport)

**Access provisioning / revocation procedures (added 2026-05-22)**:
Access provisioning / revocation procedures are documented separately
in `compliance/frameworks/access_control_policy.md` §5 (provisioning
per role; quarterly access review; revocation paths including this
section's credential-compromise trigger).

**Privileged access for credential-rotation and PAM-broker access
during a credential-compromise incident (added 2026-05-23)**:
Privileged access required during this section's containment +
investigation + recovery steps (credential rotation; secrets-manager
ACL changes; IdP MFA enforcement; vendor API-key cycling) is
brokered by the operator IT team's chosen PAM tool per
`compliance/frameworks/access_control_policy.md` §6.5 ("Privileged
access rights — PAM brokering"). For active P1 credential-compromise
incidents where standard JIT approval is not possible within the
15-minute containment window, the Operator IT lead invokes the
break-glass procedure documented in policy §6.5.3 (self-elevation
via the operator IT team's PAM-broker break-glass vault → ≤2-hour
mandatory disclosure to platform owner + second person → mandatory
postmortem within 5 business days). The acceptable PAM tooling list
(CyberArk PAM / BeyondTrust Privileged Remote Access / Microsoft
Entra PIM / HashiCorp Boundary / Teleport / AWS IAM Identity Center
+ Session Manager / Azure AD PIM) is in policy §6.5.4; the platform
emits no PAM-broker-side audit events itself — the broker's audit
log is the system of record, and the platform-side incident-response
audit-log events SHOULD reference the PAM session ID via
`details.pam_session_id` where the operator records it.

**Secrets-manager-of-record list (added 2026-05-22)**: see
`compliance/frameworks/access_control_policy.md` §3.6 for the
documented operator-chosen secrets manager (Windows DPAPI / Azure
Key Vault / AWS Secrets Manager / HashiCorp Vault / 1Password
Business / Bitwarden Business). Secrets rotation procedure: per
the chosen vendor's documentation (Azure Key Vault auto-rotation
via Event Grid + Function App; AWS Secrets Manager auto-rotation
via Lambda; HashiCorp Vault per-policy TTL / max-TTL; DPAPI /
1Password / Bitwarden operator-triggered). The compromised secret's
audit-log of access is held in the secrets-manager-side audit log
(Azure Monitor / AWS CloudTrail / Vault audit log / 1Password
Events API / Bitwarden event log / Windows Event Log) — pull
that log as part of the §C.6 step 4 investigation.

**Threat-intel entry point (added 2026-05-22)**: Threat-intel-triggered
incidents enter this section via `compliance/runbooks/threat_intelligence_consumption.md`
§4 escalation matrix — specifically the "Vendor breach", "State AG
data-breach bulletin", and "CISA ICS Advisory" rows. A tagged TI item
implicating an operator-IT-team-issued credential class OR a vendor on
the platform's attestation list routes here for the credential-rotation
+ MFA-enforcement + audit-log access-event review described below.

1. **Detection signal** — Operator notices unfamiliar sign-in alerts;
   tenant reports a deliverable arriving from an unexpected address;
   the cloud provider's anomaly detection alerts.
2. **Severity** — **P1** if the compromised credential has BCSI /
   CEII / `farmer_confidential` access; **P2** otherwise.
3. **Containment (first 15 min)** — Force credential rotation on
   every account; revoke active sessions; enable MFA if not already
   enforced.
4. **Investigation (first 4 hours)** —
   - Pull every login event in the affected period from the operator's
     IdP.
   - Pull the platform's `audit_log` `access` events.
   - Identify any anomalous `export` events.
5. **Notification chain** — As C.5.
6. **Regulatory reporting** — As C.5.
7. **Recovery actions** — Increase MFA requirements; audit and rotate
   any shared secrets the compromised account had access to.
8. **Audit-trail preservation** — 7-year incident record; 10-year
   audit-log retention covers the access events.
9. **Postmortem trigger** — Always required.

### D — Regulatory inquiry

#### D.1 EPA / PHMSA / NERC / FAA request for records (subpoena, civil investigative demand, inspector inquiry)

**Preventive control — audit-log export masker (added 2026-05-22)**:
Before bundling `<site_dir>/analysis/audit_log.jsonl` into any
regulator-facing records package, call
`tnv/masking.py::mask_audit_log_file()` with the delivery-specific
`MaskingPolicy`. This produces a masked copy that pseudonymises operator
names in the `actor` and `details.reviewer` fields, redacts `details.notes`
free text, and removes operator-name path segments from
`details.deliverable_path`. The SOURCE `audit_log.jsonl` is never modified —
it remains the platform's permanent, immutable audit trail per working
agreement #6 and ISO A.5.28. The masker is the platform's preventive
control for inadvertent operator-name disclosure when bundling the audit log
for a regulator response.

1. **Detection signal** — Operator or platform owner receives a
   written request: subpoena, civil investigative demand (CID),
   inspector visit, or formal data request via the tenant.
2. **Severity** — **P2**.
3. **Containment (first 15 min)** — Acknowledge receipt in writing.
   Do **not** discuss the inquiry with anyone outside the
   compliance/legal chain. **Do NOT delete or alter any audit-trail
   file** — a litigation hold is implied from the moment the request
   is received, and all retention rules in
   `compliance/audit_log_retention.md` apply at their maximum
   duration.
4. **Investigation (first 4 hours)** —
   - Identify the records requested and confirm they exist.
   - Loop in counsel (operator's external counsel; platform owner's
     counsel).
   - Determine whether a tenant is also under inquiry (joint
     response coordination).
5. **Notification chain** —
   - Compliance lead → platform owner → executive sponsor →
     external counsel (within 24 hours).
   - Tenant POC if the inquiry references tenant data (subject to
     any non-disclosure terms in the subpoena).
6. **Regulatory reporting** —
   - The response **is** the regulatory reporting. Deadlines vary by
     instrument: subpoenas typically 14-30 days; CIDs typically
     20 days; inspector inquiries variable.
   - For NERC CIP-related FERC inquiry: refer to tenant's CIP
     compliance officer.
7. **Recovery actions** — None operational; response is a workflow.
8. **Audit-trail preservation** — **All** records implicated by the
   inquiry are placed under litigation hold. **Maximum retention
   class applies** until counsel releases. See
   `compliance/audit_log_retention.md` for the per-record-type
   retention matrix; do **not** allow scheduled deletion of any
   affected record during the hold. Destruction certificates
   corresponding to the requested time window must be included in
   the regulator response bundle; see
   `compliance/agreements/destruction_certificate_template.md` and
   the operator-side procedure at
   `compliance/runbooks/operator_scheduled_deletion_procedure.md`.
   Pen-test / code-review / SOC 2 / ISO 27001 artifacts implicated
   by the inquiry go to regulator response bundles per the
   redaction matrix at
   `compliance/frameworks/independent_security_review_roadmap.md`
   §6 (today: no such artifacts yet exist; the roadmap is the
   "documented intent" anchor pending the first external
   engagement).
9. **Postmortem trigger** — Required upon close of the inquiry.

#### D.2 Audit notice (state utility commission, FERC, internal customer audit)

1. **Detection signal** — Written audit notice from a state utility
   commission, FERC, or a tenant's internal audit team.
2. **Severity** — **P3**.
3. **Containment (first 15 min)** — Acknowledge; identify scope and
   timeline.
4. **Investigation (first 4 hours)** —
   - Map the audit scope to the platform's evidence inventory
     (`compliance/frameworks/soc2_type_ii_scope.md` "Auditor evidence
     checklist").
5. **Notification chain** — Compliance lead → platform owner → tenant
   POC (where the audit is tenant-initiated).
6. **Regulatory reporting** — Audit response per the auditor's
   schedule.
7. **Recovery actions** — Update the platform's evidence inventory
   with any new evidence the audit surfaces as needed.
8. **Audit-trail preservation** — All evidence pulled for the audit
   is exported into a versioned bundle; 7-year incident retention.
9. **Postmortem trigger** — Optional; recommended for any audit
   resulting in findings.

#### D.3 Litigation hold notice

**NDA interaction (added 2026-05-23 twenty-fourth follow-up)**: a
litigation hold notice interacts with the platform's authored
mutual NDA template at
`compliance/agreements/non_disclosure_agreement_template.md` (v1.0,
2026-05-23) along two surfaces. (1) NDA **Section 7 retention
carve-out 1** explicitly suspends the NDA's return / destruction
obligation for the duration of the hold; on hold release, return /
destruction resumes per NDA Section 7. (2) NDA **Section 8**
(compelled disclosure) governs the platform's response if the
litigation hold is itself accompanied by a subpoena or court order
requiring disclosure of Confidential Information; Section 8
mandates 24-hour notification to the Disclosing Party where legally
permissible, cooperation with protective-order motions, and
disclosure only of the legally-required portion. The platform owner
notifies counter-parties whose Confidential Information is within
the hold scope per NDA Section 8 obligation 1 unless legally
prohibited from doing so (e.g., 18 U.S.C. § 2705(b) non-disclosure
provision; grand-jury subpoena; national-security letter). Optional
witness signatures on the original NDA (per NDA Section 13) reduce
chain-of-custody dispute risk for any BCSI / CEII / farmer-
confidential materials under the hold.

1. **Detection signal** — Written litigation hold from external
   counsel or a court.
2. **Severity** — **P2**.
3. **Containment (first 15 min)** —
   - **Immediately suspend any scheduled deletion** of records
     within the hold scope.
   - Notify operator IT to suspend any retention-driven cleanup jobs
     (S3 lifecycle rules, database archival jobs).
4. **Investigation (first 4 hours)** —
   - Identify the records within scope.
   - Confirm with counsel the duration and any production deadlines.
5. **Notification chain** — Compliance lead → platform owner →
   external counsel → operator IT (within 24 hours).
6. **Regulatory reporting** — Production per counsel's instructions.
7. **Recovery actions** — Upon hold release, normal retention
   resumes.
8. **Audit-trail preservation** — All records under hold are
   preserved at their maximum retention until counsel releases. Hold
   notice + release notice are themselves 7-year incident records.
9. **Postmortem trigger** — Optional.

### E — Software / system incidents

#### E.1 Corrupted `analysis/*_detections.json` or `analysis/*_summary.json` file

1. **Detection signal** — Pytest invariant suite fails on schema
   load; operator observes JSON parse error in the review UI; review
   workflow blocks.
2. **Severity** — **P3**.
3. **Containment (first 15 min)** — Move the corrupted file aside
   (`*.corrupt-<timestamp>`); do not overwrite.
4. **Investigation (first 4 hours)** —
   - Compare with the prior good version (git history, S3 versioning
     if the operator's storage has it).
   - Identify the write that corrupted (a crash mid-write, a disk
     full event, a concurrent process).
5. **Notification chain** — Operator → platform owner.
6. **Regulatory reporting** — None unless the corrupted file backed
   a delivered regulatory submission (then becomes B.4).
7. **Recovery actions** — Re-derive from upstream (re-run inference
   on the raw imagery); confirm reproducibility against `model_version`
   + `raw_sha256` chain.
8. **Audit-trail preservation** — Original corrupted file retained
   under the incident record's 7-year class until the postmortem
   closes.
9. **Postmortem trigger** — Optional; required if root cause is a
   platform bug (not a disk / OS event).

#### E.2 Corrupted sidecar `<domain>_review.json` (atomic-write interrupted)

1. **Detection signal** — `frontend/review_data.py` raises on load;
   the atomic-write tempfile (`*.tmp-<pid>`) is present alongside
   the sidecar.
2. **Severity** — **P3**.
3. **Containment (first 15 min)** — Preserve both the partial sidecar
   and the tempfile; do not delete either.
4. **Investigation (first 4 hours)** —
   - Determine which write was in-flight (process crash, OS reboot,
     storage failure).
   - If the tempfile is valid JSON and the sidecar is corrupt, the
     atomic-write contract was honoured — promote the tempfile.
   - If both are corrupt, the atomic-write contract was violated —
     fall back to the most recent backup or re-derive from
     `audit_log` review-state events.
5. **Notification chain** — Operator → platform owner.
6. **Regulatory reporting** — None.
7. **Recovery actions** — Restore the sidecar; re-run pytest invariant
   suite to confirm review-state consistency.
8. **Audit-trail preservation** — Both files retained until
   postmortem closes.
9. **Postmortem trigger** — Required if the atomic-write contract was
   violated (this is a `tests/test_invariants.py` invariant).

#### E.3 Sidecar / detection JSON ↔ deliverable XLSX mismatch detected

1. **Detection signal** — Pre-delivery review or post-delivery
   tenant query identifies inconsistency between the source JSON and
   the exported XLSX.
2. **Severity** — **P3** internally; escalates to **P2** if the XLSX
   was already delivered.
3. **Containment (first 15 min)** — Withdraw the XLSX from delivery
   queue / tenant if already delivered.
4. **Investigation (first 4 hours)** —
   - Diff the JSON vs the XLSX field-by-field.
   - Identify the export code path (the per-domain `export_xlsx`
     helper).
5. **Notification chain** — Operator → platform owner → tenant POC
   if delivered.
6. **Regulatory reporting** — None unless the XLSX backed a
   regulatory submission (B.4).
7. **Recovery actions** — Patch the export helper; add a pytest
   invariant case for the field that drifted.
8. **Audit-trail preservation** — Both versions of the XLSX + the
   source JSON; 7-year incident retention.
9. **Postmortem trigger** — Required if delivered.

#### E.4 pytest invariant suite failure observed in CI / on operator's laptop

1. **Detection signal** — `tests/test_invariants.py` reports a
   failure on a routine run.
2. **Severity** — **P2** if the failing invariant is tenant-isolation
   (`_ISOLATION_CASES` or its analogues); **P3** otherwise.
3. **Containment (first 15 min)** — Halt any in-progress delivery
   from the affected build until root cause is established.
4. **Investigation (first 4 hours)** —
   - Identify the failing test case.
   - Bisect the change that introduced the failure (git history +
     `reviewer` PR notes).
5. **Notification chain** — Operator → platform owner → compliance
   lead if tenant-isolation invariant.
6. **Regulatory reporting** — None directly.
7. **Recovery actions** — Patch; re-run; `reviewer` approval.
8. **Audit-trail preservation** — CI logs; commit history; 7-year
   incident retention.
9. **Postmortem trigger** — Required for tenant-isolation invariant
   failures.

#### E.5 Vendor SDK update (DJI / FLIR / Pix4D / rasterio) breaks an existing pipeline

**Change-management cross-reference (added 2026-05-23)**: Emergency-triggered changes follow the break-glass path in `compliance/runbooks/change_management_procedure.md` §6 Emergency category (category 10) — operator IT lead self-elevates via PAM-broker break-glass vault per access-control policy §6.5.3; ≤2-hour mandatory disclosure; mandatory postmortem within 5 business days; `change.merged` audit event emitted with `risk_tier="critical_emergency"` and IR-event-chain references in `details`.

**Threat-intel entry point (added 2026-05-22)**: Threat-intel-triggered
incidents enter this section via `compliance/runbooks/threat_intelligence_consumption.md`
§4 escalation matrix — specifically the "CISA KEV catalogue addition"
and "NIST NVD weekly pull match" rows. A tagged TI item flagging an
actively-exploited CVE in a `requirements.txt`-pinned dependency, OR
a vendor SDK security bulletin requiring an out-of-cycle upgrade,
routes here for the pin-back / changelog-diff / `reviewer`-loop
procedure described below.

**CVE escalation (added 2026-05-23)**: Critical CVEs (CVSS v4 ≥ 9.0
OR actively exploited per CISA KEV) found in pinned dependencies
escalate per `compliance/frameworks/vulnerability_management.md` §3B
(Critical tier — fix within 48 hours; same-day notification to operator
IT lead). The `bin/tnv-sca-scan.ps1 -EmitAuditEvent -SiteDir <dir>`
runner emits `dependency.cve_found` audit events per finding; the
`-FailOnCritical` flag exits 1 for use in future CI gate integration.
After remediation (dependency upgrade + clean re-scan), emit a
`dependency.cve_found` event with `status=remediated` and the fix
version recorded. See vulnerability-management framework §3C for the
full patching workflow.

1. **Detection signal** — Pipeline failure after an `update`;
   `requirements.txt` diff identifies a version bump.
2. **Severity** — **P3**.
3. **Containment (first 15 min)** — Pin back to the prior known-good
   version; halt the affected pipeline until the regression is
   characterised.
4. **Investigation (first 4 hours)** —
   - Diff the vendor changelog; identify the breaking change.
   - File a defect against the platform's vendor-adapter layer.
5. **Notification chain** — Operator → platform owner; tenant POC if
   the regression delayed a deliverable.
6. **Regulatory reporting** — None directly.
7. **Recovery actions** — Either back-port the adapter to the new
   SDK, or pin permanently. Route through `reviewer`.
8. **Audit-trail preservation** — Vendor changelog + commit history;
   7-year incident retention.
9. **Postmortem trigger** — Required if a deliverable was delayed
   past a tenant SLA.

---

## 4. Notification matrix

**Cross-reference (added 2026-05-23 twenty-fifth follow-up)**: the
unified platform-wide RACI matrix at
`compliance/frameworks/raci_matrix.md` (v1.0, 2026-05-23) §4.2
("Per-incident operations matrix") documents the same four
incident-class activities (incident detection / IR runbook execution /
customer-regulator notification / postmortem) in the broader R / A /
C / I framing across Operator / Operator IT lead / Compliance lead /
Platform owner / Executive sponsor / Counsel / Tenant / External
audit firm / `compliance` agent / `reviewer` agent. The
incident-category notification chain below is the operational form
of the §4.2 RACI matrix's "R" + "I" columns; the RACI matrix's
"A" column anchors the Platform owner + Executive sponsor as
co-Accountable on P1 escalations per IR §2.1 on-call posture.

| Incident category | Internal (in order) | External (in order) | Deadline / SLA |
|---|---|---|---|
| **A.1 Flyaway** | RPIC → operator IT → platform owner → executive sponsor | Tenant POC; insurer; FAA (§ 107.9 if thresholds met); NTSB (Part 830 if accident) | Internal: 1 hr / Tenant: 1 hr / FAA: 10 days / NTSB: immediate |
| **A.2 Lost-link** | RPIC → operator IT | Tenant POC if site impact; LAANC USS if controlled airspace | Internal: 4 hrs / External: 4 hrs |
| **A.3 Near-miss** | RPIC → platform owner | Tenant POC; insurer; ATC if controlled airspace; ASRS (voluntary) | Internal: 1 hr / ATC: same day |
| **A.4 Collision** | RPIC → tenant control room → platform owner → executive sponsor | Tenant control room first; insurer; FAA if § 107.9; PHMSA via tenant if pipeline gas release (1 hr); NRC 800-424-8802 | Internal: 30 min / NRC (via tenant): 1 hr |
| **A.5 Unauthorized airspace entry** | RPIC → platform owner | LAANC USS; FAA Regional Operations Center if TFR | Internal: 4 hrs / External: 24 hrs |
| **B.1 Missed super-emitter** | Compliance lead → platform owner | Tenant POC (EPA is tenant-facing) | Internal: 4 hrs / Tenant: 4 hrs / Tenant→EPA: 5d initiate + 15d report |
| **B.2 Detection dispute** | Sales engineering → platform owner | Tenant POC | 1 business day |
| **B.3 Scaffold-tag surfaced** | Compliance lead → platform owner | Tenant POC | 4 hrs |
| **B.4 Model_version drift** | Compliance lead → platform owner | Affected tenant POCs | 1 business day |
| **C.1 BCSI disclosure** | Operator IT → platform owner → compliance lead → executive sponsor | Tenant CIP officer; E-ISAC (via tenant, 1 hr if CIP-008-6 Reportable) | Internal: 1 hr / E-ISAC via tenant: 1 hr |
| **C.2 CEII disclosure** | Operator IT → platform owner → compliance lead | Tenant CEII coordinator; tenant-elective FERC briefing | Internal: 4 hrs |
| **C.3 Farmer data breach** | Compliance lead → platform owner | Tenant POC; state AG (per `compliance/jurisdictions/us_state_breach_notification_matrix.md` — TX 60d individuals + 30d AG; CA 30d individuals + 15d AG effective 2026-01-01); CISA voluntary | Internal: 4 hrs / State AG: per statute |
| **C.4 Cross-tenant leak** | Platform owner → compliance lead → executive sponsor | Tenant A (recipient) + Tenant B (data owner); insurer; per-data-type regulator | Internal: 30 min / External: 1 hr |
| **C.5 Lost / stolen laptop** | Operator → operator IT → platform owner → compliance lead | Tenant POC(s); law enforcement; insurer; CISA voluntary | Internal: 1 hr / Tenant: 4 hrs |
| **C.6 Credential compromise** | Operator → operator IT → platform owner → compliance lead | Tenant POC(s) if BCSI/CEII; cloud-service provider | Internal: 1 hr |
| **D.1 Records request** | Compliance lead → platform owner → external counsel → executive sponsor | Tenant POC; the requesting regulator | Internal: 24 hrs / External: per instrument (14-30 days typical) |
| **D.2 Audit notice** | Compliance lead → platform owner | Tenant POC if tenant-initiated; auditor | Per auditor schedule |
| **D.3 Litigation hold** | Compliance lead → platform owner → external counsel → operator IT | Counsel only | Internal: 24 hrs; hold immediate |
| **E.1 Corrupted detection JSON** | Operator → platform owner | None unless tied to delivered submission | 1 business day |
| **E.2 Corrupted sidecar** | Operator → platform owner | None | 1 business day |
| **E.3 JSON ↔ XLSX mismatch** | Operator → platform owner | Tenant POC if delivered | 4 hrs if delivered |
| **E.4 Invariant suite failure** | Operator → platform owner → compliance lead if tenant-isolation | None directly | Internal: same day |
| **E.5 Vendor SDK breakage** | Operator → platform owner | Tenant POC if deliverable delayed | 1 business day |

### 4.1 Judgement calls made authoring this matrix

- **"Tenant-first vs regulator-first"**: in every BCSI/CEII/methane
  scenario the regulator-facing notifier is the **tenant**, not the
  platform. The matrix routes external notifications via the tenant
  even where the deadline is short (CIP-008-6's 1 hour). This
  reflects the platform's posture (no automated regulator
  submission ever — compliance hard rule).
- **"Insurer placement"**: insurer is listed external even though
  some operators carry the insurer as part of their internal incident
  workflow. The matrix follows the conservative path (insurer is
  external).
- **"Executive sponsor"**: surfaced as a P1 escalation point. For a
  small operator the executive sponsor may be the platform owner;
  the matrix lists both to keep the chain explicit.

---

## 5. Drills / tabletop exercises

### 5.1 Frequency

- **P1 scenarios**: minimum **quarterly** tabletop exercise.
- **P2 / P3 scenarios**: minimum **annual** tabletop exercise.
- After any **real** P1 / P2 incident: a real-incident debrief acts
  as the drill for that quarter.

### 5.2 Format

Per **NIST SP 800-84** "Guide to Test, Training, and Exercise
Programs for IT Plans and Capabilities":

- **Tabletop** — discussion-based; 1-2 hours; whole team in a room
  walking through the runbook.
- **Walkthrough** — process-based; one person narrates the runbook
  step-by-step.
- **Simulation** — controlled scenario; the team executes the
  runbook against a fabricated incident (e.g. a planted scaffold-
  tagged record).
- **Real drill** — live execution; the team executes the runbook
  against a real, planned-and-controlled incident at a test site.

### 5.3 Documentation

Each drill produces a debrief logged in
`compliance/runbooks/drill_log.md` (`<TODO: create on first drill>`)
with: date, scenario, attendees, runbook sections exercised, time-to-
each-step, gaps observed, action items.

### 5.4 Specific scenarios for the next drill cycle

Recommended scenarios for the 2026-Q3 cycle:

1. **EPA notifies us of a third-party-flagged super-emitter that our
   July survey did not detect**. Exercises B.1. Tests the platform's
   ability to pull mission `summary.json` + model card + raw imagery
   under a 5-day investigation clock.
2. **Operator laptop stolen at a trade conference**. Exercises C.5.
   Tests credential rotation, tenant notification, MDM-wipe execution.
3. **Customer disputes a critical-tier substation detection**.
   Exercises B.2 + the NETA Table 100.18 cross-frame fusion
   defensibility called out in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.
4. **Cross-tenant data leak from a malformed `summary.json` export**.
   Exercises C.4. Tests `tests/test_invariants.py` invariant fall-
   through detection and the all-tenant export halt.
5. **NERC FERC subpoena for a substation mission's records**.
   Exercises D.1 + D.3 (combined records request + litigation hold).
   Tests the platform's audit-trail completeness under hold.

**Cross-reference (added 2026-05-23 twenty-sixth follow-up):**
The quarterly IR tabletop exercise + drill debrief logging are
consolidated at `compliance/runbooks/quarterly_self_assessment.md`
§3.6 alongside the seven other quarterly cadences scattered across
the framework + runbook corpus (including the BCP runbook §7
quarterly BCP tabletop — the two drills are scheduled in the same
quarterly review window). The substance of the IR drill remains
anchored in this §5; the quarterly self-assessment runbook is the
unifying schedule.

---

## 6. Document control

### 6.1 Version

- **Current version**: v1.0
- **Last reviewed**: 2026-05-22
- **Next scheduled review**: 2027-05-22 (annual minimum); earlier if
  any P1 / P2 incident occurs, or upon a material regulatory change
  (NERC CIP version bump, EPA OOOOb implementation update, FAA
  Part 108 BVLOS rule when finalised).

### 6.2 Change log

| Version | Date | Author | Summary of changes |
|---|---|---|---|
| v1.0 | 2026-05-22 | `compliance` agent | Initial authored runbook. Closes the gap referenced from DPA §8, ISO 27001 A.16.1.1, SOC 2 CC9, CAIQ SEF-01, SIG C.1.1. Covers 5 flight-ops + 4 detection-output + 6 data-security + 3 regulatory-inquiry + 5 software/system incident types (23 total). Notification matrix and tabletop schedule included. Postmortem template created as a companion file. |

### 6.3 Approval log

| Role | Name | Date | Signature |
|---|---|---|---|
| Operator IT lead | `<TODO: assign>` | | |
| Compliance lead | `<TODO: assign>` | | |
| Executive sponsor | `<TODO: assign>` | | |

---

## Cross-references

- `compliance/audit_log_retention.md` — retention matrix referenced
  in every audit-trail-preservation row.
- `compliance/jurisdictions/us_federal.md` — regulator anchor for
  Part 107, NERC CIP, FERC CEII, EPA OOOOb, PHMSA, CIPSEA citations.
- `compliance/jurisdictions/us_state_breach_notification_matrix.md` —
  **authoritative** state breach-notification matrix (10 in-scope
  states with verified clocks, AG-notice rules, trigger thresholds,
  and platform-specific risk verdicts; closes the `<verify>`
  placeholders that previously cited TX HB 4 / CA CCPA generically).
- `compliance/jurisdictions/us_state_examples.md` — broader state
  regulatory landscape (ag privacy, utility commission, methane rules).
  Breach-notification specifics now live in the matrix file above.
- `compliance/frameworks/iso_27001_control_map.md` — closes A.16.1.1
  via this runbook.
- `compliance/frameworks/soc2_type_ii_scope.md` — closes "Known gap"
  §3 via this runbook.
- `compliance/agreements/data_processing_addendum_template.md` §8 —
  links here.
- `compliance/questionnaires/caiq_v4_response_template.md` SEF-01 /
  SEF-03 — links here.
- `compliance/questionnaires/sig_lite_response_template.md` C.1.1 —
  links here.
- `compliance/runbooks/postmortem_template.md` — referenced from
  every "Postmortem trigger" row.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md` — the
  parent audit that surfaced this gap.
