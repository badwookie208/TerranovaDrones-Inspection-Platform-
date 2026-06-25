/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  experimental: {
    typedRoutes: false,
  },
  // Skip ESLint during prod `next build`. The repo carries
  // `// eslint-disable-next-line @typescript-eslint/no-explicit-any`
  // comments throughout the hooks layer, but the corresponding rule
  // is not registered — the project relies on eslint-config-next's
  // implicit plugin set which has shifted across Next 14.x. CI runs
  // Playwright against `next dev` and never executes `next build`,
  // so this gap surfaced only at deploy time on Render. Proper fix:
  // install + register `@typescript-eslint/eslint-plugin` (separate
  // small PR). TypeScript checking is unaffected — `tsc --noEmit`
  // still gates type errors at build time.
  eslint: {
    ignoreDuringBuilds: true,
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
