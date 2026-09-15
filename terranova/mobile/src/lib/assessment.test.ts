import {
  ASSESSMENT_CHOICES,
  assessmentLabel,
  assessmentState,
  canMarkResolved,
  canPropose,
  canUndoResolve,
  canWithdraw,
  proposeBlockedReason,
  resolveBlockedReason,
  statusWords,
} from './assessment';

describe('a missing button always comes with a sentence', () => {
  it('explains why flagging is unavailable after a review or a resolve', () => {
    const rejected = { status: 'new', fieldAssessment: 'not_a_defect', fieldAssessmentReview: 'rejected' };
    const confirmed = { status: 'work_ordered', fieldAssessment: 'needs_revisit', fieldAssessmentReview: 'confirmed' };
    const resolved = { status: 'resolved', fieldAssessment: null, fieldAssessmentReview: null };
    const fresh = { status: 'new', fieldAssessment: null, fieldAssessmentReview: null };
    expect(proposeBlockedReason(rejected)).toContain('rejected');
    expect(proposeBlockedReason(confirmed)).toContain('confirmed');
    expect(proposeBlockedReason(resolved)).toContain('Undo');
    expect(proposeBlockedReason(fresh)).toBeNull();
  });

  it('never prints a raw enum in the list', () => {
    expect(statusWords('work_ordered')).toBe('work ordered');
    expect(statusWords('new')).toBe('new');
  });
});

const none = { status: 'new', fieldAssessment: null, fieldAssessmentReview: null };
const pending = { status: 'new', fieldAssessment: 'not_a_defect', fieldAssessmentReview: null };
const rejected = { status: 'new', fieldAssessment: 'not_a_defect', fieldAssessmentReview: 'rejected' };
const confirmed = { status: 'dismissed', fieldAssessment: 'not_a_defect', fieldAssessmentReview: 'confirmed' };
const revisitConfirmed = { status: 'work_ordered', fieldAssessment: 'needs_revisit', fieldAssessmentReview: 'confirmed' };
const resolved = { status: 'resolved', fieldAssessment: null, fieldAssessmentReview: null };
const officeDismissed = { status: 'dismissed', fieldAssessment: null, fieldAssessmentReview: null };

describe('assessmentState', () => {
  it('derives the four states from the two columns', () => {
    expect(assessmentState(none)).toBe('none');
    expect(assessmentState(pending)).toBe('pending');
    expect(assessmentState(rejected)).toBe('rejected');
    expect(assessmentState(confirmed)).toBe('confirmed');
  });
});

describe('the choices mirror the server enum exactly', () => {
  it('offers the three values migration 0035 defined, no more', () => {
    // A fourth value here would be queued, refused with a 422 and parked; a
    // missing one is a proposal the technician cannot make.
    expect(ASSESSMENT_CHOICES.map((c) => c.value)).toEqual([
      'not_a_defect',
      'duplicate',
      'needs_revisit',
    ]);
    expect(assessmentLabel('needs_revisit')).toBe('Needs another visit');
    expect(assessmentLabel(null)).toBeNull();
  });
});

describe('what the field may do — mirrors the server 409s so nothing queues to park', () => {
  it('cannot resolve while its own proposal is unreviewed', () => {
    expect(canMarkResolved(pending)).toBe(false);
    expect(resolveBlockedReason(pending)).toContain('Withdraw the flag');
  });

  it('may resolve after a rejection: the office said the finding is real', () => {
    expect(canMarkResolved(rejected)).toBe(true);
    expect(resolveBlockedReason(rejected)).toBeNull();
  });

  it('cannot move a finding out of dismissed — only the office reopens', () => {
    expect(canMarkResolved(confirmed)).toBe(false);
    expect(canMarkResolved(officeDismissed)).toBe(false);
    expect(canUndoResolve(officeDismissed)).toBe(false);
    expect(resolveBlockedReason(officeDismissed)).toContain('Only the office can reopen');
  });

  it('may close out a re-dispatched job after a confirmed needs-revisit', () => {
    expect(canMarkResolved(revisitConfirmed)).toBe(true);
  });

  it('undo is only from resolved', () => {
    expect(canUndoResolve(resolved)).toBe(true);
    expect(canUndoResolve(none)).toBe(false);
  });

  it('can propose only on an unflagged, unresolved, undismissed finding', () => {
    expect(canPropose(none)).toBe(true);
    expect(canPropose(pending)).toBe(false);
    expect(canPropose(rejected)).toBe(false); // the office clears it first
    expect(canPropose(resolved)).toBe(false); // server mirrors the 409
    expect(canPropose(officeDismissed)).toBe(false);
  });

  it('can withdraw only while pending', () => {
    expect(canWithdraw(pending)).toBe(true);
    expect(canWithdraw(rejected)).toBe(false);
    expect(canWithdraw(confirmed)).toBe(false);
    expect(canWithdraw(none)).toBe(false);
  });
});
