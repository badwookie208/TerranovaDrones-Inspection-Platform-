# Mutual Non-Disclosure Agreement (NDA) — Template

| Field | Value |
|---|---|
| Template version | v1.0 — 2026-05-23 |
| Template owner | `compliance` agent |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` Section 1 A.13.2.4 (2013) + Section 2.4 A.6.6 (2022) — the only Annex A control that crossed themes (Communications 2013 → People 2022) in the ISO/IEC 27001:2022 cross-walk; `docs/compliance/regulatory-threshold-audit-2026-05-22.md` twenty-fourth follow-up (closes the highest-leverage gap identified by the twenty-third follow-up's "highest-leverage remaining" verdict). |
| Companion artefacts | `compliance/agreements/data_processing_addendum_template.md` (DPA — confidentiality obligations incorporated by reference per §6.3 added 2026-05-23); `compliance/agreements/destruction_certificate_template.md` (return / destruction at termination per §7 below); `compliance/agreements/sub_processor_list_template.md` (sub-processor disclosure cross-reference); `compliance/agreements/cloud_service_opt_in_template.md` (cloud sub-service governance cross-reference); `compliance/runbooks/incident_response.md` §C / §D (incident + compelled-disclosure cross-references); `compliance/jurisdictions/us_state_breach_notification_matrix.md` (state-law clock floor). |
| Standards referenced | ISO/IEC 27001:2022 A.6.6; ISO/IEC 27001:2013 A.13.2.4; NERC CIP-011-3 (BCSI); 18 CFR § 388.113 (CEII); CIPSEA Pub. L. 115-435 / 7 U.S.C. § 2276 (farmer-confidential); state breach matrix `compliance/jurisdictions/us_state_breach_notification_matrix.md` (notification clocks). |

## Preamble — read first

**Operational template; not legal advice. Per-engagement counsel
review required before execution. Operator's general counsel signs
off on the template's standard form; per-engagement deviations
require counsel review.** This document is the platform's mutual NDA
template. It is intended for execution between TerranovaDrones, Inc.
(the "Operator") and a counter-party in one of the five engagement
forms enumerated in Section 2 (sub-processor onboarding, customer-
tenant trial, pen-test engagement, sales-engineering presentation,
advisory consultation). It is NOT binding legal language as drafted;
each per-engagement instance MUST be reviewed and signed off by
operator's general counsel before execution.

**Mutual, not unilateral.** This template is structured as a
**mutual** NDA — both parties may disclose Confidential Information
and both parties carry the obligations in Section 5. Where a
particular engagement is structurally one-way (e.g., the operator
discloses to a one-day advisor who discloses nothing back), the
mutual structure still applies symmetrically and the unused
direction simply remains dormant. Operators may substitute a
unilateral NDA where the counter-party requires it; operator IT
team / counsel evaluates counter-party-supplied NDAs under the
operator IT team's standard contract review process (out of scope
for this template).

**Honest scope.** This template is the standard form. Counter-party-
supplied NDAs follow the operator IT team's contract review process
and are NOT governed by this document. Per-engagement deviations
from the standard form (alternative jurisdiction, longer / shorter
term, additional carve-outs, broader injunctive remedies) require
counsel review and are documented as a per-engagement red-line.

---

## Section 1 — Header

| Field | Fill-in |
|---|---|
| **NDA reference ID** | `NDA-YYYY-MM-DD-<seq>` (e.g., `NDA-2026-05-23-001`). Operator assigns at draft time; the date is the draft date. |
| **Operator entity — legal name** | TerranovaDrones, Inc. ("Operator") |
| **Operator — address** | _____________________________ |
| **Operator — primary point of contact (name, role, email)** | _____________________________ |
| **Counter-party — legal name** | _____________________________ |
| **Counter-party — address** | _____________________________ |
| **Counter-party — primary point of contact (name, role, email)** | _____________________________ |
| **Effective date** | YYYY-MM-DD (date of last counter-signature in Section 13) |
| **Master agreement reference** | One of: DPA (`compliance/agreements/data_processing_addendum_template.md` instance reference `<DPA-YYYY-MM-DD-NNN>`) / vendor contract (`<vendor-contract-reference>`) / pen-test engagement (`<engagement-reference>`) / sales engagement (`<sales-engagement-reference>`) / advisory engagement (`<advisor-engagement-reference>`). |

---

## Section 2 — Recitals

**WHEREAS** the Operator engages the counter-party — or proposes to
engage the counter-party — in one of the following business
relationships (the "Relationship"):

1. **Sub-processor onboarding** — counter-party is a prospective or
   active sub-processor of the Operator, evaluated or onboarded per
   `compliance/frameworks/supplier_relationships.md` §4.1 (seven-
   step onboarding procedure) and listed (when active) on the per-
   tenant sub-processor list at
   `compliance/agreements/sub_processor_list_template.md`.

2. **Customer-tenant trial** — counter-party is a prospective
   customer evaluating the Operator's platform before signing a
   master agreement and DPA; this NDA gates the Operator's
   disclosure of platform architecture, model cards, vendor sub-
   processor list, and any sample detection records the counter-
   party reviews during the trial.

3. **Penetration-test engagement** — counter-party is a security-
   testing vendor engaged per
   `compliance/frameworks/independent_security_review_roadmap.md`
   §4 (vendor selection criteria). The pen-test engagement
   necessarily exposes the Operator's source code, security
   architecture, vendor sub-processor list, audit-log schema, and
   classification taxonomies to the counter-party.

4. **Sales-engineering presentation** — counter-party is a
   prospective customer or partner receiving an Operator sales-
   engineering walk-through of the platform's capabilities,
   compliance posture, vendor sub-processor list, and (where
   relevant) anonymised model performance metrics. Sales engineering
   is a documented role per
   `compliance/frameworks/access_control_policy.md` §2.

5. **Advisory consultation** — counter-party is an external
   advisor, prospective board member, prospective investor, or
   subject-matter consultant (e.g., counsel, regulatory specialist)
   receiving Operator-confidential information to render advice.

**WHEREAS** both parties may exchange Confidential Information
(as defined in Section 3) in connection with the Relationship;

**WHEREAS** the parties wish to define their obligations regarding
the protection, use, and return / destruction of such information;

**NOW, THEREFORE**, the parties agree as follows.

---

## Section 3 — Definitions

**"Confidential Information"** means any non-public information
disclosed by one party (the "Disclosing Party") to the other (the
"Receiving Party") in connection with the Relationship, whether
disclosed orally, in writing, electronically, or by inspection,
that is either (a) marked or identified as confidential at the time
of disclosure or within thirty (30) days thereafter, or (b) by its
nature would reasonably be understood by a person of ordinary
prudence in the parties' industries to be confidential.
Confidential Information specifically includes, without limitation:
source code; model checkpoints; model cards; detection records;
audit logs; customer / tenant identifiers; GPS coordinates and any
BES Cyber System Information (BCSI) / Critical Energy or Electric
Infrastructure Information (CEII)-equivalent grid topology; farmer-
confidential data (as defined under CIPSEA / 7 U.S.C. § 2276 and
the per-class inventory at
`compliance/frameworks/privacy_pii_protection.md` Section 2 class
6); penetration-test findings and reports; security architecture
documentation; vendor sub-processor lists; business roadmaps; and
pricing information.

**"Disclosing Party"** means the party disclosing Confidential
Information to the other party in a given transaction.

**"Receiving Party"** means the party receiving Confidential
Information from the Disclosing Party in a given transaction.
Because this NDA is mutual, each party may be the Disclosing Party
in one disclosure and the Receiving Party in another.

**"Permitted Purpose"** means the scope of the master agreement
identified in Section 1 (Header — "Master agreement reference"),
and nothing broader. Use of Confidential Information by the
Receiving Party outside the Permitted Purpose constitutes a
material breach of this NDA.

**"Affiliate"** means any entity that, directly or indirectly,
controls, is controlled by, or is under common control with a
party, where "control" means ownership of at least fifty percent
(50%) of the voting equity or equivalent decision-making rights.

**"Representatives"** means each party's employees, contractors,
agents, advisors, attorneys, and accountants who (a) require
access to Confidential Information on a strict need-to-know basis
to perform under the Relationship, and (b) are bound by written
confidentiality obligations substantially equivalent in scope and
restrictiveness to those set forth in this NDA.

---

## Section 4 — Carve-outs from Confidential Information

Notwithstanding Section 3, Confidential Information does NOT
include information that the Receiving Party can demonstrate by
contemporaneous written records:

1. was already publicly known at the time of disclosure to the
   Receiving Party, other than as a result of any act or omission
   of the Receiving Party in breach of this NDA;

2. becomes publicly known after disclosure to the Receiving Party,
   other than as a result of any act or omission of the Receiving
   Party in breach of this NDA;

3. was already known to the Receiving Party without obligation of
   confidentiality prior to disclosure by the Disclosing Party,
   as evidenced by contemporaneous written records of the Receiving
   Party; or

4. is independently developed by the Receiving Party without use of
   or reference to the Disclosing Party's Confidential Information,
   as evidenced by contemporaneous written records of the
   Receiving Party.

---

## Section 5 — Obligations

The Receiving Party shall:

1. **Use only for Permitted Purpose.** Use the Disclosing Party's
   Confidential Information solely for the Permitted Purpose
   defined in Section 3, and for no other purpose whatsoever.

2. **Protect with at least the same degree of care** as the
   Receiving Party uses to protect its own confidential information
   of similar nature and sensitivity, but in no event less than a
   reasonable degree of care.

3. **Limit access to Representatives** who require access on a
   strict need-to-know basis to perform under the Relationship, and
   who are bound by written confidentiality obligations
   substantially equivalent to those set forth in this NDA. The
   Receiving Party shall be responsible for any breach of this NDA
   by its Representatives.

4. **No reverse engineering.** Not, directly or indirectly,
   reverse engineer, decompile, disassemble, or otherwise attempt
   to derive the source code, model architecture, or trade-secret
   contents of any software, model checkpoint, model card, or
   detection algorithm disclosed by the Disclosing Party. Without
   limiting the foregoing, the Receiving Party shall NOT use the
   Disclosing Party's model checkpoints, model cards, detection
   records, or any other Confidential Information as training data
   for the Receiving Party's own machine-learning or artificial-
   intelligence models. (Cross-reference: the `cv-ml` agent's hard
   rules at `.claude/agents/cv-ml.md` prohibit training the
   Operator's models on counter-party data without explicit
   written authorisation; the same prohibition applies in the
   opposite direction under this NDA.)

5. **Maintain an audit trail** of access to the Disclosing Party's
   Confidential Information where reasonably feasible given the
   Receiving Party's existing tooling and the nature of the
   disclosure. (Cross-reference: the Operator's primary access-
   tracking mechanism is the platform's append-only audit log at
   `<site_dir>/analysis/audit_log.jsonl` per
   `compliance/audit_log_retention.md`; the platform emits 21
   audit-event types as of 2026-05-23 documented in
   `tnv/audit_log.py::KNOWN_EVENT_TYPES`. The Receiving Party's
   audit-trail expectations are commensurate with the Receiving
   Party's existing infrastructure; this NDA does not require the
   Receiving Party to build platform-grade audit-logging.)

6. **Notify the Disclosing Party** of any unauthorised disclosure,
   loss, theft, or compromise of the Disclosing Party's
   Confidential Information within **seventy-two (72) hours** of
   the Receiving Party's discovery thereof. This notification clock
   aligns with the strictest state-law breach-notification floor
   verified at
   `compliance/jurisdictions/us_state_breach_notification_matrix.md`;
   per-engagement amendments MAY shorten this clock (per Section 14
   metadata block) but MAY NOT lengthen it without counsel review.
   The notification shall include the nature of the disclosure,
   the categories of Confidential Information affected, the
   approximate time and circumstances of the disclosure, and the
   Receiving Party's remediation plan.

---

## Section 6 — Term

**Default term.** This NDA is effective from the Effective Date in
Section 1 and continues for **three (3) years** thereafter (the
"Initial Term"), the standard term for vendor / contractor NDAs in
the Operator's engagement footprint.

**Survival of confidentiality obligations.** The Receiving Party's
confidentiality obligations under Section 5 survive expiration or
termination of this NDA for an additional **five (5) years**
(i.e., a total of eight years from the Effective Date) with
respect to all Confidential Information disclosed during the
Initial Term, EXCEPT for the extended-survival categories below.

**Extended survival — BCSI / CEII / farmer-confidential
materials.** Notwithstanding the foregoing, confidentiality
obligations with respect to materials regulated under (a) NERC
CIP-011-3 ("BCSI"), (b) 18 CFR § 388.113 ("CEII"), or (c) CIPSEA
Pub. L. 115-435 / 7 U.S.C. § 2276 ("farmer-confidential data")
shall survive **PERPETUALLY** — that is, until and unless the
relevant materials are released through documented written
authorisation of the responsible regulator (FERC for CEII; the
applicable Registered Entity and Reliability Coordinator for BCSI;
the Secretary of Agriculture or designee for CIPSEA-protected
materials) OR until the materials become publicly known through no
act or omission of the Receiving Party in breach of this NDA,
whichever occurs first. Survival for non-extended-survival trade-
secret materials shall be the longer of (i) ten (10) years from
disclosure, or (ii) until the trade secret becomes publicly known
through no act or omission of the Receiving Party in breach of
this NDA.

**Termination for convenience.** Either party may terminate this
NDA at any time on thirty (30) days' written notice; termination
for convenience does NOT release the Receiving Party from the
surviving confidentiality obligations described above.

---

## Section 7 — Return / destruction at termination

Upon (a) expiration of the Initial Term, (b) termination of this
NDA, or (c) written request of the Disclosing Party at any time,
the Receiving Party shall, within thirty (30) days:

1. **Return** all Confidential Information of the Disclosing Party
   in the Receiving Party's possession, custody, or control to the
   Disclosing Party in the form originally received (or a
   reasonable substitute); OR

2. **Destroy** all such Confidential Information using sanitisation
   methods consistent with NIST SP 800-88 Rev 1 (December 2014)
   and Rev 2 (where applicable), per the procedure at
   `compliance/agreements/destruction_certificate_template.md`.
   Where the Receiving Party maintains a CycloneDX Software Bill
   of Materials (SBOM) record covering Disclosing Party-supplied
   software, the SBOM record shall be retained per ISO/IEC
   27001:2022 A.8.10 (Information deletion) regardless of the
   destruction of the underlying software (cross-reference:
   `compliance/audit_log_retention.md` SBOM retention guidance).

3. **Issue a destruction certificate** referencing this NDA's
   reference ID (Section 1) and stating the data categories
   destroyed, the destruction method per medium, and the effective
   date of destruction. Where the Receiving Party is the Operator,
   the certificate is issued from
   `compliance/agreements/destruction_certificate_template.md` and
   the corresponding `data.destroyed` + `data.destruction_certificate_issued`
   audit events (per `tnv/audit_log.py::KNOWN_EVENT_TYPES`) MUST
   be present in the source audit log before the certificate is
   considered valid (per destruction-certificate template Section
   7).

4. **Audit-log entry.** Where the Receiving Party is the Operator,
   the destruction events are recorded per the
   `data.destroyed` + `data.destruction_certificate_issued` event
   types referenced above. Where the Receiving Party is the
   counter-party, the counter-party's own access-record mechanism
   (per Section 5 obligation 5) records the destruction.

5. **Retention carve-outs.** Notwithstanding the foregoing, the
   Receiving Party MAY retain Confidential Information that is:

   - **Subject to active litigation hold** — cross-reference
     `compliance/runbooks/incident_response.md` §D.3 (litigation
     hold notice). A litigation hold suspends the return /
     destruction obligation for the duration of the hold; on hold
     release, return / destruction resumes per this Section 7.

   - **Subject to statutory retention obligation** — including
     without limitation NERC CIP-011-3 R2 audit evidence (≥3-year
     retention floor), CIPSEA records (per Secretary-of-Agriculture
     instructions), PHMSA records under 49 CFR Part 192 / 195,
     EPA OOOOb records under 40 CFR 60.5420b (≥5 years), tax
     records, employment records, and any other statutory
     obligation specifically applicable to the Receiving Party.

   - **Audit-log entries about the data** — preserved per the
     destruction-certificate template Section 6 retention
     exception. The audit-log record of access to / processing of /
     destruction of the Confidential Information is itself a
     business record, distinct from the underlying Confidential
     Information, and is retained per
     `compliance/audit_log_retention.md` (10-year floor for the
     source audit log; life-of-platform for the lifecycle-bound
     events `data.destruction_certificate_issued` and
     `deliverable.egressed`).

---

## Section 8 — Compelled disclosure

If the Receiving Party is legally compelled (by subpoena, civil
investigative demand, court order, regulator demand, or similar
process) to disclose any of the Disclosing Party's Confidential
Information, the Receiving Party shall:

1. **Notify the Disclosing Party immediately** — within twenty-four
   (24) hours of receipt of the compulsion notice where legally
   permissible. Where the compulsion notice prohibits notification
   (e.g., a non-disclosure provision in a subpoena under 18 U.S.C.
   § 2705(b), a grand-jury subpoena, or a national-security letter),
   the Receiving Party shall document the prohibition in writing
   and provide notification to the Disclosing Party at the earliest
   time the prohibition no longer applies.

2. **Cooperate** with the Disclosing Party's reasonable efforts to
   obtain a protective order or other appropriate remedy limiting
   the scope of disclosure, including testimony, declarations, and
   provision of documents in support of the Disclosing Party's
   motion, at the Disclosing Party's expense.

3. **Disclose only the portion legally required** by the
   compulsion notice, as advised by the Receiving Party's counsel,
   and use reasonable efforts to obtain confidential treatment for
   the portion disclosed (e.g., filing under seal, redaction of
   third-party identifiers, treatment as CEII per 18 CFR § 388.113
   where applicable).

4. **Cross-reference** `compliance/runbooks/incident_response.md`
   §D (Regulatory inquiry) for the Operator's standard procedure
   when the Operator is the Receiving Party. §D.1 (records request)
   and §D.2 (audit notice) document the Operator-side compelled-
   disclosure response procedure; §D.3 (litigation hold notice)
   governs the interaction between this Section 8 and the return /
   destruction obligation in Section 7.

---

## Section 9 — No license / IP grants

Nothing in this NDA shall be construed as granting, by implication,
estoppel, or otherwise, any license or other right under any
patent, trademark, copyright, trade secret, or other intellectual
property right of the Disclosing Party. Without limiting the
foregoing, disclosure of Confidential Information does NOT grant
the Receiving Party any right to:

1. use, reproduce, sublicense, distribute, modify, or create
   derivative works of the Disclosing Party's intellectual
   property;

2. practise any patent of the Disclosing Party;

3. use any trademark, service mark, trade name, or logo of the
   Disclosing Party;

4. train, fine-tune, evaluate, or otherwise develop machine-
   learning or artificial-intelligence models on the Disclosing
   Party's Confidential Information. (Cross-reference: per-vendor
   sub-services such as Weights & Biases and Databricks Managed
   MLflow that may incidentally process training metadata are
   governed by
   `compliance/frameworks/cloud_service_governance.md` §3
   (governance principles) and the per-tenant opt-in form at
   `compliance/agreements/cloud_service_opt_in_template.md` — NOT
   by this NDA. This NDA does NOT itself authorise any cloud sub-
   service to receive Confidential Information; the cloud-service
   opt-in is the separate authorisation surface.)

The Disclosing Party retains all right, title, and interest in
and to its Confidential Information and all intellectual property
rights embodied therein.

**IP framework cross-reference (added 2026-05-23)**: This Section 9
is the per-engagement legal anchor; the platform's broader IP
posture (9-class inventory, per-package license analysis, cross-
license interactions, model + training data IP, takedown
procedure) is documented at
`compliance/frameworks/intellectual_property.md` (v1.0, 2026-05-
23). The framework's Section 5 cross-license analysis flags the
single non-permissive runtime dep (`simplekml==1.3.6`, LGPL-3.0+)
as the only redistribution-implication entry; the framework's
Section 6 takedown procedure governs any IP infringement
allegation the Receiving Party becomes aware of. Counsel review
required if the engagement involves redistribution of Disclosing
Party's Confidential Information (vs. internal-use processing,
which is unconstrained under the OSS permissive deps).

---

## Section 10 — Remedies

The parties acknowledge that monetary damages may be inadequate
to remedy a breach of the Receiving Party's obligations under
this NDA, particularly with respect to BES Cyber System
Information (BCSI), Critical Energy or Electric Infrastructure
Information (CEII), or farmer-confidential materials covered by
the extended-survival clause in Section 6. Accordingly:

1. **Injunctive relief.** Each party is entitled to seek
   injunctive relief, specific performance, and other equitable
   remedies for any actual or threatened breach of this NDA,
   without prejudice to any other rights or remedies available at
   law or in equity, and without the requirement of posting a
   bond.

2. **Reasonable attorney fees.** The prevailing party in any
   action to enforce this NDA shall be entitled to recover its
   reasonable attorney fees and costs from the non-prevailing
   party, including fees and costs incurred on appeal.

3. **Statutory damages.** The Receiving Party's breach of
   confidentiality obligations with respect to materials covered
   by CIPSEA / 7 U.S.C. § 2276 carries the federal criminal
   penalty of up to $250,000 and imprisonment up to five (5)
   years per 7 U.S.C. § 2276(c); such statutory penalties are in
   addition to, and not in lieu of, any contractual remedies
   under this NDA.

4. **State-law overlays.** Per-jurisdiction damages frameworks
   per `compliance/jurisdictions/us_state_breach_notification_matrix.md`
   apply where the Confidential Information includes personal
   information of residents of a covered state and the breach
   meets the trigger threshold defined in the applicable statute
   (e.g., Washington RCW § 19.255.010 with private right of
   action; Florida Fla. Stat. § 501.171 with attorney-general
   enforcement).

---

## Section 11 — Governing law + jurisdiction

This NDA shall be governed by and construed in accordance with
the laws of **[OPERATOR'S STATE OF INCORPORATION]**, without
regard to its conflict-of-law principles.

The parties consent to the exclusive jurisdiction of the state
and federal courts located in **[OPERATOR'S STATE]** for any
dispute arising out of or relating to this NDA, and waive any
objection based on inconvenient forum.

**Per-tenant override.** For NDAs executed in connection with a
master agreement that specifies an alternative governing law and
jurisdiction (e.g., a customer-tenant trial under a DPA that
specifies the tenant's jurisdiction), this NDA inherits the
alternative governing law and jurisdiction; the per-engagement
metadata block in Section 14 records the inheritance.

---

## Section 12 — Miscellaneous

**Entire agreement.** This NDA, together with the master
agreement referenced in Section 1, constitutes the entire
agreement between the parties with respect to the Confidential
Information disclosed hereunder, and supersedes all prior or
contemporaneous oral or written communications, proposals, and
representations on the same subject matter.

**Amendments.** No amendment, modification, or waiver of any
provision of this NDA shall be effective unless in writing and
signed by an authorised representative of each party.

**Severability.** If any provision of this NDA is held to be
invalid, illegal, or unenforceable by a court of competent
jurisdiction, the remaining provisions shall continue in full
force and effect, and the invalid provision shall be deemed
modified to the minimum extent necessary to render it
enforceable while preserving the parties' original intent.

**No waiver.** The failure of either party to enforce any right
or provision of this NDA shall not constitute a waiver of such
right or provision, nor shall any single or partial exercise of
any right or remedy preclude any other or further exercise
thereof.

**Survival.** The provisions of Sections 6 (Term — survival
clauses), 7 (Return / destruction — including retention carve-
outs), 8 (Compelled disclosure), 10 (Remedies), and 11
(Governing law) survive expiration or termination of this NDA.

**Assignment.** Neither party may assign this NDA without the
prior written consent of the other party, except that either
party may assign this NDA without consent in connection with a
merger, acquisition, or sale of substantially all of its assets,
provided the assignee assumes all obligations hereunder.

**Counterparts; electronic signatures.** This NDA may be executed
in counterparts, each of which is deemed an original, and all of
which together constitute one instrument. Electronic signatures
(DocuSign, Adobe Sign, equivalent) are binding.

---

## Section 13 — Signature blocks

**OPERATOR:**

TerranovaDrones, Inc.

| Field | Fill-in |
|---|---|
| Name | _____________________________ |
| Title | _____________________________ |
| Date | YYYY-MM-DD |
| Signature | _____________________________ |

**COUNTER-PARTY:**

[COUNTER-PARTY LEGAL NAME]

| Field | Fill-in |
|---|---|
| Name | _____________________________ |
| Title | _____________________________ |
| Date | YYYY-MM-DD |
| Signature | _____________________________ |

**OPTIONAL WITNESS** (recommended for engagements involving BCSI /
CEII / farmer-confidential materials per
`compliance/runbooks/incident_response.md` §D.3 litigation-hold
contingency — an independent witness reduces dispute risk on the
chain-of-custody for materials under extended-survival in Section
6):

| Field | Fill-in |
|---|---|
| Name | _____________________________ |
| Title | _____________________________ |
| Date | YYYY-MM-DD |
| Signature | _____________________________ |

---

## Section 14 — Per-engagement metadata fill-in block

The operator completes this block per execution. The block is
filed alongside the executed NDA in `compliance/agreements/ndas/<NDA-reference-ID>.md`
(`<TODO: create the directory on first issuance>`) and feeds the
supplier register (where applicable) per
`compliance/frameworks/supplier_relationships.md` §4.1 step 5.

| Field | Fill-in |
|---|---|
| **Engagement type** | One of: [ ] vendor sub-processor / [ ] pen-test / [ ] customer trial / [ ] contractor / [ ] sales-engineering / [ ] advisor / [ ] other (describe): _____________________________ |
| **Master agreement reference** | DPA `<DPA-YYYY-MM-DD-NNN>` / vendor contract `<vendor-contract-reference>` / pen-test engagement `<engagement-reference>` / sales engagement `<sales-engagement-reference>` / advisor engagement `<advisor-engagement-reference>` |
| **Sensitivity classes covered** | Check all that apply per `compliance/frameworks/privacy_pii_protection.md` §2 9-class inventory: [ ] Public / [ ] Internal / [ ] Client-confidential / [ ] Farmer-confidential (class 6) / [ ] BCSI (class 7) / [ ] CEII (class 8) / [ ] Pseudonymised (per `tnv/masking.py` policy) / [ ] Other (describe): _____________________________ |
| **Expected duration of disclosure** | Start date: YYYY-MM-DD; expected end date: YYYY-MM-DD (typically aligned to the master agreement's term; documented for the supplier-register quarterly review per `compliance/frameworks/supplier_relationships.md` §4.2) |
| **Counter-party Representatives — initial need-to-know list** | One row per individual: name / title / role / data scope. Operator MAY require updates to this list throughout the term. Format: `<name>`, `<title>`, `<role>`, `<data-scope-per-sensitivity-class>` |
| **Per-engagement amendments to standard form** | Document any red-lines from the standard template (e.g., counsel-approved shorter notification clock under Section 5 obligation 6; alternative governing law under Section 11; specific carve-outs added under Section 4). Counsel review reference: `<counsel-review-memo-reference>` |
| **Cross-references** | Destruction certificate ID (if known at execution): `DC-YYYY-MM-DD-<seq>` / Sub-processor list ID (vendor sub-processor engagements): `<sub-processor-list-reference>` / Cloud-service opt-in ID (where cloud sub-service is in scope): `OPT-IN-YYYY-MM-DD-<seq>` / Pen-test engagement findings reference (post-engagement): `<findings-report-reference>` |
| **Counsel sign-off on this NDA's standard form** | Counsel name: _____________________________ ; date: YYYY-MM-DD; sign-off scope: [ ] standard form (annual) / [ ] this per-engagement instance |

---

## Cross-references

- `compliance/agreements/data_processing_addendum_template.md` §6.3
  (Confidentiality obligations — incorporated by reference per the
  twenty-fourth follow-up).
- `compliance/agreements/destruction_certificate_template.md` —
  destruction at termination per §7 above.
- `compliance/agreements/sub_processor_list_template.md` — per-
  tenant sub-processor disclosure; NDA covers the underlying
  vendor onboarding step per
  `compliance/frameworks/supplier_relationships.md` §4.1.
- `compliance/agreements/cloud_service_opt_in_template.md` — per-
  tenant cloud sub-service opt-in; cloud sub-service authorisation
  is governed separately by the opt-in form, NOT by this NDA
  (Section 9 obligation 4 cross-reference).
- `compliance/frameworks/access_control_policy.md` §2 — six-role
  taxonomy: this NDA covers the Sales engineering + Vendor sub-
  processor roles (and the prospective Tenant role pre-DPA).
- `compliance/frameworks/supplier_relationships.md` §4.1 — vendor
  onboarding step 3 (per-category onboarding criteria) references
  this NDA template as a required contract term for High-risk
  suppliers.
- `compliance/frameworks/independent_security_review_roadmap.md`
  §4 — pen-test vendor selection criteria; this NDA is a required
  contract term for any pen-test or third-party code-review
  engagement.
- `compliance/runbooks/incident_response.md` §C (data security
  incidents — notification under Section 5 obligation 6); §D.1 +
  §D.2 (regulatory inquiry — compelled disclosure under Section
  8); §D.3 (litigation hold — Section 7 retention carve-out).
- `compliance/jurisdictions/us_state_breach_notification_matrix.md`
  — state-law breach-notification clock floor; the 72-hour
  notification in Section 5 obligation 6 aligns with the strictest
  state-law floor verified in this matrix.
- `compliance/frameworks/iso_27001_control_map.md` Section 1
  A.13.2.4 (2013) + Section 2.4 A.6.6 (2022) — the Annex A control
  objectives this template closes.
- `compliance/frameworks/privacy_pii_protection.md` §2 — 9-class
  PII inventory; Section 14 metadata block "Sensitivity classes
  covered" references this inventory.
- `tnv/audit_log.py::KNOWN_EVENT_TYPES` — 21 audit-event types
  documenting access / processing / destruction events; Section 5
  obligation 5 cross-reference.
- `.claude/agents/cv-ml.md` — cv-ml agent hard rules; Section 5
  obligation 4 (no reverse engineering / no training on
  Confidential Information) cross-reference.

---

## Document control

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-23 |
| Authoring trigger | `docs/compliance/regulatory-threshold-audit-2026-05-22.md` twenty-fourth follow-up (closes A.6.6 / A.13.2.4). |
| Owner | `compliance` agent |
| Review cadence | Annual review by counsel; per-engagement deviations require per-execution counsel sign-off. |
| Next scheduled review | 2027-05-23 |
| Standards mapped | ISO/IEC 27001:2022 A.6.6 (Confidentiality or non-disclosure agreements — People theme); ISO/IEC 27001:2013 A.13.2.4 (Confidentiality / non-disclosure agreements — Communications theme; the only Annex A control that crossed themes in the 2022 revision per `compliance/frameworks/iso_27001_control_map.md` §2.3). |
