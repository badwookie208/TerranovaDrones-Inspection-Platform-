/**
 * The body `/version` reports, as a pure function of the environment.
 *
 * Split out from the route handler so the null discipline and the
 * build-vs-runtime comparison are testable without a deploy — the logic that
 * decides whether a deploy went through must not itself be the part nobody
 * can check. See `src/app/version/route.ts` for why the endpoint exists.
 */

export interface VersionPayload {
  commit: string | null;
  built_commit: string | null;
  commit_matches_build: boolean | null;
  branch: string | null;
  service: string | null;
  instance: string | null;
}

/** ⛔ An absent value is `null`, never a plausible one. Inventing
 *  "unknown"/"dev"/"local" would make a stale deploy and an un-instrumented
 *  one look identical — the failure this endpoint exists to end. An empty
 *  string counts as absent: Render sets a var it cannot populate to "". */
function present(v: string | undefined): string | null {
  return v ? v : null;
}

export function buildVersionPayload(env: {
  RENDER_GIT_COMMIT?: string;
  NEXT_BUILD_COMMIT?: string;
  RENDER_GIT_BRANCH?: string;
  RENDER_SERVICE_NAME?: string;
  RENDER_INSTANCE_ID?: string;
}): VersionPayload {
  const commit = present(env.RENDER_GIT_COMMIT);
  const builtCommit = present(env.NEXT_BUILD_COMMIT);
  return {
    commit,
    built_commit: builtCommit,
    // ⛔ `null`, NOT `true`, when either side is absent. `a === b` returns
    // `true` for two nulls, so an un-instrumented box would report a perfect
    // match — the failure path producing the value that means "fine".
    commit_matches_build:
      commit !== null && builtCommit !== null ? commit === builtCommit : null,
    branch: present(env.RENDER_GIT_BRANCH),
    service: present(env.RENDER_SERVICE_NAME),
    instance: present(env.RENDER_INSTANCE_ID),
  };
}
