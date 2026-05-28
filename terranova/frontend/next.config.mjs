/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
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
