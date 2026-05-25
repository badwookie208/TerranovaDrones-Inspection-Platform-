# Incident Postmortem Template — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-22 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead (primary author per RACI matrix §4.2 row 4); per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Parent runbook | `compliance/runbooks/incident_response.md` |
| Used by | Every P1 / P2 incident; recommended for any P3 with platform-bug root cause |

This is the standard postmortem template used for every P1 / P2
incident under the platform's incident-response runbook. P3 incidents
may use this template optionally. Postmortems are blameless: focus on
systems, not individuals.

**Change-management cross-reference (added 2026-05-23)**: Emergency-triggered changes (per `compliance/runbooks/change_management_procedure.md` §6 Emergency category — change category 10) require a postmortem within 5 business days. The postmortem document references the `change.merged` audit event's `commit_sha` and `details.approval_actors` (break-glass-elevation actors per access-control policy §6.5.3) as part of the Section 9 audit-trail preservation summary. Where an emergency change introduced an architectural pattern or deprecated an existing one, the postmortem's Section 7 action items typically include "author ADR-NNNN documenting the change" (per change-management procedure §6.6).

A completed postmortem is stored under
`compliance/incidents/<YYYY-MM-DD>-<short-slug>/postmortem.md`
(`<TODO: create the directory on first incident>`) and is retained
under the **7-year incident response record** retention class per
`compliance/audit_log_retention.md`.

---

## 1. Incident summary

| Field | Value |
|---|---|
| Incident ID | `<incident-id>` |
| Title | `<one-line>` |
| Severity | P1 / P2 / P3 |
| Runbook section invoked | `<e.g. A.1 Flyaway / C.4 Cross-tenant leak>` |
| Detected by | `<role / system>` |
| Detected at | `<UTC timestamp>` |
| Contained at | `<UTC timestamp>` |
| Recovered at | `<UTC timestamp>` |
| Affected tenants | `<list>` |
| Affected domains | `<methane / solar / substation / agriculture>` |
| Affected `model_version`s | `<list>` |
| Author of postmortem | `<name / role>` |
| Postmortem date | `<UTC date>` |

**One-paragraph summary**: `<3-5 sentences. What happened, what was
the customer-visible / regulator-visible impact, how did we contain it,
how did we restore.>`

---

## 2. Timeline

UTC timestamps. Include both platform-side and external events.

| Time (UTC) | Source | Event |
|---|---|---|
| `<HH:MM>` | `<role / system>` | `<event>` |
| `<HH:MM>` | `<role / system>` | `<event>` |

Minimum required timeline entries:

- First indicator (when the system / a human first saw something).
- Detection (when we *recognised* an incident).
- Notification chain start (first internal notification).
- External notification start (tenant / regulator / etc.).
- Containment complete.
- Investigation complete.
- Recovery complete.
- Postmortem opened.

---

## 3. Root cause

Single root cause statement. If multiple causes, separate root cause
from contributing factors.

**Root cause**: `<one paragraph>`

**Evidence**:

- `<file path / log entry / commit hash>`
- `<file path / log entry / commit hash>`

---

## 4. Contributing factors

Factors that made the incident more severe or harder to detect /
contain. Not the root cause.

- `<factor>`
- `<factor>`

---

## 5. What went well

Honest call-outs. The postmortem is blameless and pro-systems —
identify what worked so we keep doing it.

- `<observation>`
- `<observation>`

---

## 6. What went poorly

Honest call-outs. Specific, not personal. Focus on systems / processes
/ tooling.

- `<observation>`
- `<observation>`

---

## 7. Action items

Each item: clear owner, clear due date, clear acceptance criterion.

| ID | Description | Owner | Due | Acceptance | Status |
|---|---|---|---|---|---|
| AI-1 | `<action>` | `<owner>` | `<YYYY-MM-DD>` | `<how we know it's done>` | open / in progress / closed |
| AI-2 | `<action>` | `<owner>` | `<YYYY-MM-DD>` | `<how we know it's done>` | open / in progress / closed |

Action items typically include at least one of:

- A new pytest invariant case in `tests/test_invariants.py` covering
  the failure mode.
- A runbook update to `compliance/runbooks/incident_response.md`.
- A model-version stage-gate adjustment in
  `ml/inference/<domain>/_version.py`.
- A `compliance/agreements/<tenant>.yaml` update (BCSI handling
  agreement; access list).
- A clearance file update at `clearances/<site>.yaml`.
- A change to the audit-log schema or retention class in
  `compliance/audit_log_retention.md`.

---

## 8. Customer / regulator communication log

| Time (UTC) | Direction | Party | Channel | Summary |
|---|---|---|---|---|
| `<HH:MM>` | inbound / outbound | `<party>` | email / phone / portal | `<summary>` |
| `<HH:MM>` | inbound / outbound | `<party>` | email / phone / portal | `<summary>` |

Attach (or link to the audit-log entry for) every artefact shared
externally: copies of emails sent, copies of regulator forms
submitted, copies of tenant-facing notices.

---

## 9. Audit-trail preservation summary

Confirm the records preserved match the per-incident runbook's
audit-trail-preservation row. Per
`compliance/audit_log_retention.md`:

- `<resource>`: retention class `<class>`, retained until `<date>`.
- `<resource>`: retention class `<class>`, retained until `<date>`.

If a litigation hold is active, note the hold's identifier and
duration here.

---

## 10. Lessons learned

Two or three sentences capturing the durable lesson. This is the row
the next person reading this postmortem in 5 years will read first.

---

## Cross-references

- `compliance/runbooks/incident_response.md` — parent runbook
- `compliance/audit_log_retention.md` — retention classes
- `compliance/runbooks/drill_log.md` (`<TODO: create>`) — used if the
  incident triggered a drill-cycle update
