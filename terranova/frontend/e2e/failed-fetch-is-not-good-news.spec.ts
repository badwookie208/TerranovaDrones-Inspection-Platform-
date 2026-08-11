import { test, expect, type Page, type Route } from '@playwright/test';

import { installApiMocks, TEST_SITE_ID, buildSite } from './fixtures/api-mocks';
import { signInAsDevUser } from './fixtures/auth';

/**
 * 🔴 SEVERAL ROUTES RENDERED A FAILED FETCH AS REASSURING NEWS.
 *
 * None of these pages destructured `error`, so a 500, a timeout or an expired
 * token produced an empty list — and each page has a friendly empty state:
 *
 *   - `/invoices`  → "No outstanding invoices — you're all paid up."
 *   - `/quotes`    → "No quotes yet."
 *   - `/settings`  → blank organisation fields
 *   - `/sites/[id]` → "No defects yet for this site." on the map, and an
 *     infinite "Loading site…" when the SITE itself failed, because the guard
 *     read `if (siteLoading || !site)`.
 *
 * On a money surface a false negative is worse than a broken page; on an
 * inspection surface, "no defects" tells an O&M crew there is nothing to fix.
 *
 * Each test below fails the request and asserts BOTH that the truthful message
 * appears AND that the reassuring one does not — a page that showed both would
 * still mislead.
 */

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

function fail(page: Page, pattern: string) {
  return page.route(pattern, (route: Route) =>
    route.fulfill({ status: 500, contentType: 'application/json', body: '{}' }),
  );
}

// --------------------------------------------------------------------------- //
// Money surfaces                                                               //
// --------------------------------------------------------------------------- //

test('/invoices does not say you are paid up when it could not load', async ({ page }) => {
  await fail(page, '**/api/v1/invoices/mine');
  await page.goto('/invoices');

  await expect(page.getByTestId('invoices-empty')).toContainText(/couldn't be loaded/i);
  await expect(page.getByText(/all paid up/i)).toHaveCount(0);
});

test('/quotes does not claim none were sent when it could not load', async ({ page }) => {
  await fail(page, '**/api/v1/quotes/mine');
  await page.goto('/quotes');

  await expect(page.getByTestId('quotes-empty')).toContainText(/couldn't be loaded/i);
  await expect(page.getByText(/No quotes yet/i)).toHaveCount(0);
});

test('/settings explains blank organisation fields', async ({ page }) => {
  await fail(page, '**/api/v1/organizations/me');
  await page.goto('/settings');

  await expect(page.getByTestId('org-load-error')).toBeVisible();
});

// --------------------------------------------------------------------------- //
// The inspection surface                                                       //
// --------------------------------------------------------------------------- //

test('a site that fails to load says so instead of loading forever', async ({ page }) => {
  await installApiMocks(page, { defects: [] });
  // Registered after the mocks so this handler wins.
  await fail(page, `**/api/v1/sites/${TEST_SITE_ID}`);

  await page.goto(`/sites/${TEST_SITE_ID}`);

  await expect(page.getByTestId('site-load-error')).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/Loading site/i)).toHaveCount(0);
});

test('defects that fail to load are not reported as "no defects yet"', async ({ page }) => {
  await installApiMocks(page, { defects: [] });
  await fail(page, '**/api/v1/defects**');

  await page.goto(`/sites/${TEST_SITE_ID}`);

  await expect(page.getByTestId('defects-load-error')).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/No defects yet for this site/i)).toHaveCount(0);
});

test('a genuinely empty site still shows the friendly empty state', async ({ page }) => {
  // The control. Without it, replacing every empty state with an error would
  // pass all of the above.
  await installApiMocks(page, { defects: [] });

  await page.goto(`/sites/${TEST_SITE_ID}`);

  await expect(page.getByText(/No defects yet for this site/i)).toBeVisible({
    timeout: 15_000,
  });
  await expect(page.getByTestId('defects-load-error')).toHaveCount(0);
});

// --------------------------------------------------------------------------- //
// ⭐ A substation must not render on the solar surface                          //
// --------------------------------------------------------------------------- //

test('a substation site does not render the unlabelled solar surface', async ({ page }) => {
  await installApiMocks(page, { defects: [] });
  // Same id, but the backend says it is a substation.
  await page.route(`**/api/v1/sites/${TEST_SITE_ID}`, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(buildSite({ vertical: 'substation', name: 'Riverside Substation' })),
    }),
  );

  await page.goto(`/sites/${TEST_SITE_ID}`);

  // It says why, rather than silently bouncing...
  await expect(page.getByTestId('wrong-vertical-notice')).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/NERC CIP/i)).toBeVisible();

  // ...and lands on the surface that actually carries the classification badge.
  await page.waitForURL(`**/substations/${TEST_SITE_ID}`, { timeout: 15_000 });
});

test('a solar site is unaffected by the vertical guard', async ({ page }) => {
  // The control for the guard: it must not bounce the pages it exists to serve.
  await installApiMocks(page, { defects: [] });

  await page.goto(`/sites/${TEST_SITE_ID}`);

  await expect(page.getByTestId('defect-rail-count')).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId('wrong-vertical-notice')).toHaveCount(0);
});
