# Change Management Procedure — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-23 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead (High-risk approver per §5 approval matrix); per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Compliance agent | `compliance` (Anthropic Claude Code agent persona) |
| Authoring trigger | `docs/compliance/regulatory-threshold-audit-2026-05-22.md` twentieth follow-up; ISO/IEC 27001:2013 A.12.1.2 + A.14.2.2 (Partial); ISO/IEC 27001:2022 A.8.32 (Partial) — closed to **Implemented (basic)** by this procedure + one new audit event (`change.merged`, 20 → 21). |
| Companion documents | `compliance/frameworks/vulnerability_management.md` (§3C patch workflow IS the dep-bump change procedure); `compliance/frameworks/cloud_service_governance.md` (§4 opt-in / disable IS the vendor sub-service change procedure); `compliance/frameworks/independent_security_review_roadmap.md` (§5 pen-test remediation IS the security-finding change procedure); `compliance/frameworks/access_control_policy.md` §6.5 (break-glass IS the emergency-change identity path); `compliance/runbooks/incident_response.md` §E.5 (IR-triggered changes); `compliance/runbooks/business_continuity_plan.md` (laptop-loss = environment-level change); `compliance/runbooks/postmortem_template.md` (postmortem-triggered changes). |
| Review cadence | Annual minimum; sooner on any of: a new change category emerging (e.g., infrastructure-as-code rolls out, a CI pipeline is established), the reviewer agent's rubric changes materially, a new `KNOWN_EVENT_TYPES` schema-breaking change required. |
| Standards referenced | ISO/IEC 27001:2022 A.8.32 (Change management); ISO/IEC 27001:2013 A.12.1.2 (Change management) + A.14.2.2 (System change control procedures); NIST SP 800-53 CM-3 (Configuration Change Control); NIST SP 800-53 CM-4 (Impact Analyses); ITIL 4 "Change Enablement" practice (informational reference; this procedure does NOT adopt the full ITIL CAB / RFC model — see §8). |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required for any change-management decision that materially
alters how the platform handles tenant data; the procedure does not
interpret per-tenant contractual obligations on a tenant's behalf.**

This runbook documents how the operator proposes, reviews, approves,
executes, and rolls back changes to the TerranovaDrones Inspection
Platform. It is NOT a Change Advisory Board (CAB) charter, it is NOT a
release-train cadence document, and it does NOT introduce a formal
ticketing system. It IS a documented procedure formalising the
existing git + ADR + `reviewer` agent + pytest invariant suite path so
a tenant auditor can answer "how does this platform manage changes to
the code, dependencies, model versions, and compliance documents that
my data flows through?".

---

## Section 1 — Purpose & scope

### 1.1 Purpose

This procedure defines:

- The **twelve change categories** the platform recognises (Section 2).
- The **four-tier risk classification rubric** the operator uses to
  categorise a proposed change (Section 3).
- The **standard change workflow** — the trunk path that every
  Standard-tier change follows from "I want to change something" to
  "merged + audit event emitted" (Section 4).
- The **approval matrix** — who must approve for each risk tier
  (Section 5).
- The **per-category execution detail** — what is different for each
  of the twelve categories (Section 6).
- The **rollback procedures** per category (Section 7).
- The **honest scope statement** — what this procedure does NOT
  introduce and never will under the current platform posture
  (Section 8).

The runbook closes the following named gaps:

| Source document | Reference | Gap closed |
|---|---|---|
| `compliance/frameworks/iso_27001_control_map.md` | §A.12.1.2 (2013) Change management | "Partial — no formal ticketing" → Implemented (basic) |
| `compliance/frameworks/iso_27001_control_map.md` | §A.14.2.2 (2013) System change control procedures | Partial → Implemented (basic) |
| `compliance/frameworks/iso_27001_control_map.md` | §2.4 A.8.32 (2022) Change management | Partial → Implemented (basic) |
| `compliance/frameworks/soc2_type_ii_scope.md` | "Known gaps" §1 (no formal change-management ticketing system) | Closed at the procedure-documentation level; permanently capped at "basic" under the no-ticketing-system constraint |
| `compliance/questionnaires/caiq_v4_response_template.md` | CCC-01 / CCC-02 / CCC-03 / CCC-04 | "Partial" → "Implemented (basic)" with concrete anchors |
| `compliance/questionnaires/sig_lite_response_template.md` | J.1.x (IT Operations Management — change-management row) | "Partial" → "Implemented (basic)" |

### 1.2 Honest opening

The platform has **NO formal ticketing system** (no JIRA, no
ServiceNow, no Linear, no Asana, no GitHub Issues integration). It has
**NO Change Advisory Board (CAB)**. It has **NO release-train
cadence**. It has **NO automated deployment pipeline** (single-laptop
posture; "deployment" = git pull + venv refresh on the operator's
laptop). The existing path — git commits + per-PR review by the
`reviewer` agent + pytest invariant suite at `tests/test_invariants.py`
+ per-promotion ADRs under `docs/adr/` — IS the change-management
infrastructure. This procedure formalises that path; it does NOT add
new infrastructure.

"Implemented (basic)" = documented procedure + risk classification +
approval matrix + category-specific paths + rollback procedures + a
new `change.merged` audit event capturing the change record.
"Advanced" (NOT implemented and NOT on the roadmap unless the platform
owner explicitly decides to adopt ticketing) = formal ticketing system
+ CAB + release-train cadence + automated deployment + per-environment
promotion gates (dev → staging → prod). The "basic" cap is permanent
under the current platform shape; the procedure makes the cap
explicit so a tenant auditor does not expect more than the
single-laptop posture can deliver.

### 1.3 What "change" means in this procedure

Anything that mutates one of the following:

- **First-party source code** — `tnv/`, `frontend/`, `ml/`,
  `thermography/`, `geo/`, `backend/`, `tests/`, `scripts/`, `bin/`.
- **Pinned dependencies** — `requirements.txt` lines.
- **Model versions** — per-domain `MODEL_VERSION_REGISTRY` in
  `ml/inference/<domain>/_version.py` and the companion model card in
  `ml/cards/<domain>/`.
- **Compliance documents** — anything under `compliance/` and
  `docs/compliance/`.
- **Audit-log event registry** — `tnv/audit_log.py::KNOWN_EVENT_TYPES`.
- **Architecture decision records** — `docs/adr/`.
- **Vendor sub-service opt-ins / disables** — per the cloud-service
  governance framework's per-tenant cfg-flag-flip workflow.

### 1.4 In scope

- Changes to the seven artefact classes enumerated in §1.3 above.
- The reviewer-agent pre-merge rubric (per `.claude/agents/reviewer.md`).
- The pytest invariant suite (`tests/test_invariants.py`) as the
  regression catch.
- The `change.merged` audit-log event (new with this procedure; the
  21st event in `tnv/audit_log.py::KNOWN_EVENT_TYPES`).

### 1.5 Out of scope

- **The operator's underlying Windows OS** — patching, OS upgrades,
  endpoint-security configuration changes are operator-IT-team scope
  (consistent with the BCP, IR runbook, access-control policy, and
  cloud-service-governance scope statements).
- **Per-tenant `site.toml` configuration** — these are tenant +
  per-mission scope; the operator IT team owns the per-tenant config
  lifecycle. The per-tenant trigger-surface audit at
  `compliance/audit/per_tenant_trigger_surface.md` documents the
  per-tenant config surface.
- **Customer downstream systems** — once a deliverable is egressed
  (per `compliance/frameworks/data_leakage_prevention.md`), changes
  to the customer's own downstream processing are out of platform
  scope.
- **Vendor-internal change management** — Weights & Biases, Databricks
  Managed MLflow, DJI Terra, FLIR Tools, Pix4D each operate their own
  change-management programs (covered by their attestations per
  `compliance/audit/cloud_service_vendor_attestations.md`).
- **Master agreement / DPA template clause changes** — counsel-led,
  outside this technical-change procedure. The DPA template at
  `compliance/agreements/data_processing_addendum_template.md` IS
  versioned under git but contractual semantics are counsel-attested.

---

## Section 2 — Change categories

Twelve change categories the platform recognises. Each row identifies
the locus (where the change lands in the repo / system), the default
risk tier (overridable per change), the default approval flow, and the
audit anchor (how the change is recorded for later replay).

| # | Category | Locus | Risk default | Approval default | Audit anchor |
|---|---|---|---|---|---|
| 1 | Source code (first-party) | `tnv/` / `ml/` / `thermography/` / `frontend/` / `geo/` / `backend/` / `scripts/` / `bin/` Python + PowerShell | Standard | Reviewer agent + operator | Git commit SHA |
| 2 | Pinned dependency | `requirements.txt` | Standard (Critical if CVE-triggered) | Reviewer agent + operator + IT lead if CVSS ≥7.0 | Git commit SHA + `dependency.cve_found status=remediated` event |
| 3 | Model version | `ml/inference/<domain>/_version.py` `MODEL_VERSION_REGISTRY` | High-risk | Reviewer agent + operator + IT lead | Git commit SHA + model card entry under `ml/cards/<domain>/` |
| 4 | Compliance document | `compliance/` + `docs/compliance/` markdown | Routine | Reviewer agent | Git commit SHA + audit-doc follow-up section in `docs/compliance/regulatory-threshold-audit-2026-05-22.md` |
| 5 | Audit-log event registry | `tnv/audit_log.py::KNOWN_EVENT_TYPES` | High-risk (schema-lock change) | Reviewer agent + operator + IT lead | Git commit SHA + `compliance/audit_log_retention.md` entry |
| 6 | ADR / architectural decision | `docs/adr/` markdown | Standard | Reviewer agent + operator | Git commit SHA + ADR number (sequential) |
| 7 | Vendor sub-service opt-in | Per `compliance/frameworks/cloud_service_governance.md` §4.1; cfg flags `use_wandb` / `use_mlflow` / `wandb_project` / `mlflow_uri` | High-risk | Per-tenant counter-signature + operator + IT lead | Git commit SHA + `cloud_service.enabled` event |
| 8 | Vendor sub-service disable | Per cloud-service-governance §4.2 | Standard | Operator + IT lead | Git commit SHA + `cloud_service.disabled` event |
| 9 | Pen-test remediation | Per `compliance/frameworks/independent_security_review_roadmap.md` §5 | Critical / High / Medium per CVSS v4 | Reviewer agent + operator + IT lead (P1 / P2) | Git commit SHA + `external_review.finding_remediated` event |
| 10 | Emergency / IR-triggered | Per `compliance/runbooks/incident_response.md` §2.1 + §E.5 + §C.6 | Critical | Break-glass per `compliance/frameworks/access_control_policy.md` §6.5 + reviewer agent (post-fact within 5 business days) | Git commit SHA + IR event chain + mandatory postmortem |
| 11 | Masking-policy update | Per-tenant `[masking]` block in `site.toml` + per-delivery salt rotation per cloud-service-governance §3.3 | Per-tenant scope | Operator (per delivery) | `data.masked` event |
| 12 | Per-tenant configuration | Per `site.toml` for a given tenant; per-tenant `compliance/agreements/<tenant>.yaml`; per-site `clearances/<site>.yaml` | Per-tenant scope | Per-tenant DPA + tenant CIP officer where BCSI is in scope | Out of platform scope; operator IT team owns; cross-reference per-tenant trigger-surface audit |

### 2.1 One row per category — what the audit anchor means

Every category has at least ONE audit anchor that lets a regulator or
tenant auditor reconstruct the change after the fact:

- **Git commit SHA** — the universal audit anchor (every category has
  it). The commit message + PR description IS the platform's "ticket".
- **Specific audit-log event** — categories 2 / 7 / 8 / 9 / 11 each
  have a dedicated `KNOWN_EVENT_TYPES` event recording the change in
  the structured audit log. With this procedure, category 1 / 3 / 4 /
  5 / 6 / 10 ALSO carry `change.merged` (the 21st event introduced
  here) as a unifying anchor.
- **External document** — categories 3 (model card) / 4 (audit-doc
  follow-up section) / 6 (ADR number) / 10 (postmortem) carry an
  additional document-level anchor.

A single change MAY produce multiple audit anchors (e.g., a pinned-dep
bump triggered by a CVE produces git commit SHA + `dependency.cve_found
status=open` + `dependency.cve_found status=remediated` + `change.merged`
events). Multiple anchors are intentional: each carries a different
slice of the change context (the commit carries the diff; the CVE event
carries the CVSS score and OSV ID; the `change.merged` event carries
the risk tier and approval actors).

### 2.2 Category interaction notes

- **Category 1 (source code) frequently co-occurs with categories 4
  (compliance doc), 5 (audit event), and 6 (ADR).** A single PR may
  touch all four — e.g., the eighteenth follow-up (DLP framework)
  added a `deliverable.egressed` event AND a new framework document
  AND an A.8.12 control-map row update AND the corresponding pytest
  test expectation. Categorise the PR by the **highest-risk** category
  it touches; multi-category PRs follow the highest-risk approval
  path.
- **Category 9 (pen-test remediation) is a strict subset of category
  1 + category 2** — the remediation is a code or dep change, but the
  triage timeline + audit-event emission is governed by the
  independent-security-review roadmap. When the two procedures
  disagree, the pen-test roadmap §5 timeline takes precedence (its
  CVSS-keyed deadlines are external commitments).
- **Category 10 (emergency / IR-triggered) overrides every other
  category's approval flow** via the break-glass path. Once the
  emergency is contained, the change still completes the standard
  category's audit anchors (git SHA + relevant audit events) plus the
  mandatory postmortem (per `compliance/runbooks/postmortem_template.md`).
- **Category 7 (vendor sub-service opt-in) is the only category
  requiring per-tenant counter-signature** in addition to operator-side
  approval. The opt-in form at
  `compliance/agreements/cloud_service_opt_in_template.md` is the
  evidence artefact.

---

## Section 3 — Risk classification rubric

Four tiers. The operator self-classifies the proposed change before
opening the PR; the reviewer agent may push back and re-classify
during review.

### 3.1 Routine (low risk)

- **Definition**: zero behavioural change; documentation-only or
  formatting-only.
- **Examples**: typo fix in a compliance document; markdown
  reformatting; comment-only change in source code; whitespace fix;
  ADR cross-reference correction; renaming a section header in an
  existing compliance doc without altering semantics.
- **Approval flow**: reviewer agent only.
- **Pytest requirement**: must still pass (the reviewer agent re-runs
  it as part of the rubric).
- **ADR requirement**: not required.
- **Audit anchor**: git commit SHA + `change.merged` event with
  `risk_tier="routine"`.
- **Indicator that the operator mis-classified**: if the reviewer
  agent finds a Critical or Major finding, the change is NOT routine
  and must be re-classified upward.

### 3.2 Standard (medium risk)

- **Definition**: behavioural change with bounded blast radius; the
  default tier for most code, dep, and doc changes.
- **Examples**: bug fix; new feature add; non-Critical dep bump
  (CVSS v4 <7.0 OR non-CVE-triggered upgrade); new compliance doc; new
  ADR; new test case; new audit-event detail field (additive); new
  per-domain extractor.
- **Approval flow**: reviewer agent + operator.
- **Pytest requirement**: must pass; new tests required for the
  feature's invariants.
- **Training-script targeted-suite requirement (added 2026-05-23
  thirty-third follow-up)**: changes that touch any of the six
  `ml/training/<domain>/<script>.py` files specifically trigger
  `pytest tests/test_training_smoke.py` in addition to the full
  invariant suite. The smoke suite (20 tests; 6 scripts × 3 variants
  plus 2 agriculture backward-compat-bridge tests) is the targeted
  runtime gate for cfg-flag / Dataset / loss / checkpoint behaviour
  in `train(cfg)`. The full suite is still required; the targeted
  invocation is faster feedback during iteration and is the call the
  `reviewer` agent makes first when the diff touches an
  `ml/training/` script.
- **ADR requirement**: required if the change introduces a new
  pattern, deprecates an old one, OR makes a cross-domain choice.
- **Audit anchor**: git commit SHA + `change.merged` event with
  `risk_tier="standard"`.

### 3.3 High-risk (significant risk)

- **Definition**: change with cross-cutting blast radius OR
  schema-affecting change OR security-sensitive change.
- **Examples**:
  - **Schema lock change** — a detection record field rename or type
    change; the `tnv/<domain>.py::_is_publishable_model_version`
    contract change; a `_post_init__` tenant-isolation contract
    change.
  - **Model version stage promotion** — `-candidate` → `-shadow` or
    `-shadow` → `-prod`. The publishability gate refuses non-`-prod`
    rows; promotion is the act of opening that gate.
  - **Audit-log event registry addition or removal** — adding a new
    `KNOWN_EVENT_TYPES` member is high-risk because it expands the
    audit-log schema commitment; removing a member is schema-breaking
    and requires explicit `schema_version` increment (currently 1) in
    the event payload format.
  - **Cross-domain refactor** — touching more than one of `methane /
    solar / substation / agriculture` simultaneously.
  - **Pytest invariant suite changes** — adding, removing, or
    materially modifying a test in the 140-test suite; the suite IS
    the regression catch.
  - **Vendor sub-service opt-in** — per category 7 above.
  - **CVE-triggered dep bump with CVSS v4 ≥7.0** — escalates from
    Standard to High-risk per the vulnerability-management framework
    §3B triage rubric.
- **Approval flow**: reviewer agent + operator + IT lead.
- **Pytest requirement**: must pass; new tests required for the
  invariant being protected.
- **ADR requirement**: required (high-risk changes are architectural
  by definition).
- **Audit anchor**: git commit SHA + `change.merged` event with
  `risk_tier="high_risk"` + ADR reference in `details.adr_reference`.

### 3.4 Critical / Emergency (incident-triggered)

- **Definition**: change required to contain an active incident, OR
  to remediate an actively-exploited vulnerability, OR to respond to
  a regulator deadline. Time pressure forces the change to bypass
  some of the standard approval gates with post-fact reconciliation.
- **Examples**:
  - **Actively-exploited CVE in a pinned dep** (CISA KEV catalogue
    entry; CVSS v4 ≥9.0); per vulnerability-management framework §3B
    Critical tier — 48-hour fix window.
  - **Live-incident-triggered fix** during IR runbook §C.1 / §C.2 /
    §C.3 / §C.6 containment — e.g., a cross-tenant leak requiring
    immediate code-path patching, a BCSI disclosure requiring an
    immediate masking-policy enforcement.
  - **Immediate-deadline regulator records request** per IR runbook
    §D.1 — e.g., a regulator demands a destruction-certificate
    re-issue in the next 24 hours and the operator discovers a
    template defect.
- **Approval flow**: break-glass per access-control policy §6.5
  (Operator IT lead self-elevates without prior approval; ≤2-hour
  mandatory disclosure to platform owner + second person on the
  operator IT team; reviewer agent reviews post-fact within 5
  business days; mandatory postmortem within 5 business days per
  `compliance/runbooks/postmortem_template.md` and IR runbook §3 per
  incident "Postmortem trigger" row).
- **Pytest requirement**: best-effort during containment (the change
  may merge with failing peripheral tests if the failures are
  unrelated to the emergency); MUST be green by the post-fact reviewer
  agent review.
- **ADR requirement**: required by the postmortem deadline (5
  business days) if the emergency change introduced an architectural
  pattern or deprecated an existing one.
- **Audit anchor**: git commit SHA + `change.merged` event with
  `risk_tier="critical_emergency"` + IR event chain + postmortem
  reference + ADR reference (if applicable).
- **Honest scope**: break-glass is the operator IT team's mechanism
  per access-control policy §6.5.3. The platform-side audit-log event
  carries a free-form `details.pam_session_id` if the operator IT team
  records it; the platform does not validate the session ID against
  the PAM broker (best-effort cross-referencing per access-control
  policy §6.5.2 step 7).

---

## Section 4 — Standard change workflow (the trunk)

The trunk path the operator follows for a Standard-tier change. Routine
collapses steps 6 + 7 (no ADR; PR may be a small commit). High-risk
adds approval steps. Critical / Emergency follows the break-glass path
in §3.4 and post-reconciles via this trunk after containment.

### 4.1 Step-by-step

1. **Identify need.** The operator observes a bug, drafts a feature,
   responds to a CVE bulletin, or implements a compliance commitment.
   The platform has NO formal ticketing system; the operator captures
   the need in the future commit message + PR description.

2. **Branch from `main`** (or whatever the platform's mainline branch
   is named in the operator's git host).
   ```
   git checkout main
   git pull
   git checkout -b <kebab-case-description>
   ```
   Branch name convention: `<category-prefix>/<kebab-description>`
   where category-prefix is one of: `code` / `dep` / `model` /
   `compliance` / `audit` / `adr` / `vendor` / `pentest` / `ir` /
   `masking`. Examples: `code/methane-uncertainty-bounds-fix`,
   `dep/pillow-cve-2026-12345`, `compliance/change-management-procedure`.

3. **Make changes.** Code, docs, tests as needed. Follow the platform
   working agreements per `CLAUDE.md` (read before write; tenant
   isolation non-negotiable; geolocation mandatory; model version +
   CRS recorded; long jobs through queue; audit log everything;
   reviewer before declaring work done).

4. **Reviewer-agent pre-check.** The operator invokes the `reviewer`
   agent via `.claude/agents/reviewer.md` rubric against the diff.
   The reviewer agent runs the four-tier review priorities: 🔴
   Critical (secrets / tenant leakage / SQL-or-cmd injection / authz
   bypass / PII to logs / destructive ops without guard); 🟡 Warnings
   (error handling / unbounded queries / CRS bugs / thermal
   8-bit-vs-radiometric / hardcoded thresholds / missing tests); 🟢
   Suggestions (naming / structure / logging level / doc comments).
   When CI is established, this becomes automatic on PR open; today
   the operator triggers it locally.

5. **Pytest must pass.** Run `pytest tests/ -v` locally; the
   140-test invariant suite + the diff's new tests must all be green.
   The operator captures the pytest output in the PR description.
   When CI is established, the pytest run is automatic on PR open;
   today the operator runs locally and pastes the output.

6. **ADR if architectural.** If the change introduces a new pattern,
   deprecates an old one, or makes a cross-domain choice, an ADR is
   required. New ADR file at `docs/adr/ADR-NNNN-<kebab>.md`;
   sequential numbering (the current highest as of 2026-05-23 is
   ADR-0001 per `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md`,
   so the next is ADR-0002). Minimal template per the existing
   ADR-0001 shape:
   ```
   # ADR-NNNN: <decision title>
   ## Context
   <what's the situation>
   ## Decision
   <what we decided>
   ## Consequences
   <what happens because we decided this>
   ## Alternatives considered
   <what we didn't pick and why>
   ```
   Routine and most Standard PRs do not need an ADR; High-risk and
   Critical / Emergency PRs typically do.

7. **Open the PR with descriptive title + body.**
   - **Title**: imperative one-line summary (e.g., "Add deliverable
     egress audit event for DLP framework", "Bump Pillow to 11.4.0
     for CVE-2026-12345").
   - **Body**: context + change summary + test plan + linked ADR (if
     any) + risk-tier self-classification.
   - The PR description IS the platform's "ticket"; the git host's
     PR page is the change record's primary view.

8. **Reviewer agent reviews the PR.** Per `.claude/agents/reviewer.md`
   the reviewer agent reads the diff in context, re-runs the test
   suite if `Bash` is available, outputs findings as a markdown table
   grouped by severity with file:line references and concrete
   suggested fixes, and ends with a clear verdict: `APPROVE`,
   `APPROVE WITH NITS`, `REQUEST CHANGES`, or `BLOCK`. Critical
   findings block per the reviewer agent's hard rule.

9. **Approval per the matrix** (§5 below). Routine: reviewer agent
   verdict suffices. Standard: reviewer agent verdict + operator
   self-approve via merge. High-risk: reviewer agent verdict +
   operator + IT lead. Per-tenant scope categories (7 / 12): add
   per-tenant counter-signature.

10. **Merge.** Typically a merge commit (preserves the branch
    history); squash-merge for tiny PRs (Routine tier). The
    merge-commit SHA is the change's primary audit anchor.

11. **Emit `change.merged` event.** Auto-emitted via the post-commit hook
    when installed via `bin/install-git-hooks.ps1` (see §6.5 for the
    platform-meta audit log location and hook details). Manual fallback
    via `bin/tnv-emit-change.ps1` for operators who merge via a UI that
    does not trigger git hooks. Operator runs manually (formerly):
    ```python
    from pathlib import Path
    from tnv.audit_log import emit
    emit(
        site_dir=Path("<site_dir-for-the-tenant-impacted-OR-a-platform-scoped-pseudo-site>"),
        event_type="change.merged",
        severity="notice",
        tenant_id="<tenant-or-platform-wide>",
        site_id="<site-or-platform>",
        mission_id="<n/a-for-platform-changes>",
        domain="platform",  # or the affected domain
        actor=f"operator:{os.environ.get('USERNAME', 'unknown')}",
        details={
            "commit_sha": "<merged-commit-sha>",
            "pr_number": "<pr-number-or-null>",
            "change_category": "<one-of-the-12>",
            "risk_tier": "<routine|standard|high_risk|critical_emergency|per_tenant>",
            "approval_actors": ["reviewer-agent", "operator:<username>", ...],
            "adr_reference": "<docs/adr/ADR-NNNN.md or null>",
            "audit_doc_follow_up_section": "<twentieth follow-up or null>",
            "rollback": False,
            "prior_commit_sha": None,
        },
    )
    ```
    For platform-scoped changes (no specific tenant), the operator
    emits against a per-platform pseudo-site directory documented in
    a future onboarding checklist item; for tenant-scoped changes,
    the operator emits against each affected tenant's site directory
    (one event per affected tenant for clear per-tenant replay).

12. **Post-merge follow-up.** If the change adds a compliance
    commitment (e.g., a new audit-log event, a new ISO 27001 anchor),
    append a follow-up section to
    `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. The
    follow-up section's pattern is documented by the existing 19
    follow-ups; this change-management procedure is the 20th
    follow-up. Follow-ups are append-only by convention — existing
    follow-ups are never rewritten; corrections are appended as new
    follow-ups referencing the prior one.

13. **Rollback if needed** — Section 7.

### 4.2 What if the operator is also the IT lead?

In a single-person operator team, the operator IS the IT lead AND the
compliance lead AND the reviewer-agent invoker. The procedural
separation in §5 collapses to procedural-only: the SAME human plays
multiple roles. The audit log captures the actor name; the procedural
record is that the operator declared, when emitting `change.merged`,
which roles' approvals they exercised (e.g., `approval_actors=
["reviewer-agent", "operator:alice", "it-lead:alice"]`). This is
consistent with the access-control policy §6 honest-scope statement
that separation of duties is procedural-only on the single-laptop
platform; the same identity exercises multiple roles when the team
is small.

---

## Section 5 — Approval matrix

**Cross-reference (added 2026-05-23 twenty-fifth follow-up)**: the
unified platform-wide RACI matrix at
`compliance/frameworks/raci_matrix.md` (v1.0, 2026-05-23) §4.4
("Per-change operations matrix") documents the same six per-change
activities (source code change / dependency upgrade / model_version
promotion / compliance doc change / ADR / vendor sub-service opt-in
or disable) in the broader R / A / C / I framing against the
platform's 19-role taxonomy. The risk-tier approval matrix below is
the operational form of the §4.4 RACI matrix's "R" + "C" columns;
the RACI matrix's "A" column anchors the Platform owner as
Accountable on every per-change activity.

| Risk tier | Reviewer agent | Operator | IT lead | Per-tenant DPA |
|---|---|---|---|---|
| Routine | ✓ | — | — | — |
| Standard | ✓ | ✓ | — | — |
| High-risk | ✓ | ✓ | ✓ | — |
| Critical / Emergency | ✓ (post-fact OK in break-glass) | ✓ (break-glass per access-control policy §6.5) | ✓ (within ≤2h disclosure window) | — |
| Per-tenant scope (categories 7 / 11 / 12) | (advisory) | ✓ | (advisory) | ✓ |

### 5.1 Approval semantics

- **Reviewer agent ✓** = a `APPROVE` or `APPROVE WITH NITS` verdict
  from the `.claude/agents/reviewer.md` rubric.
- **Operator ✓** = the operator clicks "merge" on the PR (or
  equivalently runs `git merge` locally). The operator's Windows
  username is captured in the `change.merged` event's
  `approval_actors` array.
- **IT lead ✓** = the operator IT lead (per access-control policy §2)
  attests in the PR conversation (a PR comment, a slack-ack screenshot
  pasted into the PR, a signed git tag) that the change has IT-lead
  approval. In a single-person team, this collapses to the operator
  attesting both roles in the audit event.
- **Per-tenant DPA ✓** = a counter-signed
  `compliance/agreements/cloud_service_opt_in_template.md` (for
  category 7) or the corresponding per-tenant fill-in (for category
  11 / 12) is on file at `compliance/agreements/<tenant>.yaml`.

### 5.2 Honest scope — procedural, not technological

The approval matrix is procedural — the operator's Windows account is
the same identity used for all approvals. The audit log captures
who-did-what via the actor name and `approval_actors` field. **The
separation is by procedure, not by token.** This is consistent with
access-control policy §6 (separation of duties is procedural-only on
the single-laptop platform) and is honestly documented in §8 below
as the permanent ceiling.

A tenant auditor asking "show me the technological enforcement that
prevents the operator from merging a high-risk change without IT-lead
approval" gets an honest answer: the platform does not technologically
enforce this; the procedure documents the expected approval flow; the
audit log captures the declared `approval_actors`; an auditor seeking
to falsify the record would need to falsify the audit log (which is
append-only with HMAC integrity per `compliance/audit_log_retention.md`).

---

## Section 6 — Per-category execution detail

A sub-section per category from Section 2 with the specifics. Where a
category is fully covered by an existing framework, this section
cross-references rather than duplicates.

### 6.1 Category 1 — Source code (first-party)

The trunk workflow per §4 above. Default risk tier: Standard. Common
escalations to High-risk: schema lock changes; cross-domain refactors;
pytest invariant suite changes; security-sensitive code paths (anything
touching `tnv/masking.py`, `tnv/audit_log.py`, the publishability gate,
the NERC CIP gate). The reviewer agent's domain-specific gotchas list
in `.claude/agents/reviewer.md` is the operative checklist.

### 6.2 Category 2 — Pinned dependency

Per `compliance/frameworks/vulnerability_management.md` §3C (patching
workflow). The procedure IS:

1. Branch (e.g., `dep/pillow-cve-2026-12345`).
2. Update `requirements.txt`; update the comment header above the
   bumped line with the rationale (CVE ID + CVSS + OSV link if
   CVE-triggered; "routine upgrade" + changelog summary if not). The
   canonical pattern is the recent `streamlit==1.57.0` bump (from
   1.45.1) with the comment block documenting the bump rationale.
3. Run `bin/tnv-sca-scan.ps1 -EmitAuditEvent -SiteDir <site_dir>`
   before to capture the pre-upgrade `dependency.cve_found
   status=open` event; after to confirm the upgrade closes the finding.
4. Run `pip install --upgrade <package>==<new-version>` in the venv.
5. Run `pytest tests/ -v`.
6. Reviewer agent pre-check.
7. Open PR; reviewer agent reviews.
8. Merge.
9. Emit `dependency.cve_found status=remediated` event with the fix
   version and remediation commit SHA (per the existing event schema
   in `tnv/audit_log.py`).
10. Emit `change.merged` event with `change_category="pinned_dependency"`.

Risk tier escalates to Critical if CVSS v4 ≥9.0 OR the CVE is on the
CISA KEV catalogue — that is the IR §E.5 CVE-escalation path.

### 6.3 Category 3 — Model version

Promotion through stages: `scaffold → candidate → shadow → prod`. Each
stage transition is High-risk per the publishability gate semantics
in `tnv/<domain>.py::_is_publishable_model_version`. The procedure IS:

1. Branch (e.g., `model/methane-leak-detector-v3-shadow-to-prod`).
2. Update the `MODEL_VERSION_REGISTRY` in
   `ml/inference/<domain>/_version.py`.
3. Update the model card under `ml/cards/<domain>/<model>.md` with
   the new stage entry (the model card IS the regulatory-citation
   evidence base; see audit-log retention's "What gets retained"
   matrix for the 25-30-year solar warranty horizon and the equivalent
   per-domain retention classes).
4. Run `pytest tests/ -v`.
5. Open PR; reviewer agent reviews.
6. IT lead attests.
7. Merge.
8. Emit `change.merged` with `change_category="model_version"`,
   `risk_tier="high_risk"`, and `details.adr_reference` if the
   promotion is accompanied by an ADR (most stage promotions are).

**Demotion** (revoking a stage; e.g., a `-prod` model is demoted to
`-shadow` because a drift was discovered) is Critical / Emergency:
the demotion implies a discovered defect impacting in-flight
customer-facing deliverables. The IR runbook §B.4 (model_version
drift) is the parallel containment procedure. The `change.merged`
event carries `risk_tier="critical_emergency"` and `rollback=true`
with `prior_commit_sha` set to the original promotion commit.

### 6.4 Category 4 — Compliance document

Compliance documents are append-only-ish: existing content is not
rewritten; corrections are appended as new follow-up sections,
referencing the prior section. The canonical pattern is the
`docs/compliance/regulatory-threshold-audit-2026-05-22.md` follow-up
chain — 19 follow-ups exist as of 2026-05-23 (this work adds the
20th). The procedure IS:

1. Branch (e.g., `compliance/change-management-procedure`).
2. Add the new compliance content (new file OR new follow-up section
   in an existing file).
3. Update the relevant `compliance/frameworks/iso_27001_control_map.md`
   row if the change closes or refines an ISO 27001 verdict.
4. Update `compliance/frameworks/soc2_type_ii_scope.md` "Known gaps"
   if the change closes one.
5. Update the corresponding CAIQ / SIG questionnaire row if the change
   alters the prepared customer-questionnaire response.
6. Run `pytest tests/ -v` (most compliance-doc changes have no test
   impact; if the change adds a `KNOWN_EVENT_TYPES` entry, the
   `test_audit_log_known_event_types_documented` test must be
   updated).
7. Open PR; reviewer agent reviews.
8. Merge.
9. Emit `change.merged` with `change_category="compliance_document"`,
   `risk_tier="routine"` (typo / reformatting) or `"standard"` (new
   content / new follow-up).

### 6.5 Category 5 — Audit-log event registry

The registry is `KNOWN_EVENT_TYPES = frozenset({...})` in
`tnv/audit_log.py`. **Additions are non-breaking** (existing readers
ignore unknown event types under the soft-validation contract in
`emit()`); **removals are schema-breaking** and require explicit
`schema_version` increment in the event payload format (currently
`_SCHEMA_VERSION = 1`). The procedure IS:

**For an addition** (most common — the registry has grown from 10 to
20 events across the follow-up chain; this work makes it 21):

1. Branch (e.g., `audit/change-merged-event`).
2. Add the new event name to `KNOWN_EVENT_TYPES`.
3. Add a comment block above the registry documenting the new event's
   semantics, severity, details schema, retention class, and the
   compliance commitment driving the addition (follow the existing
   pattern — every event has a comment block per the file's current
   state).
4. Update `tests/test_invariants.py::test_audit_log_known_event_types_documented`
   to expect the new count and include the new event in the `expected`
   set.
5. Update `compliance/audit_log_retention.md` with a section
   documenting the new event type's details, retention class, and the
   driving compliance commitment.
6. Run `pytest tests/ -v` — the registry test must pass.
7. Open PR; reviewer agent reviews.
8. IT lead attests (audit-log schema is a regulator-facing commitment;
   IT lead approval is mandatory).
9. Merge.
10. Emit `change.merged` with `change_category="audit_log_event"`,
    `risk_tier="high_risk"`.

**For a removal** (schema-breaking; has not occurred to date):

1. The same branch / PR shape, plus:
2. Increment `_SCHEMA_VERSION` from 1 to 2 in `tnv/audit_log.py`.
3. Document the schema-version migration in
   `compliance/audit_log_retention.md` with the cutover date and the
   per-event removal rationale.
4. IT lead attests + reviewer agent reviews.
5. `change.merged` event carries `risk_tier="critical_emergency"` if
   the removal is incident-driven OR `"high_risk"` if planned.

#### 6.5.1 Platform-meta audit log — auto-emit via post-commit hook (v1.1 addition)

**Location**: `compliance/audit/platform_meta_audit_log.jsonl` (new; repo-root relative).

**Why a separate file**: `change.merged` events are PLATFORM-LEVEL events not bound
to a specific tenant. Placing them in a per-site `<site_dir>/analysis/audit_log.jsonl`
would require choosing an arbitrary tenant directory for a cross-cutting event.
Instead the platform-meta audit log uses the same JSONL schema as per-site logs
(identical `schema_version`, same `KNOWN_EVENT_TYPES`, same append-only semantics)
but sets `tenant_id`, `site_id`, `mission_id`, and `domain` to the synthetic
literal `"platform"`. Retention class: life-of-platform per `compliance/audit_log_retention.md`
Platform-meta audit log section — same regulator-audit-trail floor as per-site logs.

**Change-category heuristic (first-match-wins, `tnv/post_commit_hook.py::categorize_files`)**:

| Priority | Pattern | Category |
|---|---|---|
| 1 | `tests/*` | `source_code` |
| 2 | `requirements.txt` | `pinned_dependency` |
| 3 | `ml/inference/*/_version.py` | `model_version` |
| 4 | `ml/cards/*.md` | `model_version` |
| 5 | `tnv/audit_log.py` | `audit_log_event_registry` |
| 6 | `docs/adr/*.md` | `adr` |
| 7 | `compliance/*` or `docs/compliance/*` | `compliance_document` |
| 8 | `tnv/*.py`, `ml/inference/*.py`, `thermography/*.py`, `frontend/*.py`, `geo/*.py`, `backend/*.py`, `scripts/*.py`, `bin/*.py` | `source_code` |
| 9 | (default) | `other` |

**Risk-tier defaults** (`tnv/post_commit_hook.py::infer_risk_tier`):

| Category | Default tier |
|---|---|
| `audit_log_event_registry` | `high_risk` |
| `model_version` | `high_risk` |
| `pinned_dependency` | `standard` (CVE-escalation via SCA scan) |
| `compliance_document` | `routine` |
| `source_code` | `standard` |
| `adr` | `standard` |
| `other` | `standard` |

**Best-effort failure mode**: if `git` is unavailable (e.g. Windows laptop without
git on PATH), if the platform-meta log is not writable, or if commit-metadata
extraction fails, the hook logs at `logger.error` and exits 0. Git operations are
NEVER blocked. This is the same best-effort contract as `tnv/audit_log.emit()`.

**Install**: `.\bin\install-git-hooks.ps1` — copies `scripts/git_hooks/post-commit`
to `.git/hooks/post-commit`. Manual fallback: `.\bin\tnv-emit-change.ps1`.

### 6.6 Category 6 — ADR / architectural decision

Sequential numbering (`docs/adr/ADR-NNNN-<kebab>.md`). The current
highest ADR number as of 2026-05-23 is `ADR-0001`
(`docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md`), so the next is
`ADR-0002`. ADRs are immutable once merged: a superseded ADR adds a
`Superseded by: ADR-NNNN` line at the top and links to the
superseding ADR; the original Decision / Context / Consequences /
Alternatives sections are NOT rewritten. The procedure IS:

1. Branch (e.g., `adr/0002-tenant-isolation-dataclass-postinit`).
2. Add the new ADR file.
3. Update any existing ADRs that this new ADR supersedes (add the
   `Superseded by` line at the top of the prior ADR).
4. Run `pytest tests/ -v` (most ADRs have no test impact).
5. Open PR; reviewer agent reviews.
6. Merge.
7. Emit `change.merged` with `change_category="adr"`,
   `risk_tier="standard"`, and `details.adr_reference` set to the new
   ADR path.

### 6.7 Category 7 — Vendor sub-service opt-in

Per `compliance/frameworks/cloud_service_governance.md` §4.1. The
opt-in IS High-risk because it activates an outbound data flow to a
third-party vendor (W&B, Databricks Managed MLflow). The per-tenant
opt-in form at `compliance/agreements/cloud_service_opt_in_template.md`
is the approval evidence. The procedure IS:

1. Operator obtains tenant counter-signature on the opt-in form.
2. File the signed form to `compliance/agreements/<tenant>.yaml`
   sub-directory.
3. Branch (e.g., `vendor/acme-energy-use-wandb-opt-in`).
4. Flip the cfg flag (`use_wandb=true`, `wandb_project=<project>`,
   `use_mlflow=true`, `mlflow_uri=<uri>` per cloud-service governance
   §2).
5. Run `pytest tests/ -v`.
6. Open PR; reviewer agent reviews; IT lead attests.
7. Merge.
8. Emit `cloud_service.enabled` event per the existing event schema.
9. Emit `change.merged` with `change_category="vendor_optin"`,
   `risk_tier="high_risk"`.

### 6.8 Category 8 — Vendor sub-service disable

Per cloud-service governance §4.2. Disablement is Standard (lower
risk than enablement — disabling stops a data flow rather than
starting one). The procedure mirrors §6.7 but with the cfg flag
flipped off and the `cloud_service.disabled` event emitted. The
`disablement_trigger` details field captures the reason
(`contract_terminated` / `attestation_expired` / `vendor_breach` /
`tenant_request`). The vendor's deletion attestation reference is
captured in `vendor_deletion_attestation_reference` per the existing
event schema. `change.merged` event carries
`change_category="vendor_disable"`, `risk_tier="standard"`.

### 6.9 Category 9 — Pen-test remediation

Per `compliance/frameworks/independent_security_review_roadmap.md`
§5 findings-management procedure. CVSS v4 scoring drives the triage
tier and the fix-and-retest deadline:

| Severity | CVSS v4 | Fix window | Retest deadline |
|---|---|---|---|
| P1 (Critical) | ≥9.0 | 30 days | 30 days |
| P2 (High) | 7.0-8.9 | 90 days | 90 days |
| P3 (Medium / Low) | <7.0 | Next release | Next release |

The procedure IS the trunk workflow (§4) plus:

1. Vendor delivers the finding (per pen-test engagement).
2. Operator triage routes the finding through IR runbook severity
   tiers (P1 / P2 / P3 per the roadmap §5 step 2).
3. Branch (e.g., `pentest/PEN-2026-Q3-014-csrf-fix`).
4. Code fix; pytest; reviewer agent.
5. PR; reviewer agent reviews; IT lead attests (P1 / P2 mandatory).
6. Merge.
7. Vendor retest; clean retest letter filed under
   `compliance/audit/external_reviews/<year>/`.
8. Emit `external_review.finding_remediated` event per the existing
   event schema (CVSS v4 score, severity tier, remediation commit
   SHA, retest letter reference, effective date).
9. Emit `change.merged` with `change_category="pentest_remediation"`,
   `risk_tier` matching the finding's severity tier
   (`critical_emergency` for P1; `high_risk` for P2; `standard` for
   P3).

### 6.10 Category 10 — Emergency / IR-triggered

Per `compliance/runbooks/incident_response.md` §2.1 + §E.5 + §C.6, and
the break-glass procedure in `compliance/frameworks/access_control_policy.md`
§6.5.3. The procedure IS:

1. Incident detected; IR runbook §2 severity classification (P1 / P2 /
   P3) and §3 per-incident sub-section applied.
2. Operator IT lead invokes break-glass per access-control policy
   §6.5.3 (self-elevation via PAM-broker break-glass vault for P1 /
   regulator-deadline / IR §C.6 containment).
3. Emergency change is committed (branch + code fix + minimal
   testing). Pytest is best-effort during containment.
4. ≤2-hour mandatory disclosure to platform owner + second person on
   the operator IT team per access-control policy §6.5.3 step 3.
5. Mandatory postmortem within 5 business days per
   `compliance/runbooks/postmortem_template.md` and IR runbook §3
   "Postmortem trigger" per-incident row.
6. Reviewer agent reviews post-fact within 5 business days; if Critical
   or Major findings, follow-up PR opened to address (standard trunk
   path).
7. Emit `change.merged` event with `change_category="emergency_ir"`,
   `risk_tier="critical_emergency"`, `details.approval_actors`
   listing the break-glass-elevation actors, `details.adr_reference`
   if the emergency change introduced an architectural pattern.
8. The postmortem document references the `change.merged` commit
   SHA and the IR-event-chain audit events.

### 6.11 Category 11 — Masking-policy update

Per-delivery scope. The per-tenant `[masking]` block in
`site.toml` governs the policy; the per-delivery salt is rotated per
cloud-service-governance §3.3. Operator authority — the operator
decides per delivery whether to apply masking; per-tenant DPA dictates
the per-tenant default. The procedure IS:

1. Operator runs the per-tenant export with the masking flags set
   (per `tnv/masking.py::MaskingPolicy`).
2. `data.masked` event emitted per the existing event schema
   (deliverable path, policy summary, record count, witness hash of
   the salt).
3. `change.merged` event emitted with
   `change_category="masking_policy"`, `risk_tier="per_tenant"`,
   `details.approval_actors=["operator:<username>"]` only (per-tenant
   scope is operator authority for the per-delivery decision; the
   per-tenant DPA fill-in covers the policy commitment).

The git-history audit anchor is the `site.toml` commit (if the
`[masking]` block is committed to git for the tenant's directory) OR
the operator's record of the per-delivery override (kept in the
operator's per-tenant onboarding checklist).

### 6.12 Category 12 — Per-tenant configuration

Out of platform scope. The operator IT team owns the per-tenant
config lifecycle; the per-tenant trigger-surface audit at
`compliance/audit/per_tenant_trigger_surface.md` documents the
per-tenant config surface (which platform behaviours are driven by
per-tenant `site.toml` keys). The procedure for per-tenant config
changes is governed by the per-tenant DPA + the tenant CIP officer
(where BCSI is in scope per `clearances/<site>.yaml`); the platform
does not own the change-management procedure for category 12. This
procedure documents the boundary; tenants asking "what is the
platform-side change-management procedure for my `site.toml`?" get an
honest answer: the platform does not own it; the operator IT team and
per-tenant DPA govern.

---

## Section 7 — Rollback procedures

Per change category. Rollback is itself a change — it follows the
same trunk workflow with the addition that `change.merged` event
carries `rollback=true` and `prior_commit_sha` set to the
being-rolled-back commit.

### 7.1 Source code (category 1)

```
git revert <sha>
```

Open a new PR with the revert; reviewer agent reviews; pytest must
still pass (the original commit's tests presumably still exist; if
the rollback removes a test, the rollback is itself a high-risk
change requiring IT-lead attestation). Merge the revert PR. The
revert IS the rollback; the original commit is preserved in git
history (the platform does NOT force-push or rewrite history).

`change.merged` event: `rollback=true`, `prior_commit_sha=<original>`,
`change_category="source_code"`, `risk_tier` typically `"standard"`
(rolling back a Standard change) but can be `"high_risk"` if the
original was high-risk or if the rollback itself impacts schema /
publishability / NERC CIP gate.

### 7.2 Pinned dependency (category 2)

Restore the previous pin in `requirements.txt`:
```
pip install --upgrade <package>==<prev-version>
```
Run `pytest tests/ -v`; re-scan via `bin/tnv-sca-scan.ps1`. If the
rollback is because the upgraded version had an unexpected CVE OR
broke a pipeline, document the rationale in the PR description and
in the comment header above the now-restored pin. Emit a
`dependency.cve_found` event with `status=remediated` for the
ORIGINAL CVE (if applicable) being un-fixed and a new
`dependency.cve_found` event with `status=open` if the rollback
re-introduces a known CVE (the latter is honest disclosure: rolling
back to an older version may re-introduce a vulnerability the
operator is accepting risk on temporarily).

`change.merged` event: `rollback=true`,
`change_category="pinned_dependency"`.

### 7.3 Model version (category 3)

Demote the stage in `_version.py`. Update the model card with the
demotion entry (the model card chronicles the full lifecycle — every
promotion AND every demotion). `change.merged` event:
`rollback=true`, `change_category="model_version"`,
`risk_tier="critical_emergency"` (demotion implies a discovered
defect, which is incident-grade per IR §B.4).

### 7.4 Compliance document (category 4)

Two paths:

- **Git revert** if the document content is materially incorrect and
  was added in error (rare; compliance documents are usually correct
  as authored). The revert follows §7.1.
- **Append-only correction** (more common, by convention). Rather
  than reverting the prior follow-up, add a NEW follow-up section
  noting the correction and superseding the prior section. The prior
  section is left in place so the historical record is preserved.
  This is the canonical pattern across the 19 existing follow-ups —
  none of which have been git-reverted.

### 7.5 Audit-log event registry (category 5)

Events themselves are immutable (append-only audit log per
`tnv/audit_log.py`). Rolling back an event-type ADDITION is a
removal (schema-breaking): see §6.5 "For a removal". Rolling back a
SEMANTIC change (a change to what `details` carries for an existing
event type) also requires `schema_version` increment in the event
payload. The `change.merged` event for the rollback carries
`rollback=true`, `change_category="audit_log_event"`,
`risk_tier="high_risk"` (planned removal) or `"critical_emergency"`
(incident-driven removal).

### 7.6 Emergency (category 10)

Once break-glass has been invoked, rollback follows the standard
category rules for the underlying change (if it was a source-code
change, §7.1; if it was a model demotion, §7.3; etc.). The postmortem
document records the rollback decision and references the
`change.merged` rollback event. There is no separate "break-glass
rollback" path; the break-glass identity elevation may be re-invoked
to perform the rollback if time-pressure remains, but the change
itself rolls back via the standard category rules.

### 7.7 Vendor sub-service opt-in (category 7)

Rollback = disable (per category 8). Emit `cloud_service.disabled`
with `disablement_trigger="tenant_request"` (if the tenant requests
the rollback) OR the appropriate trigger value. Then emit
`change.merged` with `rollback=true`, `change_category="vendor_disable"`,
`prior_commit_sha=<original-opt-in-commit>`.

### 7.8 Masking-policy update (category 11)

The per-delivery masking decision is itself the artefact; rollback
within a delivery is "re-issue the deliverable with the corrected
masking policy". The `data.masked` event for the original delivery
is NOT removed (events are immutable); a new `data.masked` event is
emitted for the re-issued delivery and the `change.merged` event for
the re-issue carries `rollback=true` and `prior_commit_sha=<original
delivery's site.toml commit>`.

---

## Section 8 — Honest scope statement + document control

### 8.1 "Implemented (basic)" PERMANENT CEILING

This procedure formalises the existing git + ADR + reviewer-agent +
pytest invariant suite path. It does NOT add a formal ticketing
system (no JIRA, no ServiceNow, no Linear, no Asana, no GitHub Issues
integration). It does NOT add a Change Advisory Board (CAB). It does
NOT add a release-train cadence. It does NOT add an automated
deployment pipeline. **These remain explicitly out of scope.** The
ceiling is permanently "basic" unless the platform owner adopts
ticketing.

The git history IS the change record; commit messages + PR
descriptions are the audit trail. Per-tenant audits requesting
CMDB-style change records should receive:

- The list of git commit SHAs filtered to the audit window (from
  `git log --since=<start> --until=<end>`).
- The compliance-doc follow-up section list (filtered to the audit
  window).
- The audit-log `change.merged` events (when emission is established).
- The reviewer-agent verdict references in the PR descriptions (when
  the operator captures the verdict text in the PR body).

### 8.2 What "Advanced" would look like (NOT adopted)

If the platform owner ever decides to escalate from "basic" to
"advanced", the work items would be:

- **Adopt a ticketing system** — JIRA, GitHub Issues, Linear, Asana,
  or equivalent — and require every change to be associated with a
  ticket number.
- **Establish a Change Advisory Board (CAB)** — a recurring meeting
  (typically weekly) where High-risk and Critical changes are
  pre-approved.
- **Adopt a release-train cadence** — bi-weekly or monthly releases
  with explicit freeze windows.
- **Build an automated deployment pipeline** — CI / CD with explicit
  promotion gates (dev → staging → prod) and automated rollback on
  test failure.
- **Per-environment promotion gates** — currently the platform has
  only the per-tenant `site_dir` shape; "environments" do not exist
  as a first-class concept on the single-laptop platform.

None of the above is in scope today. The procedure's "basic" cap
preserves this scope honestly.

### 8.3 What this procedure introduced (v1.0 original) and what was added in v1.1

**v1.0 (2026-05-23) original:**

- `KNOWN_EVENT_TYPES` extension (20 → 21) in `tnv/audit_log.py`.
- Matching `test_audit_log_known_event_types_documented` expectation bump in
  `tests/test_invariants.py`.
- Documentation-only: no post-commit hook, no auto-emission.

**v1.1 (2026-05-23) — post-commit hook closure:**

This work closes the "operator-emitted, not auto-emitted" gap explicitly
documented in §8.3 v1.0 above. The following artefacts were added:

- **`tnv/post_commit_hook.py`** (NEW): Python helper that emits
  `change.merged` for the most recent git commit. Reads commit metadata via
  `git log -1` and `git diff-tree`. Maps changed files to a change_category
  via the 8-pattern heuristic documented in §6.5 below. Writes to the new
  platform-meta audit log at `compliance/audit/platform_meta_audit_log.jsonl`.
  Best-effort: all failure paths exit 0.
- **`scripts/git_hooks/post-commit`** (NEW): POSIX sh git hook template that
  invokes `python -m tnv.post_commit_hook` after every commit. The template
  lives in the repo tree; the installer copies it to `.git/hooks/post-commit`.
- **`bin/install-git-hooks.ps1`** (NEW): PowerShell installer that copies the
  hook template into `.git/hooks/post-commit`. Prompts on existing hook;
  offers overwrite or side-by-side `.tnv` install.
- **`bin/tnv-emit-change.ps1`** (NEW): Manual fallback for operators who merge
  via a UI (GitHub/GitLab web UI, VS Code source-control panel, etc.) that does
  not trigger git hooks.
- **`tests/test_invariants.py`** Section L: 17 new tests covering the
  categorize_files heuristic (all 8 categories + edge cases), infer_risk_tier,
  emit_change_merged success path, append semantics, rollback fields, risk-tier
  override, best-effort on git failure, best-effort on write failure, and the
  synthetic platform ID invariant. Total: 140 + 17 = 157 tests, all passing.

**No new vendor-attestation verification beyond what already exists.**
This procedure is documentation only beyond the hook machinery; no new vendor
lookups, no new attestation pulls.

### 8.4 Cross-references

- `compliance/frameworks/iso_27001_control_map.md` §A.12.1.2 (2013)
  + §A.14.2.2 (2013) + §2.4 A.8.32 (2022) — the control rows this
  procedure closes from Partial to Implemented (basic).
- `compliance/frameworks/soc2_type_ii_scope.md` "Known gaps" §1 — the
  honest gap closed at the procedure-documentation level.
- `compliance/frameworks/vulnerability_management.md` §3C — the
  patch-workflow IS the change-management procedure for category 2
  (pinned dependency). Cross-referenced from §6.2 above.
- `compliance/frameworks/cloud_service_governance.md` §4 — the
  opt-in / disable IS the change procedure for categories 7 and 8.
  Cross-referenced from §6.7 + §6.8.
- `compliance/frameworks/independent_security_review_roadmap.md` §5 —
  the findings-management procedure IS the change procedure for
  category 9 (pen-test remediation). Cross-referenced from §6.9.
- `compliance/frameworks/access_control_policy.md` §6.5 — the
  break-glass procedure for category 10 (Emergency / IR-triggered).
  Cross-referenced from §3.4 + §6.10.
- `compliance/runbooks/incident_response.md` §E.5 — vendor-SDK
  breakage; IR-triggered changes. Cross-referenced from §6.10.
- `compliance/runbooks/business_continuity_plan.md` — laptop-loss =
  environment-level change. Cross-referenced from §1.5 (operator's
  Windows OS is out of platform scope).
- `compliance/runbooks/postmortem_template.md` — emergency-triggered
  changes require a postmortem within 5 business days per
  access-control policy §6.5.3 + IR runbook §3 "Postmortem trigger".
- `.claude/agents/reviewer.md` — the reviewer-agent pre-merge rubric;
  the heart of the approval matrix.
- `tests/test_invariants.py` — the 140-test invariant suite; the
  regression catch.
- `tnv/audit_log.py::KNOWN_EVENT_TYPES` — the 21-event registry
  including `change.merged` (new with this procedure).
- `docs/adr/` — the ADR directory; ADRs are the architectural-decision
  record.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md` —
  follow-up chain; this procedure adds the 20th follow-up.

### 8.5 Document control

| Field | Value |
|---|---|
| Current version | v1.0 — 2026-05-23 |
| Last reviewed | 2026-05-23 |
| Next scheduled review | 2027-05-23 (annual minimum); earlier on any of: a new change category emerging, the `reviewer` agent's rubric changing materially, a schema-breaking change to the audit-log event registry. |

### 8.6 Change log

| Version | Date | Author | Summary |
|---|---|---|---|
| v1.0 | 2026-05-23 | `compliance` agent | Initial authored procedure. Closes ISO/IEC 27001:2013 A.12.1.2 + A.14.2.2 + ISO/IEC 27001:2022 A.8.32 from **Partial** to **Implemented (basic)**. Eight sections: purpose & scope (in/out of scope + honest opening on no-ticketing baseline); twelve change categories with audit anchors; four-tier risk classification rubric (Routine / Standard / High-risk / Critical-Emergency); standard change workflow (13-step trunk path); approval matrix (per risk tier); per-category execution detail (12 sub-sections cross-referencing existing frameworks rather than duplicating); rollback procedures per category; honest scope statement (permanent "basic" cap; what "advanced" would require; cross-references). Companion: one new `change.merged` audit event (KNOWN_EVENT_TYPES 20 → 21) + pytest expectation bump (140/140 passing) + standard compliance-document updates across ISO 27001 control map, SOC 2 scoping, audit-log retention, IR runbook §E.5, postmortem template, CAIQ CCC + SIG J questionnaire rows, and the 20th audit follow-up section. |

### 8.7 Approval log

| Role | Name | Date | Signature |
|---|---|---|---|
| Operator IT lead | `<TODO: assign>` | | |
| Compliance lead | `<TODO: assign>` | | |
| Platform owner | `<TODO: assign>` | | |
