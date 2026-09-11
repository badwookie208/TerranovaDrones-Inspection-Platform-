import { NextResponse } from 'next/server';

import { buildVersionPayload } from '@/lib/version-payload';

/**
 * What code this frontend instance is actually serving.
 *
 * 🔴 WHY THIS EXISTS. Mirrors the backend's `/version` (#817), which was added
 * because `/health` returns 200 from a container running ANY version — the
 * backend once sat in `Failed deploy` for SEVEN DAYS while `/health` answered
 * 200 from the previous image. The frontend never got the same treatment, so
 * on 2026-09-11 there was no way to tell over HTTP whether a merged map fix
 * was live: a 200 on `/`, an `x-nextjs-cache: HIT` and an opaque etag are
 * served identically by a fresh container and a five-day-old one.
 *
 * ⛔ AN ABSENT VALUE IS `null`, NEVER A PLAUSIBLE ONE. Off Render there is no
 * commit to report, and inventing "unknown"/"dev"/"local" would make a stale
 * deploy and an un-instrumented one look identical — which is the failure this
 * endpoint exists to end. `null` is checkable; a friendly string is not.
 */

// ⛔⛔ THE WHOLE ENDPOINT TURNS ON THESE TWO LINES. This app serves `/` with
// `Cache-Control: s-maxage=31536000, stale-while-revalidate` and
// `x-nextjs-cache: HIT`. A route handler that Next decides is static gets
// prerendered at build and then served from cache — including, at the CDN
// edge, ACROSS a later deploy. A `/version` that can be answered from cache
// reports whatever was true when the cache entry was written, which is exactly
// the lie it was built to detect, now wearing the authority of an endpoint
// whose entire purpose is to be trusted. Worse than not having it.
export const dynamic = 'force-dynamic';
export const revalidate = 0;

export async function GET() {
  // `RENDER_GIT_COMMIT` is injected by Render into every service at build and
  // at runtime. Its LENGTH is undocumented, so it is returned verbatim rather
  // than sliced to an assumed width.
  //
  // ⚠️ TWO COMMITS, AND THE SECOND IS THE ONE THAT ANSWERS THE QUESTION.
  // `commit` is read from the RUNNING PROCESS's environment. `built_commit` is
  // inlined by webpack when `npm run build` ran, and so is a property of the
  // JAVASCRIPT BEING SERVED — which is where a fix like a map filter actually
  // lives. Env can change on a restart without a rebuild; the bundle cannot.
  // When they disagree, the process was restarted with an env that does not
  // describe its own build, and neither number alone would have shown it.
  const payload = buildVersionPayload({
    // ⛔ Read each var by its LITERAL name. `process.env` is not a real object
    // in a Next build — webpack substitutes these at compile time by exact
    // textual match, so `process.env[name]` with a computed key silently
    // yields undefined and every field would report `null`: a green-looking
    // "un-instrumented" answer on a box that is fully instrumented.
    RENDER_GIT_COMMIT: process.env.RENDER_GIT_COMMIT,
    NEXT_BUILD_COMMIT: process.env.NEXT_BUILD_COMMIT,
    RENDER_GIT_BRANCH: process.env.RENDER_GIT_BRANCH,
    RENDER_SERVICE_NAME: process.env.RENDER_SERVICE_NAME,
    RENDER_INSTANCE_ID: process.env.RENDER_INSTANCE_ID,
  });

  return NextResponse.json(
    payload,
    {
      // Belt and braces with `dynamic = 'force-dynamic'` above: tell every
      // cache between here and the caller not to keep this. A cached answer
      // from a `/version` endpoint is worse than no answer.
      headers: {
        'Cache-Control': 'no-store, no-cache, must-revalidate, max-age=0',
      },
    },
  );
}
