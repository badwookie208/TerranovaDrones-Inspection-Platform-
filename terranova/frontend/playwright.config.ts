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
    command: 'npm run dev',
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
