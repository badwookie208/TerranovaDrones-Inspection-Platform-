import { test, expect } from '@playwright/test';
import { apiErrorMessage, apiErrorCode } from '../src/lib/api-error';

/**
 * The shared API-error reader.
 *
 * 🔴 WHY IT EXISTS. The backend returns every error in
 * `app/middleware/errors.py`'s envelope — `{ error: { code, message } }` — and
 * six call sites read FastAPI's bare `.detail`. That key is never present, so
 * every one fell through to its generic fallback and the real reason never
 * reached the user. #583 found the first; this file covers the reader they now
 * all share.
 *
 * ⚠️ THE `?? fallback` SHAPE IS WHY IT WAS INVISIBLE: a missed parse and a
 * genuinely absent message render identically, so the bug could never look like
 * one. Hence `test_a_missed_parse_is_distinguishable_from_an_absent_message`.
 */

test.describe('apiErrorMessage', () => {
  test('reads the platform envelope', () => {
    expect(
      apiErrorMessage(
        { error: { code: 'CONFLICT', message: 'Quote 12 is already invoiced as INV-00042.' } },
        'fallback',
      ),
    ).toBe('Quote 12 is already invoiced as INV-00042.');
  });

  test('falls back to a bare detail for endpoints not yet on the envelope', () => {
    expect(apiErrorMessage({ detail: 'Insufficient role' }, 'fallback')).toBe(
      'Insufficient role',
    );
  });

  test('prefers the envelope when both are present', () => {
    expect(
      apiErrorMessage(
        { error: { message: 'the real one' }, detail: 'the legacy one' },
        'fallback',
      ),
    ).toBe('the real one');
  });

  // --- the reason the bug was invisible ------------------------------------

  test('a missed parse is distinguishable from an absent message', () => {
    // The OLD behaviour: reading `.detail` off an enveloped error yields
    // undefined, so the caller silently showed its fallback. If the helper ever
    // regresses to that, this is the test that notices.
    const enveloped = { error: { message: 'the real reason' } };
    expect(apiErrorMessage(enveloped, 'GENERIC')).not.toBe('GENERIC');
  });

  test('a 422 validation array does not render as [object Object]', () => {
    // FastAPI sends an ARRAY for 422. It is not a user-facing string, so it must
    // fall through to the fallback rather than being stringified into noise.
    expect(
      apiErrorMessage({ detail: [{ loc: ['body', 'mw'], msg: 'must be > 0' }] }, 'Check the form'),
    ).toBe('Check the form');
  });

  test('blank and whitespace messages fall through', () => {
    expect(apiErrorMessage({ error: { message: '' } }, 'fallback')).toBe('fallback');
    expect(apiErrorMessage({ error: { message: '   ' } }, 'fallback')).toBe('fallback');
  });

  // --- shapes that must not throw ------------------------------------------

  for (const [label, value] of [
    ['null', null],
    ['undefined', undefined],
    ['a string', 'boom'],
    ['a number', 500],
    ['an empty object', {}],
    ['an unrelated object', { foo: 'bar' }],
  ] as const) {
    test(`returns the fallback for ${label}`, () => {
      expect(apiErrorMessage(value, 'fallback')).toBe('fallback');
    });
  }
});

test.describe('apiErrorCode', () => {
  test('reads the stable code so callers need not match on message text', () => {
    // Branching on wording breaks the moment the message is improved — which
    // this session did twice.
    expect(apiErrorCode({ error: { code: 'CONFLICT', message: '...' } })).toBe('CONFLICT');
  });

  test('is undefined when absent, rather than an empty string', () => {
    expect(apiErrorCode({ error: { message: 'no code here' } })).toBeUndefined();
    expect(apiErrorCode({ detail: 'legacy' })).toBeUndefined();
    expect(apiErrorCode(null)).toBeUndefined();
  });
});
