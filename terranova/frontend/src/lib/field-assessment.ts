/**
 * "Field proposes, office confirms" — the office's view of a technician's
 * proposal. Mirrors the backend contract (docs/scoping/
 * field-assessment-second-signature-2026-09-15.md, #863) so the web never
 * offers a write the server will refuse with a 409.
 */

export type FieldAssessment = 'not_a_defect' | 'duplicate' | 'needs_revisit';
export type FieldAssessmentReview = 'confirmed' | 'rejected';

export interface AssessmentFacts {
  status: string;
  field_assessment: string | null;
  field_assessment_review: string | null;
}

export type AssessmentState = 'none' | 'pending' | 'confirmed' | 'rejected';

export function assessmentState(d: AssessmentFacts): AssessmentState {
  if (!d.field_assessment) return 'none';
  if (d.field_assessment_review === 'confirmed') return 'confirmed';
  if (d.field_assessment_review === 'rejected') return 'rejected';
  return 'pending';
}

export const ASSESSMENT_LABELS: Record<FieldAssessment, string> = {
  not_a_defect: 'Not a defect',
  duplicate: 'Duplicate',
  needs_revisit: 'Needs another visit',
};

export function assessmentLabel(value: string | null): string {
  if (!value) return '—';
  return (ASSESSMENT_LABELS as Record<string, string>)[value] ?? value;
}

/** What confirming DOES to the status — the server's rule, shown before the
 * click so an analyst knows a confirm on "not a defect" retires the finding. */
export const CONFIRM_CONSEQUENCE: Record<FieldAssessment, string> = {
  not_a_defect: 'dismissed',
  duplicate: 'dismissed',
  needs_revisit: 'work ordered',
};

export function confirmConsequence(value: string | null): string {
  return (CONFIRM_CONSEQUENCE as Record<string, string>)[value ?? ''] ?? 'updated';
}

/** The office may clear a proposal (to let the technician re-propose) only
 * when the server will accept it: after a rejection, or after a confirmation
 * once the finding has moved off the status the confirmation set. Clearing a
 * confirmed "not a defect" while the finding is still dismissed is refused
 * (409) — it would erase the recorded reason for a dismissal that stands. */
export function canClearAssessment(d: AssessmentFacts): boolean {
  const state = assessmentState(d);
  if (state === 'rejected') return true;
  if (state === 'confirmed') {
    const consequence =
      d.field_assessment === 'needs_revisit' ? 'work_ordered' : 'dismissed';
    return d.status !== consequence;
  }
  return false;
}
