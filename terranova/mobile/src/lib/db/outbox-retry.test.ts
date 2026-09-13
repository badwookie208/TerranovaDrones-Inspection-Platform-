/** The retry policy decides whether a technician's queued work is kept or set
 * aside, so every branch is pinned here.
 *
 * These run on plain Node: `outbox-retry.ts` imports nothing from the DB, the
 * native layer or the API client. `sync.ts` does, so `drainOutbox` itself is
 * unreachable from jest — which is exactly why the decision lives in its own
 * module and the drain only acts on it. */

import {
  classifyOutboxFailure,
  decideOutboxOutcome,
  describeParkedFailure,
  httpStatusOf,
  MAX_TRANSIENT_ATTEMPTS,
  parkedBannerText,
} from './outbox-retry';

/** Shaped like the ApiError thrown by src/lib/api.ts. */
function apiError(status: number): Error & { status: number } {
  const e = new Error(`PATCH /api/v1/defects/x failed (HTTP ${status})`) as Error & {
    status: number;
  };
  e.status = status;
  return e;
}

describe('httpStatusOf', () => {
  it('reads the status field off an ApiError-shaped throw', () => {
    expect(httpStatusOf(apiError(403))).toBe(403);
  });

  it('returns undefined for a network rejection', () => {
    // What fetch throws with no connection: a TypeError, no status anywhere.
    expect(httpStatusOf(new TypeError('Network request failed'))).toBeUndefined();
  });

  it.each([null, undefined, 'a string', 42, {}, { status: 'oops' }])(
    'returns undefined for %p',
    (thrown) => {
      expect(httpStatusOf(thrown)).toBeUndefined();
    },
  );
});

describe('classifyOutboxFailure', () => {
  // 401 is deliberately absent — see the "401 is retryable" block below.
  it.each([400, 403, 404, 409, 413, 415, 422])(
    'parks a permanent %i — the server will refuse it again',
    (status) => {
      expect(classifyOutboxFailure(apiError(status))).toBe('permanent');
    },
  );

  it.each([401, 408, 429])('retries %i — that status says "later", not "never"', (status) => {
    expect(classifyOutboxFailure(apiError(status))).toBe('transient');
  });

  it.each([500, 502, 503, 504])('retries a server-side %i', (status) => {
    expect(classifyOutboxFailure(apiError(status))).toBe('transient');
  });

  it('retries a network rejection', () => {
    expect(classifyOutboxFailure(new TypeError('Network request failed'))).toBe(
      'transient',
    );
  });

  it('defaults an unrecognisable failure to transient, never parked', () => {
    // Parking is the lossy direction. An unknown failure must keep the
    // technician's work queued rather than set it aside.
    expect(classifyOutboxFailure('something odd')).toBe('transient');
    expect(classifyOutboxFailure(undefined)).toBe('transient');
    expect(classifyOutboxFailure({ status: 999 })).toBe('transient');
  });

  it('treats a 3xx as transient — it is not a refusal', () => {
    expect(classifyOutboxFailure(apiError(304))).toBe('transient');
  });
});

describe('describeParkedFailure', () => {
  it('explains the two a technician will actually hit', () => {
    // 403: role or field not permitted. 404: site no longer assigned.
    expect(describeParkedFailure(403)).toMatch(/not allowed/i);
    expect(describeParkedFailure(404)).toMatch(/no longer assigned/i);
  });

  it('never leaks a status code or a stack into the message', () => {
    for (const s of [400, 401, 403, 404, 413, 415, 422, 499, undefined]) {
      const text = describeParkedFailure(s);
      expect(text).not.toMatch(/\d{3}/);
      expect(text).not.toMatch(/HTTP|Error|undefined/);
    }
  });
});

describe('parkedBannerText', () => {
  it('says nothing when nothing is parked', () => {
    expect(parkedBannerText(0)).toBeNull();
    expect(parkedBannerText(-1)).toBeNull();
  });

  it('is singular for one and plural beyond', () => {
    expect(parkedBannerText(1)).toContain('1 update could not be sent');
    expect(parkedBannerText(3)).toContain('3 updates could not be sent');
  });

  it('states the work did not reach the office, not that a sync failed', () => {
    // The defect this whole change exists to fix is a green tick over work the
    // office never received. The wording has to say so.
    expect(parkedBannerText(2)).toMatch(/could not be sent to the office/i);
  });
});

describe('401 is retryable, not a refusal', () => {
  it('defers a 401 instead of parking it', () => {
    // ⚠️ THE ONE THAT MATTERS. Clerk tokens are short-lived and getToken()
    // refreshes over the network, so a push can leave with a stale or absent
    // token. Parking on 401 sets aside the technician's ENTIRE queue in one
    // pass, because park-and-continue walks straight into the same 401 on
    // every remaining item.
    expect(classifyOutboxFailure(apiError(401))).toBe('transient');
  });

  it('never tells a technician a token refresh means they lack permission', () => {
    expect(describeParkedFailure(401)).not.toMatch(/not allowed/i);
  });
});

describe('classifier boundaries', () => {
  it('treats 399 as transient and 400 as permanent', () => {
    expect(classifyOutboxFailure(apiError(399))).toBe('transient');
    expect(classifyOutboxFailure(apiError(400))).toBe('permanent');
  });

  it('treats 499 as permanent and 500 as transient', () => {
    expect(classifyOutboxFailure(apiError(499))).toBe('permanent');
    expect(classifyOutboxFailure(apiError(500))).toBe('transient');
  });

  it('rejects a non-finite status rather than comparing against it', () => {
    // Without the Number.isFinite guard, NaN >= 400 is false and Infinity
    // sails past every bound — both would silently misclassify.
    expect(httpStatusOf({ status: NaN })).toBeUndefined();
    expect(httpStatusOf({ status: Infinity })).toBeUndefined();
    expect(classifyOutboxFailure({ status: NaN })).toBe('transient');
  });
});

describe('decideOutboxOutcome', () => {
  it('parks a refusal and keeps draining the rest', () => {
    const d = decideOutboxOutcome(apiError(403), 0);
    expect(d.action).toBe('park');
    expect(d.keepDraining).toBe(true);
    expect(d.reason).toMatch(/not allowed/i);
  });

  it('defers a first network failure and stops the drain', () => {
    const d = decideOutboxOutcome(new TypeError('Network request failed'), 0);
    expect(d.action).toBe('defer');
    expect(d.keepDraining).toBe(false);
    expect(d.reason).toBeNull();
  });

  it('parks a transient failure once it has been retried enough', () => {
    // A photo whose file the OS purged fails network-shaped forever. Without
    // a cap it blocks the queue behind it indefinitely and silently — the
    // original bug, wearing a different status code.
    const d = decideOutboxOutcome(
      new TypeError('Network request failed'),
      MAX_TRANSIENT_ATTEMPTS - 1,
    );
    expect(d.action).toBe('park');
    expect(d.reason).toMatch(/repeated tries/i);
    // Still stops: a network-shaped failure means the rest will fail too.
    expect(d.keepDraining).toBe(false);
  });

  it('does not park one attempt short of the cap', () => {
    const d = decideOutboxOutcome(
      new TypeError('Network request failed'),
      MAX_TRANSIENT_ATTEMPTS - 2,
    );
    expect(d.action).toBe('defer');
  });

  it('distinguishes "refused" from "could not be sent" in the reason', () => {
    const refused = decideOutboxOutcome(apiError(404), 0).reason;
    const stuck = decideOutboxOutcome(new TypeError('x'), 99).reason;
    expect(refused).not.toBe(stuck);
    expect(stuck).not.toMatch(/rejected|not allowed/i);
  });
});
