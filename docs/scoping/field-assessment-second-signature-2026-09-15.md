# Field proposes, office confirms — the second signature on "not a defect"

**Status:** ACTIVE. Owner decisions 2026-09-15: the flow ("field proposes,
office confirms"), the name (`field_assessment`), and the value set
(`not_a_defect`, `duplicate`, `needs_revisit`).

## Why this exists — and what the original finding got wrong

The 2026-09-12 security review of #847 said a field technician could dismiss a
finding "with no second signature and no audit row". Three of its premises
were measured on 2026-09-15:

| claim | measured |
|---|---|
| "no audit row" | **Refuted.** `AuditMiddleware` (`main.py`) records every defect PATCH and `test_audit_log_isolation.py` proves it fires. The row said `update` / `{}`, so a dismissal, a resolve and a notes edit were the same row. Fixed in #861. |
| "a single unsupervised field tap" | **No shipped field UI can dismiss.** Mobile `outbox-payload.ts` builds only `{status:'resolved'}` and the undo `{status:'new'}`; the web field sheet sends only `acknowledged`. The permission (`FIELD_TECH_STATUSES` ∋ DISMISSED) was reachable only by calling the API with a phone token. |
| "a dismissal removes it from the customer's deliverable" | **It does not, and the surfaces disagree.** The punch list and report print `status` and filter nothing; the dashboard EXCLUDES dismissed (`dashboard_service._OPEN_STATUSES`); YoY and the weekly digest COUNT it. |

The owner still chose the two-step flow: the technician standing under the
module is the only person who ever looks at it, and what they say should be
recorded — as a proposal the office answers, not as a status change.

## The contract (PR B, migration 0035)

Columns on `defects`, all NULL on pre-existing rows:

| column | meaning |
|---|---|
| `field_assessment` | enum `fieldassessment`: `not_a_defect` · `duplicate` · `needs_revisit` |
| `field_assessment_by` / `_at` / `_reason` | who proposed, when, why (reason REQUIRED) |
| `field_assessment_review` | enum `fieldassessmentreview`: `confirmed` · `rejected` |
| `field_assessment_reviewed_by` / `_at` | the office's signature |
| `dismissed_by` / `dismissed_at` | who retired the finding; set on entry to `dismissed`, cleared on exit (the `acknowledged_*` shape) |

Rules, all inside `defect_service.update` so the org, site and NERC CIP gates
apply (the `ensure_cip_visible` docstring's "every path" rule):

- **Propose**: `field_tech` only, on assigned sites. Office → 403, so "cannot
  confirm your own proposal" is structural. Reason required (422). A replay of
  the same value leaves `_at` alone.
- **Withdraw** (`field_assessment: null`): the technician, only while
  unreviewed (409 after). The office may clear anything — that is the only way
  a rejected proposal can be re-made.
- **Confirm** (`field_assessment_review: confirmed`, office only): the review
  sets the status itself — `not_a_defect` / `duplicate` → `dismissed`,
  `needs_revisit` → `work_ordered`. Sending `status` alongside a review → 409.
- **Reject**: stamps the review; status untouched; the proposal stays on the
  row as history (the audit row alone cannot carry the evidence — the #588
  "backfill was impossible" lesson).
- A technician **resolving** a finding with their own unreviewed proposal → 409
  (withdraw first). After a rejection, resolving is fine. The mirror holds
  too: no proposal on a `resolved` finding (409, reopen first).
- **The signature works in both directions**: a technician may not move a
  finding out of `dismissed` (409) — otherwise an office-confirmed "not a
  defect" could be laundered into "fixed" on one tap. Leaving `work_ordered`
  / `in_progress` for `resolved` stays allowed; that is the dispatched job.
- **A review is final** once given (409 on confirmed→rejected or back). To
  change it the office clears it (`field_assessment_review: null`) — and a
  CONFIRMED review cannot be cleared, nor the assessment under it, while the
  finding still sits in the status the confirmation set (409: move the
  status first). Erasing a review is named on the audit row
  (`field_assessment_review_from`).
- A **reason may be corrected** while the proposal is unreviewed (same value,
  new text; `_at` unchanged; audited as `field_assessment_reason` by name,
  never by text). After review the reason is part of what was signed (409).
  A reason riding on a withdrawal → 422 rather than silently dropped.

These five rules came from the parallel code / security / silent-failure /
test reviews of the first cut, which had every one of them open.
- **`dismissed` leaves `FIELD_TECH_STATUSES`.** `test_defect_field_tech_writes.py`
  used to pin the opposite policy; it now pins this one and cites this memo.
- Office queue: `GET /defects?pending_field_assessment=true` (assessment set,
  review NULL); partial index `idx_defects_field_assessment_pending`.
- The field sync payload needs no backend change: `field_sync_service` returns
  `defect_service._to_read(d)`, so the phone sees its own proposal after re-sync.
- Audit (`route_audit`): `field_assess` / `withdraw_assessment` /
  `review_assessment`, or the status transition when one happened (a confirmed
  "not a defect" IS a `dismiss`), with `field_assessment_from/to` and
  `field_assessment_review` in `extra`.

Migration facts (release-engineer review 2026-09-15): file
`0035_defect_field_assessment.py`; native enums via the `0006` pattern; FKs
inline (all-NULL, no validation scan); no `SET LOCAL TimeZone` (only for
CONVERTING a timestamp column); purely additive, so a code rollback can leave
0035 applied; the downgrade destroys recorded assessments and says so.
⚠️ **The migration-drift guard does NOT compare partial-index predicates or
CHECK constraints** — `0030`'s comment claiming it does is false (measured).
The predicate text in `models.py` and `0035` is a hand check.

## Invariants pinned by `tests/test_field_assessment.py`

A proposal changes neither `status` nor the punch-list CSV bytes (asserted on
the rendered bytes, not a re-read of `status`); the office cannot propose; a
technician cannot dismiss or review; a replay does not move `_at`; confirm
dismisses / re-dispatches with two different signatures on the row; reject
freezes the proposal; the site and CIP gates return 404; the queue lists only
pending proposals with a matching total; leaving `dismissed` clears its stamps;
the audit rows name the proposal and the confirmation.

## PR C — mobile (BUILT 2026-09-15; see the PR for the review round)

What landed beyond the plan below, from three parallel reviews of the first
cut: the sheet's form state resets per finding (a reason typed for one finding
was one tap from being sent for another); a 409 on a proposal or withdrawal is
DISCARDED with a cursor reset rather than parked forever (the server's row is
the answer; a parked copy retried into the same 409 with a permanent banner);
the site screen lists that site's parked items WITH the server's sentence
(`failed_reason` had been written since #848 and read by nothing, and
`parkedCount` was computed and never rendered); no pre-selected choice; a
sentence wherever a button is missing; `bootstrap.test.ts` pins the SQLite DDL
to the Drizzle schema for every table (two hand-written copies nothing checked).

### The plan as scoped

`api-types.ts::ApiDefect` + the nine fields; `db/schema.ts`; `bootstrap.ts`
CREATE + `SCHEMA_VERSION` bump (the mirror is dropped, **the outbox never**);
`mappers.ts::defectToRow`; `DefectRow` in `sync.ts`; a NEW outbox op
(`'field-assessment'` — do not reuse `'resolve'`, whose builder hardcodes the
status); propose / withdraw on `defect-detail-sheet.tsx` with a required
reason; 409 surfaced in words. An outbox row queued on the old schema must
drain against the new code — nothing checks that today. ⚠️ Without the new
fields in `defectToRow`, a rejected proposal vanishes from the phone with no
trace on the next delta.

## PR D — web (BUILT 2026-09-15)

`/field-flags` ("Field review" in the nav, office users only = staff or
admin/analyst, the backend's own predicate) lists every unanswered flag with
Confirm / Reject; the defect page carries a Field assessment card with the
same answers plus Clear where the server allows it; `/audit` gained a Details
column unfolding `extra`. The nav badge is polled once a minute (a one-row
count) and IS the notification; it shows "!" when the poll fails rather than
reading as "nothing waiting".

⭐ Two rules from the review of the first cut, worth keeping: **check the
answer, not the status code** — FastAPI ignores unknown fields and query
params, so an older backend returns 200 with every defect / the untouched
row; the queue refuses rows the server did not filter and the write checks
the returned row reflects the decision. And **toasts + invalidation belong at
hook level**: per-call React Query callbacks are dropped when the component
unmounts first, so a 409 after "Open the finding" reached nobody.

⚠️ **"Office" = the customer's own admin/analyst** (or platform staff). For a
customer org, both signatures are inside the customer. That is #863's
decision, restated in the PR; changing it is a backend gate (`require_staff`).

## Decisions still open (not changed by this arc)

1. What a confirmed dismissal means to the customer: the dashboard drops it,
   YoY and the digest count it, the punch list prints it. Pre-existing
   disagreement; needs its own decision ("a count and its money are each
   other's test").
2. `visible_to_customer` is the existing customer gate; nothing links a
   dismissal to it. Recommendation: keep them separate levers.

## What this arc does NOT deliver — say it plainly

There is **no cloud→edge path**. `tnv/delivery/saas.py` only POSTs; the one
GET against the cloud (`tnv/saas_audit_cli.py`) reads the audit log. A field
"not a defect" reaches neither the review queue nor any label set. The
hard-negative-for-the-detector benefit is aspirational until a pull keyed on
`Defect.source_detection_id` exists. Do not claim it in a roadmap or customer
document.
