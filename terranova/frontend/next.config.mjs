/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Inline the build's commit so `/version` can report the commit the served
  // JavaScript was compiled from, not just the one in the running process's
  // env. See src/app/version/route.ts for why both are reported.
  //
  // ⛔ SERVER BUNDLES ONLY — deliberately NOT next.config's `env` key, which
  // inlines into the CLIENT bundles too. `/version` is a server route; adding
  // a build constant to every browser chunk for a value only the server reads
  // is pure weight.
  //
  // ⚠️ NOTE, so nobody re-derives it: the commit is ALREADY in the client
  // bundles regardless, as Sentry's `SENTRY_RELEASE` — `withSentryConfig`
  // picks up `RENDER_GIT_COMMIT` on its own. That is pre-existing and not
  // something this block adds or removes. It also means the deployed
  // frontend's commit was readable from `main-app-*.js` all along, which is
  // how 2026-09-11's stale-deploy question was actually settled. `/version`
  // exists so the next person does not have to grep a minified bundle.
  //
  // ⛔ Absent off Render — defined as the literal `undefined` rather than
  // defaulted to a string, so `/version` emits `null` instead of a
  // plausible-looking lie.
  webpack(config, { isServer, webpack }) {
    if (isServer) {
      config.plugins.push(
        new webpack.DefinePlugin({
          'process.env.NEXT_BUILD_COMMIT': JSON.stringify(
            process.env.RENDER_GIT_COMMIT ?? '',
          ),
        }),
      );
    }
    return config;
  },
  experimental: {
    typedRoutes: false,
  },
  // Forward backend during dev so the frontend can call /api/v1 same-origin.
  async rewrites() {
    const backend = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';
    return [
      {
        source: '/api/backend/:path*',
        destination: `${backend}/api/v1/:path*`,
      },
    ];
  },
};

// Sentry wraps the config to enable source-map upload at build time when
// SENTRY_AUTH_TOKEN is set. When the env vars aren't set, withSentryConfig is
// a passthrough — no SDK initialization, no upload. Wrapped via dynamic
// import so the module imports cleanly when `@sentry/nextjs` isn't installed.
let exportedConfig = nextConfig;
try {
  const sentry = await import('@sentry/nextjs');
  if (sentry?.withSentryConfig) {
    exportedConfig = sentry.withSentryConfig(nextConfig, {
      // Source-map upload only fires when these are all set.
      org: process.env.SENTRY_ORG,
      project: process.env.SENTRY_PROJECT,
      authToken: process.env.SENTRY_AUTH_TOKEN,
      silent: !process.env.SENTRY_AUTH_TOKEN,
      widenClientFileUpload: true,
      hideSourceMaps: true,
      disableLogger: true,
      // Sentry recommends tunneling client events through a Next route to
      // get past ad-blockers; opt-in per deploy.
      // tunnelRoute: '/monitoring',
    });
  }
} catch {
  // @sentry/nextjs not installed — that's fine, we run unwrapped.
}

export default exportedConfig;
