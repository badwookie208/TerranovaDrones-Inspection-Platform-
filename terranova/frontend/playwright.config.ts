import { defineConfig, devices } from '@playwright/test';

/**
 * Playwright config for browser-verification of the site-detail map, lasso
 * selection, and field-mode tile prefetch.
 *
 * - Boots Next.js dev server with NEXT_PUBLIC_TEST_MODE=true so SiteMap
 *   mounts a stub map (identity-mapped unproject) instead of Mapbox GL.
 * - Boots with NEXT_PUBLIC_AUTH_DEV_BYPASS=true so we can sign in by
 *   writing localStorage instead of going through Clerk.
 * - Backend API calls are intercepted per-test via page.route — no live
 *   backend required.
 */
export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: 'http://localhost:3000',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  webServer: {
    // Turbopack, not the default webpack dev server. After the Next 15 upgrade
    // (#929) the webpack dev server made every test ~2.2x slower on the 2-core
    // CI runner (9-13 min -> 23 min) and tests started passing only on retry.
    // `npm run dev` itself is unchanged for local development.
    // NOTE: Turbopack ignores the `webpack()` block in next.config.mjs. That
    // block only defines NEXT_BUILD_COMMIT, which is blank off Render anyway.
    command: 'npm run dev -- --turbopack',
    url: 'http://localhost:3000',
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
    env: {
      NEXT_PUBLIC_AUTH_DEV_BYPASS: 'true',
      NEXT_PUBLIC_TEST_MODE: 'true',
      // Truthy so prefetchMapboxTiles actually fires. Calls are intercepted.
      NEXT_PUBLIC_MAPBOX_TOKEN: 'pk.test-token',
      NEXT_PUBLIC_API_BASE_URL: 'http://localhost:8000',
    },
  },
});
