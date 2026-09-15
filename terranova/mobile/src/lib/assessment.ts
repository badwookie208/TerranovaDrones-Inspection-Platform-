/** The field-assessment state machine as the PHONE sees it.
 *
 * "Field proposes, office confirms": a technician may flag a finding as not a
 * defect, a duplicate, or needing another visit; the office confirms (which
 * moves the status) or rejects (which stamps the row and leaves the status).
 * The phone never moves a status on its own here — it only proposes.
 *
 * Pure, and deliberately NOT in lib/db/sync.ts: that module imports the native
 * SQLite driver, so nothing in it is reachable from a plain-Node jest run. The
 * sheet and the row render from these helpers so the rules are testable. */

import type { FieldAssessment, FieldAssessmentReview } from '@/lib/api-types';

/** The subset of a defect these rules need. */
export interface AssessmentFacts {
  status: string;
  fieldAssessment: string | null;
  fieldAssessmentReview: string | null;
}

export type AssessmentState =
  /** No proposal on the finding. */
  | 'none'
  /** Proposed, office has not answered. */
  | 'pending'
  /** Office agreed; the status has moved (dismissed / work_ordered). */
  | 'confirmed'
  /** Office disagreed; the finding is real, the proposal stays as history. */
  | 'rejected';

export function assessmentState(d: AssessmentFacts): AssessmentState {
  if (!d.fieldAssessment) return 'none';
  if (d.fieldAssessmentReview === 'confirmed') return 'confirmed';
  if (d.fieldAssessmentReview === 'rejected') return 'rejected';
  return 'pending';
}

/** The three things a technician can propose, in the order the sheet offers
 * them, with the words a person taps. The values are the server enum. */
export const ASSESSMENT_CHOICES: { value: FieldAssessment; label: string; hint: string }[] = [
  {
    value: 'not_a_defect',
    label: 'Not a defect',
    hint: 'Glint, shadow, a clean module — nothing to fix here.',
  },
  {
    value: 'duplicate',
    label: 'Duplicate',
    hint: 'The same fault as another finding on this site.',
  },
  {
    value: 'needs_revisit',
    label: 'Needs another visit',
    hint: 'Could not verify today — de-energised, blocked, out of reach.',
  },
];

export function assessmentLabel(value: string | null): string | null {
  if (!value) return null;
  return ASSESSMENT_CHOICES.find((c) => c.value === value)?.label ?? value;
}

export function reviewLabel(value: FieldAssessmentReview | string | null): string | null {
  if (value === 'confirmed') return 'Office confirmed';
  if (value === 'rejected') return 'Office rejected';
  return null;
}

/** The server refuses (409) a resolve while the technician's own proposal is
 * unreviewed, and refuses any move OUT of `dismissed` from the field. Hiding
 * the button is kinder than queuing a write that will park. */
export function canMarkResolved(d: AssessmentFacts): boolean {
  if (d.status === 'dismissed') return false;
  if (d.status === 'resolved') return false;
  return assessmentState(d) !== 'pending';
}

/** Undo (status → new) is refused from `dismissed` too: only the office can
 * reopen what it retired. */
export function canUndoResolve(d: AssessmentFacts): boolean {
  return d.status === 'resolved';
}

/** A proposal can be made on a finding that has none and is not already
 * resolved (the server mirrors the resolve-with-pending 409 in that
 * direction), and after the office has cleared an old one. */
export function canPropose(d: AssessmentFacts): boolean {
  if (d.status === 'resolved' || d.status === 'dismissed') return false;
  return assessmentState(d) === 'none';
}

/** Only an unreviewed proposal can be withdrawn from the field. */
export function canWithdraw(d: AssessmentFacts): boolean {
  return assessmentState(d) === 'pending';
}

/** Why the "Mark resolved" button is missing, in the technician's words, or
 * null when it is available. */
export function resolveBlockedReason(d: AssessmentFacts): string | null {
  if (d.status === 'dismissed') {
    return 'The office dismissed this finding. Only the office can reopen it.';
  }
  if (assessmentState(d) === 'pending') {
    return 'You flagged this for the office. Withdraw the flag to mark it resolved.';
  }
  return null;
}

/** Why the "Flag for the office" button is missing, or null when it is
 * available. A reviewed proposal is a one-way door from the field (the server
 * refuses a second one until the office clears the first); a button that
 * simply vanishes would leave the technician guessing. */
export function proposeBlockedReason(d: AssessmentFacts): string | null {
  if (canPropose(d)) return null;
  const state = assessmentState(d);
  if (state === 'rejected') {
    return 'The office rejected your flag. Only the office can clear it so you can flag again.';
  }
  if (state === 'confirmed') {
    return 'The office confirmed your earlier flag. Ask them to clear it before flagging again.';
  }
  if (d.status === 'resolved') {
    return 'Undo the resolve first if this finding needs flagging.';
  }
  return null;
}

/** A status for the list, in words: `work_ordered` → "work ordered". */
export function statusWords(status: string): string {
  return status.replace(/_/g, ' ');
}
