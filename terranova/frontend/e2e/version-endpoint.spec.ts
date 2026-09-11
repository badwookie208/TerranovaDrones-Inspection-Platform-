import { test, expect } from '@playwright/test';

import { buildVersionPayload } from '../src/lib/version-payload';

/**
 * `/version` must be able to say "this deploy is stale" — and must never say
 * anything reassuring that it cannot back up.
 *
 * 🔴 WHY IT EXISTS. The backend got `/version` in #817 because `/health`
 * answers 200 from a container running ANY version — it once sat in
 * `Failed deploy` for SEVEN DAYS while `/health` said fine. The frontend had
 * no equivalent, so on 2026-09-11 a merged map fix could not be confirmed
 * live: a 200 on `/`, `x-nextjs-cache: HIT` and an opaque etag look identical
 * from a fresh container and a week-old one.
 */

const SHA_A = '9e8919dadcf432ad2d4c80437315ee39930b6787';
const SHA_B = '9e2d1aa18cf0000000000000000000000000beef';

// ---------------------------------------------------------------------------
// The null discipline — the endpoint's whole credibility
// ---------------------------------------------------------------------------

test('an absent value is null, never a plausible-looking string', () => {
  const p = buildVersionPayload({});
  expect(p).toEqual({
    commit: null,
    built_commit: null,
    commit_matches_build: null,
    branch: null,
    service: null,
    instance: null,
  });
  // ⛔ Nothing may read as data. "unknown"/"dev"/"local" would make a stale
  // deploy and an un-instrumented one look identical — the failure this
  // endpoint exists to end.
  for (const v of Object.values(p)) {
    expect(typeof v).not.toBe('string');
  }
});

test('an empty string counts as absent — Render sets unpopulated vars to ""', () => {
  const p = buildVersionPayload({ RENDER_GIT_COMMIT: '', RENDER_GIT_BRANCH: '' });
  expect(p.commit).toBeNull();
  expect(p.branch).toBeNull();
});

test('🔴 two nulls are NOT a match', () => {
  // `a === b` is `true` for two nulls. An un-instrumented box would then
  // report a perfect commit match — the failure path producing the value
  // that means "fine", which is the generator behind most bugs in this repo.
  expect(buildVersionPayload({}).commit_matches_build).toBeNull();
  expect(
    buildVersionPayload({ RENDER_GIT_COMMIT: SHA_A }).commit_matches_build,
  ).toBeNull();
  expect(
    buildVersionPayload({ NEXT_BUILD_COMMIT: SHA_A }).commit_matches_build,
  ).toBeNull();
});

// ---------------------------------------------------------------------------
// It can actually distinguish the cases
// ---------------------------------------------------------------------------

test('a matching pair reports true, a mismatched pair reports false', () => {
  expect(
    buildVersionPayload({ RENDER_GIT_COMMIT: SHA_A, NEXT_BUILD_COMMIT: SHA_A })
      .commit_matches_build,
  ).toBe(true);
  // ⭐ THE CASE WORTH HAVING: the process was restarted with an env that does
  // not describe its own build. Neither number alone would show it.
  expect(
    buildVersionPayload({ RENDER_GIT_COMMIT: SHA_A, NEXT_BUILD_COMMIT: SHA_B })
      .commit_matches_build,
  ).toBe(false);
});

test('every field is reported verbatim, not reformatted', () => {
  // ⛔ THE CONTROL against a builder that returns a constant shape. The commit
  // length is undocumented, so it must not be sliced to an assumed width.
  const p = buildVersionPayload({
    RENDER_GIT_COMMIT: SHA_A,
    NEXT_BUILD_COMMIT: SHA_B,
    RENDER_GIT_BRANCH: 'main',
    RENDER_SERVICE_NAME: 'terranova-frontend',
    RENDER_INSTANCE_ID: 'srv-abc-123',
  });
  expect(p.commit).toBe(SHA_A);
  expect(p.built_commit).toBe(SHA_B);
  expect(p.branch).toBe('main');
  expect(p.service).toBe('terranova-frontend');
  expect(p.instance).toBe('srv-abc-123');
});

// ---------------------------------------------------------------------------
// The served endpoint: reachable, uncached, and honest about this box
// ---------------------------------------------------------------------------

test('GET /version is public, JSON, and MUST NOT be cacheable', async ({
  request,
}) => {
  const res = await request.get('/version');
  expect(res.status()).toBe(200);

  // ⛔⛔ THE LOAD-BEARING ASSERTION. This app serves `/` with
  // `s-maxage=31536000` and `x-nextjs-cache: HIT`. A `/version` that can be
  // answered from cache reports whatever was true when the entry was written
  // — the exact lie it was built to detect, wearing the authority of an
  // endpoint whose purpose is to be trusted.
  const cc = res.headers()['cache-control'] ?? '';
  expect(cc).toContain('no-store');
  expect(res.headers()['x-nextjs-cache']).toBeUndefined();

  const body = await res.json();
  // Locally there are no RENDER_* vars, so this asserts the honest-null path
  // end to end, through the real handler rather than the helper.
  expect(Object.keys(body).sort()).toEqual([
    'branch',
    'built_commit',
    'commit',
    'commit_matches_build',
    'instance',
    'service',
  ]);
  expect(body.commit_matches_build).not.toBe(true);
});

test('/version does not require a signed-in session', async ({ request }) => {
  // It is an operational probe. If Clerk's middleware ever starts protecting
  // it, a deploy check would need a login and would stop being run.
  const res = await request.get('/version');
  expect(res.status()).toBe(200);
  expect(res.headers()['content-type']).toContain('application/json');
});
