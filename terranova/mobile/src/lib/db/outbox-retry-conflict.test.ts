import {
  decideOutboxOutcome,
  describeParkedFailure,
  serverMessageOf,
} from './outbox-retry';

/** A thrown ApiError-shaped value, as `api.ts` produces it. Duck-typed here so
 * the test never imports the module that reaches for fetch. */
function apiError(status: number, body: string): Error & { status: number; body: string } {
  const e = new Error(`HTTP ${status}`) as Error & { status: number; body: string };
  e.status = status;
  e.body = body;
  return e;
}

const ENVELOPE = JSON.stringify({
  error: {
    code: 'CONFLICT',
    message: 'This finding was dismissed by the office; only the office can reopen it.',
    details: {},
  },
});

describe('a 409 from the field-assessment contract', () => {
  it('is permanent for a resolve: the office has already ruled, retrying cannot change that', () => {
    const outcome = decideOutboxOutcome(apiError(409, ENVELOPE), 0, 'resolve');
    expect(outcome.action).toBe('park');
    expect(outcome.keepDraining).toBe(true);
  });

  it('is DISCARDED for a proposal or withdrawal: the server row is the answer', () => {
    // A parked proposal would sit forever — retrying re-sends the same body
    // into the same 409 — with a permanent "needs attention" banner over an
    // item whose intent the office has already settled. Dropping the row and
    // re-pulling shows the technician the actual answer on the finding.
    const outcome = decideOutboxOutcome(apiError(409, ENVELOPE), 0, 'field-assessment');
    expect(outcome.action).toBe('discard');
    expect(outcome.keepDraining).toBe(true);
    expect(outcome.reason).toContain('only the office can reopen it');
  });

  it('only a 409 is superseded — a 403/404/422 on a proposal still parks', () => {
    for (const s of [403, 404, 422]) {
      expect(decideOutboxOutcome(apiError(s, ''), 0, 'field-assessment').action).toBe('park');
    }
    // And without knowing the op, nothing is ever discarded.
    expect(decideOutboxOutcome(apiError(409, ENVELOPE), 0).action).toBe('park');
  });

  it("carries the server's own sentence so the technician learns WHY", () => {
    const outcome = decideOutboxOutcome(apiError(409, ENVELOPE), 0, 'resolve');
    expect(outcome.reason).toContain('what the office has already decided');
    expect(outcome.reason).toContain('only the office can reopen it');
  });

  it('still parks with generic wording when the body is not the envelope', () => {
    expect(decideOutboxOutcome(apiError(409, 'Conflict'), 0).reason).toBe(
      'it conflicts with what the office has already decided',
    );
    expect(decideOutboxOutcome(apiError(409, ''), 0).reason).toBe(
      'it conflicts with what the office has already decided',
    );
  });
});

describe('serverMessageOf', () => {
  it('reads error.message off the backend envelope', () => {
    expect(serverMessageOf(apiError(422, ENVELOPE))).toBe(
      'This finding was dismissed by the office; only the office can reopen it.',
    );
  });

  it('yields nothing for a network rejection or a non-JSON body', () => {
    expect(serverMessageOf(new TypeError('Network request failed'))).toBeUndefined();
    expect(serverMessageOf(apiError(500, '<html>bad gateway</html>'))).toBeUndefined();
    expect(serverMessageOf(apiError(422, JSON.stringify({ detail: 'x' })))).toBeUndefined();
    expect(serverMessageOf(null)).toBeUndefined();
  });

  it('bounds a runaway message so it cannot become a screen-length banner', () => {
    const huge = JSON.stringify({ error: { message: 'm'.repeat(5000) } });
    expect(serverMessageOf(apiError(422, huge))).toHaveLength(200);
  });
});

describe('describeParkedFailure with a server message', () => {
  it('quotes it for 409 and 422 only', () => {
    expect(describeParkedFailure(409, 'reason A')).toContain('reason A');
    expect(describeParkedFailure(422, 'reason B')).toContain('reason B');
    // A 403 has one meaning; the server's text adds nothing a technician needs.
    expect(describeParkedFailure(403, 'ignored')).toBe('you are not allowed to change this defect');
  });
});
