# Business Continuity Plan (one-pager) — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-22 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead (backup/restore + replacement laptop per §3) + §2.1 Platform owner (RTO/RPO acceptance); per-deployment instances at compliance/runbooks/itlead_succession.md + compliance/runbooks/owner_succession.md>` |
| Compliance agent | `compliance` (Anthropic Claude Code agent persona) |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.30 ("ICT readiness for business continuity"); `compliance/frameworks/soc2_type_ii_scope.md` "Known gaps" §3 (no authored BCP); `docs/compliance/regulatory-threshold-audit-2026-05-22.md` tenth follow-up |
| Review cadence | Annual minimum; after every P1 incident; after every drill (Section 7) |
| Standards referenced | ISO/IEC 27001:2022 A.5.30; NIST SP 800-84 (drill format) |

## 1. Header

### 1.1 Purpose

This document is the platform's authored Business Continuity Plan (BCP). It states
**Recovery Time Objectives (RTO)** and **Recovery Point Objectives (RPO)** per
deliverable class, the laptop-loss contingency procedure, the vendor-SDK failure
contingency, the network-outage contingency, the audit-log preservation
position, and the drill cadence. It closes ISO/IEC 27001:2022 A.5.30 ("ICT
readiness for business continuity") from **Partial** to **Implemented (basic)**.

### 1.2 Scope (one sentence)

Applies to the TerranovaDrones inspection platform's own software
(`tnv/`, `ml/`, `thermography/`, `frontend/`, `geo/`, `compliance/`), its
data artifacts, and its operator-laptop runtime — **NOT** to the operator's
underlying Windows laptop OS, the customer's downstream consumer systems,
or network/transport between the operator and the customer.

### 1.3 Applicability

Applicable to: the platform owner, every operator running the platform on a
Windows laptop, and the operator's IT team for the backup-and-restore
dependencies enumerated below.

### 1.4 Preamble — honest posture

The platform is a **single-laptop-per-operator** tool with **no server, no SaaS
surface, no SLA**. This BCP does **not** claim 99.99% uptime or any other
service-availability number — there is no service to be available. What this
BCP guarantees is **recoverability of the work product**: pipelines re-run on a
replacement laptop, past deliverables restored from backup, and the platform's
audit position re-established within the RTO targets in Section 2.

The BCP picks up where the **incident response runbook**
(`compliance/runbooks/incident_response.md`) hands off: the IR runbook handles
the breach-notification track; this BCP handles the recovery track. The two are
intentionally complementary, not duplicative.

**Operational reference only; not legal advice. Per-tenant DPA + counsel review
required for any tenant-facing commitment.**

---

## 2. Deliverable classes — RTO / RPO

**Cross-reference (added 2026-05-23 twenty-fifth follow-up)**: the
unified platform-wide RACI matrix at
`compliance/frameworks/raci_matrix.md` (v1.0, 2026-05-23) §4.3 +
§4.5 sub-matrices document the same Owner column in the broader R /
A / C / I framing. The Platform owner is Accountable on the
compliance documentation + platform source code rows; the
Operator's IT team is Responsible on the past-deliverable-artifacts
+ audit-log + raw-imagery backup rows; the Operator + flight crew
is Responsible on the active-flight-operation row. The RACI matrix
documents 3 key roles (Platform owner + Operator IT lead + Counsel)
requiring documented succession plans — relevant when the BCP
"Document owner" `<TODO: assign>` is filled in.

The "Owner" column is the honest accountability split. The platform owns what the
platform can guarantee on its own; the operator's IT team owns the backup
discipline that the platform depends on for the data-class rows.

| Deliverable class | RTO | RPO | What "recovery" means | Owner |
|---|---|---|---|---|
| Active flight operation | N/A | N/A | Cannot restart a drone mid-flight. Follow IR runbook §3 A.* (flight-ops scenarios A.1–A.5). | Operator's flight crew |
| In-progress extraction → inference → report run | 4 hours | Raw-imagery checkpoint | Re-run the pipeline from raw imagery + `site.toml` on the operator's chosen laptop. The platform is deterministic given pinned `requirements.txt` + the source revision; no in-flight state is required to resume. | Operator + platform |
| Past deliverable artifacts (XLSX / KML / GeoJSON / HTML reports under `<site_dir>/deliverable*/`) | 24 hours | Per tenant's backup policy | Restore from the operator's chosen backup. The platform **writes** these files; the operator **preserves** them. The platform cannot guarantee the RPO for this row without an operator-IT-team backup. | Operator's IT team |
| Audit log (`<site_dir>/analysis/audit_log.jsonl`) | 1 hour | Per-site (lose at most the events from the last unbacked-up run) | Restore from backup; append-only JSONL is easy to copy back. See `tnv/audit_log.py` for the append-only contract. The audit log retention schedule is in `compliance/audit_log_retention.md` (10-year retention). | Operator's IT team |
| Compliance documentation (`compliance/` + `docs/compliance/`) | 1 hour | Per git commit | Restore from any git clone — these documents **are** the source of truth. The platform owner maintains the git origin. | Platform owner |
| Platform source code (`tnv/`, `ml/`, `thermography/`, `frontend/`, `geo/`, `tests/`) | 1 hour | Per git commit | Restore from `git clone <origin>`; reinstall the venv via `install.ps1`; verify with `bin\tnv-test.ps1`. | Platform owner |

**Honest notes on the table**:

- The "Past deliverable artifacts" RTO of 24 hours is **gated on the operator
  having a backup**. If no backup exists, the RTO is **not recoverable** —
  past deliverables are gone. The platform cannot back this row up on its own.
- The "In-progress extraction" RPO of "raw-imagery checkpoint" means: if raw
  imagery survives, the platform can re-derive everything downstream. Raw
  imagery is therefore the **single most important artifact** for the
  operator's IT team to back up.
- The 1-hour RTOs for audit log and compliance docs assume git origin and
  operator IT backup are both reachable. If neither is reachable, the RTO is
  bounded by the operator's IT team's restore capability, not the platform.

---

## 3. Laptop-loss contingency (most likely BCP-triggering event)

Step-by-step procedure. Cross-referenced from IR runbook §3 C.5 (lost/stolen
operator laptop): the IR runbook covers the **breach-notification track**;
this section covers the **recovery track**. Both run in parallel.

**IT lead role posture (added 2026-05-23)**: every step below is performed
by the Operator IT lead (the privileged-access role defined in
`compliance/frameworks/access_control_policy.md` §2 + §6.2). The IT lead
operates under the JIT / break-glass procedure documented in
`compliance/frameworks/access_control_policy.md` §6.5 ("Privileged access
rights — PAM brokering") — JIT activation via the operator IT team's
chosen PAM broker (CyberArk PAM / BeyondTrust Privileged Remote Access /
Microsoft Entra PIM / HashiCorp Boundary / Teleport / AWS IAM Identity
Center + Session Manager / Azure AD PIM) for routine replacement-laptop
provisioning; break-glass elevation (per policy §6.5.3) for time-critical
post-loss scenarios where standard JIT approval is not feasible. Backup /
restore from BCP procedures is the eighth row in the policy §6.5.1
privileged-operations inventory; its audit anchor is the operator IT
team's backup-system audit log (the platform emits no audit event for the
restore itself).

1. **Operator's IT team issues a replacement Windows laptop.** Disk
   encryption (BitLocker or equivalent) must be enabled before any platform
   restore — same baseline the operator runs on the original device.
   **IT lead succession edge case (added 2026-05-23 twenty-ninth follow-up):**
   if the IT lead is the one with the lost / stolen laptop AND the IT lead
   role-holder is unreachable (incapacitation; in-flight travel; etc.), the
   secondary IT lead named in the per-deployment instance at
   `compliance/runbooks/itlead_succession.md` activates per
   `compliance/frameworks/succession_plans.md` §2.2 (secondary
   designation) AND executes this step on the departing IT lead's behalf.
   If the secondary is also unavailable, the tertiary (operator's IT
   manager or contracted MSP per the per-deployment instance) activates.
   If neither secondary nor tertiary is reachable within 72 hours, the
   break-glass procedure per `compliance/frameworks/access_control_policy.md`
   §6.5.3 is invoked — self-elevation via the operator IT team's
   PAM-broker break-glass vault with ≤2-hour mandatory disclosure to
   platform owner + second person + mandatory postmortem within 5
   business days per the succession framework §3 step 8.
2. **Clone the platform repository** from the git origin:
   `git clone <origin-url> TerranovaDrones-Inspection-Platform`
   (or restore the repo directory from backup if git is unreachable).
3. **Run the documented installer** `install.ps1` from the repo root to
   recreate the Python virtual environment with pinned dependencies per
   `requirements.txt`. **Before running pytest**, the operator MUST first run:

   ```powershell
   .\bin\tnv-sca-scan.ps1 -CheckFreshResolution
   ```

   to confirm that `requirements.txt` resolves cleanly on the new laptop.
   This check catches transitive-dependency conflicts (e.g., a package
   pinned in `requirements.txt` that conflicts with another pinned package's
   declared constraints) that would prevent `pip install` from completing —
   the class of failure that the recent streamlit 1.45.1 ↔ pandas 3.0.3
   conflict exemplified. If the check reports `resolution: clean`, proceed
   to step 4. If the check reports `ResolutionImpossible` (a
   `RESOLUTION-DRIFT-*` event), halt and escalate per
   vulnerability-management §3D (treat as `severity_tier=high`; 30-day fix
   window; operator IT lead informed) before resuming tenant work on the
   replacement laptop.
4. **Verify platform health** by running `bin\tnv-test.ps1`. The pytest
   invariant suite must return **166/166 passing** — that is the platform's
   "I am healthy" signal. If any test fails, halt and triage before resuming
   tenant work.
5. **Restore raw imagery** from the operator's backup if any flights were
   captured on the lost device. Raw imagery is the operator's RPO floor —
   the platform CAN re-process; only the operator can re-supply raw frames.
6. **Restore past site directories** (`<site_dir>/`) from the operator's
   backup. Past deliverables under `<site_dir>/deliverable*/` come back
   transparently as file copies; past `<site_dir>/analysis/audit_log.jsonl`
   files are restored alongside.
7. **Cross-reference IR runbook §3 C.5** for the parallel data-security
   incident response — credential rotation, tenant notification, MDM-wipe
   execution, and the state-breach-notification clock per
   `compliance/jurisdictions/us_state_breach_notification_matrix.md`. The
   BCP **recovers the work**; the IR runbook **handles the breach**.

**Gating dependency (honest)**: Steps 5 and 6 require backup discipline
maintained by the operator's IT team. The platform documents that raw
imagery and past site directories are the critical-recovery artifacts;
the existence and freshness of the backup is **not** something the platform
can guarantee. Tenants asking for a guaranteed RTO on those rows should
escalate to per-tenant counsel; the platform's own commitment ends at the
laptop boundary.

---

## 4. Vendor-SDK failure contingency

If DJI Terra / FLIR Tools / Pix4D / a pinned Python dependency (Pillow,
torch, rasterio, etc.) breaks the pipeline after a vendor update:

- **Pin-versions are the frozen-state anchor.** `requirements.txt` pins
  every Python dependency by exact version (numpy==2.4.5, torch==2.12.0,
  Pillow==12.2.0, …). Rolling back to the commit whose `requirements.txt`
  matches a known-good state, plus a fresh `install.ps1` against that
  commit, recreates a known-good environment. The git tag of any prior
  delivery is the operator's recovery point for this contingency.
- **Past artifacts are recoverable independent of the SDK.** XLSX / KML /
  GeoJSON / HTML are static files; the operator can deliver them again
  without touching the SDK.
- **Re-processing in-progress data may be blocked until the SDK is
  restored.** The operator's commitment in this case is to communicate the
  delay to the customer per the DPA's incident-response clause (§8) —
  **NOT** to fabricate output to meet the original deadline. This aligns
  with IR runbook §3 E.5 (vendor SDK breakage).
- **Pytest invariant suite is the canary.** If the pinned versions install
  and `bin\tnv-test.ps1` passes (140/140), the pipeline is healthy. If the
  suite fails, the operator knows immediately and routes through IR
  runbook §3 E.4.

---

## 5. Network outage contingency

The platform requires **no network at runtime** for inference, extraction,
training, or report generation. Every step runs locally on the operator's
laptop. The only network-dependent activities are:

- The operator's chosen **delivery channel** (email, SFTP, customer
  portal, hand-carried USB).
- Initial **git clone** during a fresh install (one-time, not per-mission).
- Initial **venv install** of `requirements.txt` (one-time, not per-mission).

A network outage therefore **delays delivery, not processing**. Operators
should document their fall-back delivery channel (cell hotspot, physical
media, alternate ISP) in the customer DPA so the tenant has a known
secondary path before an outage occurs.

---

## 6. Audit-log preservation

The append-only `<site_dir>/analysis/audit_log.jsonl` is the platform's
continuous monitoring surface and the primary recoverable evidence of
every pipeline run, quality gate, publishability decision, deliverable
write, and review-state change. The file is local to the operator's laptop
under the tenant-scoped site directory (no cross-tenant audit log by
construction — working agreement #2).

If the operator's IT team backs up `<site_dir>/` (which includes
`analysis/audit_log.jsonl` and the deliverables alongside), the platform's
audit position is **fully recoverable** within the 1-hour RTO target in
Section 2. The JSONL file's append-only contract (per `tnv/audit_log.py`)
makes the restore trivial: copy the file back into place; new events
append from the copied tail forward.

The audit-log retention schedule (10 years, immutable, HMAC-signed at the
DB tier per spec) lives in `compliance/audit_log_retention.md` —
cross-reference rather than duplicate. This BCP picks up the recovery
thread; the retention doc owns the schedule.

---

## 7. Drill cadence

Cadence follows **NIST SP 800-84** ("Guide to Test, Training, and Exercise
Programs for IT Plans and Capabilities"). Aligns with — but is distinct
from — the IR runbook §5 drill cadence (which is incident-response focused;
this cadence is recovery focused).

- **Quarterly tabletop walk-through of the laptop-loss procedure.** One
  engineer pretends their laptop is gone; the team walks Section 3
  step-by-step in a conference room. Duration: 60–90 min.
- **Annually, a real drill.** Restore from backup onto a clean Windows
  laptop end-to-end and verify (a) the pytest invariant suite passes
  140/140 and (b) a representative pipeline run completes against a
  representative site directory. Duration: half a day.
- **Each drill produces a one-page debrief** logged in
  `compliance/runbooks/drill_log.md` (`<TODO: create on first drill>`)
  with: date, scenario, attendees, runbook sections exercised, time-to-
  each-step, RTO/RPO targets met/missed, action items.

After any real P1 incident requiring BCP execution, the real-incident
debrief replaces the quarterly tabletop for that quarter.

**Cross-reference (added 2026-05-23 twenty-sixth follow-up):**
The quarterly BCP tabletop is consolidated at
`compliance/runbooks/quarterly_self_assessment.md` §3.6 alongside
the seven other quarterly cadences scattered across the framework +
runbook corpus (including the IR runbook §5 quarterly IR tabletop —
the two drills are scheduled in the same quarterly review window).
The substance of the BCP drill remains anchored in this §7; the
quarterly self-assessment runbook is the unifying schedule.

---

## 8. Honest scope statement

This is a **platform-internal BCP one-pager**, not a formal ISO/IEC 22301
Business Continuity Management System (BCMS). The two are intentionally
different in scope and rigor.

An accredited BCMS under ISO/IEC 22301 would include — and this document
explicitly does **not** include:

- A documented **Business Impact Analysis (BIA)** identifying every
  business process, its dependencies, and its maximum tolerable downtime.
- **Recovery Time Objectives per business-process layer** (not just
  deliverable class).
- A formal **Emergency Response Plan** distinct from the IR runbook.
- A formal **Crisis Communication Plan** covering customer, regulator,
  media, employee, and supplier channels.
- **Formal management review and approval** by an executive owner with
  documented sign-off cadence.
- **External testing by a certified body** (BSI, DNV, etc.).
- A **statement of applicability** under ISO 22301 with risk-treatment
  decisions.

Customers requesting full BCMS-level documentation should escalate to
per-tenant counsel and reference this document as the **platform-side
baseline**. The platform's posture (single-laptop, no SLA, no SaaS
surface) does not warrant a full BCMS today; this one-pager is the
appropriate-scope deliverable. The "basic" verdict on A.5.30 reflects
exactly this: one-pager BCP scoped to platform's actual posture;
"advanced" = formal BCMS under ISO 22301.

This plan is reviewed annually and after every P1 incident (severity per
IR runbook §2; "P1" is defined there). The next review is 2027-05-22 or
sooner.

---

## 9. Document control

### 9.1 Version

- **Current version**: v1.0
- **Last reviewed**: 2026-05-22
- **Next scheduled review**: 2027-05-22 (annual minimum); earlier if any
  P1 incident invokes this plan, or after any material change to the
  platform's posture (e.g. a move off single-laptop, a cloud surface
  added, a new operator-IT-team contract).

### 9.2 Change log

| Version | Date | Author | Summary of changes |
|---|---|---|---|
| v1.0 | 2026-05-22 | `compliance` agent | Initial authored BCP. Closes ISO/IEC 27001:2022 A.5.30 from Partial to Implemented (basic). Closes SOC 2 honest gap "no formal BCP documented." Six deliverable classes with explicit RTO/RPO + owner; laptop-loss / vendor-SDK / network-outage contingencies; quarterly+annual drill cadence per NIST SP 800-84; explicit non-BCMS scope statement. Cross-references IR runbook §3 C.5 and §3 E.5; `compliance/audit_log_retention.md`; `tnv/audit_log.py`; `requirements.txt`; `bin/*.ps1`. |

### 9.3 Approval log

| Role | Name | Date | Signature |
|---|---|---|---|
| Platform owner | `<TODO: assign>` | | |
| Compliance lead | `<TODO: assign>` | | |
| Operator IT lead | `<TODO: assign>` | | |
| Executive sponsor | `<TODO: assign>` | | |

---

## Cross-references

- `compliance/runbooks/incident_response.md` — IR runbook; this BCP picks
  up after the IR runbook's containment phase. §3 C.5 (lost/stolen
  laptop) and §3 E.5 (vendor SDK breakage) are the most relevant IR
  scenarios that this BCP picks up after.
- `compliance/audit_log_retention.md` — retention schedule; cross-
  referenced from Section 2 (audit-log row) and Section 6.
- `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.30 — closes
  the verdict transition from Partial to Implemented (basic) via this
  file.
- `compliance/frameworks/soc2_type_ii_scope.md` "Known gaps" — closes
  the "no formal BCP documented" honest gap via this file.
- `tnv/audit_log.py` — append-only JSONL contract that makes the
  audit-log restore in Section 6 trivial.
- `requirements.txt` — the frozen-state-of-the-platform anchor for the
  vendor-SDK contingency in Section 4.
- `install.ps1` and `bin/tnv-test.ps1` — operator-facing entrypoints
  invoked by the laptop-loss procedure in Section 3.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md` — the
  parent audit document; this BCP is the audit's tenth follow-up.
