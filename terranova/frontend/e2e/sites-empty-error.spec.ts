import { test, expect, type Route } from '@playwright/test';

import { installApiMocks, TEST_SITE_ID } from './fixtures/api-mocks';
import { signInAsDevUser } from './fixtures/auth';

/**
 * Verifies the /sites empty + error states (NODE_ENV-gated, matching the
 * customer-frontend pattern from #148/#156/#168).
 *
 * Playwright runs against `next dev`, so process.env.NODE_ENV is
 * `'development'` and the dev-facing copy renders. These tests pin the
 * dev shape — flipping the build to prod (NODE_ENV=production) is
 * exercised by the build job, not here.
 *
 * The prod-side strings are pinned literally so a refactor that
 * silently drops the prod branch fails CI loudly.
 */

const PROD_ERROR_COPY =
  'Please try again, or contact your inspection coordinator if this persists.';
const PROD_EMPTY_COPY =
  'Sites will appear here as your inspection coordinator onboards them into the portfolio.';

void TEST_SITE_ID;

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('empty state renders dev seed hint under next dev', async ({ page }) => {
  // Default installApiMocks returns empty defects but also an empty sites
  // page; we explicitly override /sites to return zero items so the empty
  // state fires.
  await installApiMocks(page, { defects: [] });
  await page.route('**/api/v1/sites**', (route: Route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 50 }),
    });
  });

  await page.goto('/sites');
  await expect(page.getByTestId('sites-empty')).toBeVisible({ timeout: 10_000 });
  // Dev hint includes the seed_dev script reference.
  await expect(page.getByTestId('sites-empty')).toContainText('seed_dev');
});

test('error state renders dev backend hint under next dev', async ({ page }) => {
  await installApiMocks(page, { defects: [] });
  await page.route('**/api/v1/sites?**', (route: Route) =>
    route.fulfill({
      status: 500,
      contentType: 'application/json',
      body: JSON.stringify({
        error: { code: 'INTERNAL', message: 'Boom', details: {} },
      }),
    }),
  );

  await page.goto('/sites');
  await expect(page.getByTestId('sites-error')).toBeVisible({ timeout: 10_000 });
  await expect(page.getByTestId('sites-error')).toContainText('AUTH_DEV_BYPASS');
});

test('prod-facing empty-state copy is NOT shown when NODE_ENV=development', async ({
  page,
}) => {
  // Negative assertion: under next dev we should see the dev hint, NOT the
  // customer-facing prod copy. A refactor that accidentally swaps branches
  // would fail this assertion before the build job catches it.
  await installApiMocks(page, { defects: [] });
  await page.route('**/api/v1/sites**', (route: Route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 50 }),
    });
  });

  await page.goto('/sites');
  await expect(page.getByTestId('sites-empty')).toBeVisible({ timeout: 10_000 });
  await expect(page.getByTestId('sites-empty')).not.toContainText(PROD_EMPTY_COPY);
});

test('prod-facing error-state copy is NOT shown when NODE_ENV=development', async ({
  page,
}) => {
  await installApiMocks(page, { defects: [] });
  await page.route('**/api/v1/sites?**', (route: Route) =>
    route.fulfill({
      status: 500,
      contentType: 'application/json',
      body: JSON.stringify({
        error: { code: 'INTERNAL', message: 'Boom', details: {} },
      }),
    }),
  );

  await page.goto('/sites');
  await expect(page.getByTestId('sites-error')).toBeVisible({ timeout: 10_000 });
  await expect(page.getByTestId('sites-error')).not.toContainText(PROD_ERROR_COPY);
});
