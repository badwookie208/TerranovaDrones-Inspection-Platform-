import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Browser verification for navigation below the `lg` breakpoint.
 *
 * The sidebar is `hidden lg:flex`, and until MobileNav existed nothing replaced
 * it — so on a phone all 17 destinations were reachable only by typing a URL.
 * These tests run at a phone viewport, which no other spec does: the whole
 * suite uses Desktop Chrome, which is exactly why the gap survived.
 */

const NOW = new Date().toISOString();
const PHONE = { width: 390, height: 844 };

function mockUsersMe(
  page: Page,
  role: 'admin' | 'viewer' | 'analyst' | 'field_tech' = 'admin',
) {
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: '00000000-0000-0000-0000-0000000000bb',
        email: `${role}@test.dev`,
        full_name: role,
        role,
        is_platform_staff: false,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

async function stubAuthenticatedPage(page: Page) {
  await page.route('**/api/v1/sites**', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 50 }),
    }),
  );
  await page.route('**/api/v1/dashboard**', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({}),
    }),
  );
  await page.route('**/api/v1/pilot/me', (route) =>
    route.fulfill({
      status: 401,
      contentType: 'application/json',
      body: JSON.stringify({ error: { code: 'UNAUTHORIZED', message: 'no' } }),
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await stubAuthenticatedPage(page);
  await mockUsersMe(page);
});

test.describe('phone viewport', () => {
  test.use({ viewport: PHONE });

  test('the desktop sidebar is not visible', async ({ page }) => {
    await page.goto('/dashboard');
    await expect(page.getByTestId('mobile-nav-trigger')).toBeVisible();

    // The sidebar is `hidden`, not unmounted, so it is still in the DOM.
    // Assert on VISIBILITY, not on count.
    await expect(
      page.locator('aside').getByRole('link', { name: /Dashboard/ }),
    ).not.toBeVisible();
  });

  test('the drawer opens and reaches every destination', async ({ page }) => {
    await page.goto('/dashboard');

    await page.getByTestId('mobile-nav-trigger').click();

    const drawer = page.getByTestId('mobile-nav-drawer');
    await expect(drawer).toBeVisible();
    // Scope to the drawer — the hidden sidebar carries the same link names.
    for (const label of ['Dashboard', 'Sites', 'Inspections', 'Reports', 'Settings']) {
      await expect(drawer.getByRole('link', { name: new RegExp(label) })).toBeVisible();
    }
  });

  test('following a link CLOSES the drawer', async ({ page }) => {
    // Without this the drawer sits over the page and the user taps a link,
    // arrives, and appears to have gone nowhere.
    await page.goto('/dashboard');
    await page.getByTestId('mobile-nav-trigger').click();

    const drawer = page.getByTestId('mobile-nav-drawer');
    await drawer.getByRole('link', { name: /Sites/ }).click();

    await expect(page).toHaveURL(/\/sites/);
    await expect(drawer).toHaveCount(0);
  });

  test('role gating still applies inside the drawer', async ({ page }) => {
    // Proves the drawer renders from the SAME source as the sidebar. A copied
    // nav list would pass every test above and fail this one.
    await mockUsersMe(page, 'viewer');
    await page.goto('/dashboard');
    await page.getByTestId('mobile-nav-trigger').click();

    const drawer = page.getByTestId('mobile-nav-drawer');
    await expect(drawer.getByRole('link', { name: /Dashboard/ })).toBeVisible();
    await expect(drawer.getByRole('link', { name: /Audit log/ })).toHaveCount(0);
  });

  test('the drawer does not duplicate the sidebar testids', async ({ page }) => {
    // Both navs are in the DOM at once while the drawer is open. A shared
    // testid would break every existing selector in strict mode, which is why
    // NavLinks takes a suffix.
    //
    // 🔴 The first version of this test asserted `toHaveCount(0)` under the
    // default stubs — where the account is not a pilot and has no unread
    // notifications, so NEITHER element renders at all and the assertion held
    // no matter what. It survived a mutant that removed the suffix entirely.
    // Both must be forced to RENDER for the count to mean anything.
    await page.route('**/api/v1/pilot/me', (route: Route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: '00000000-0000-0000-0000-0000000000f1',
          name: 'Pat Pilot',
          email: 'admin@test.dev',
          credential_level: 'part107_ir_insured',
          certifications: ['ITC-L1'],
          accepts_substation: false,
          status: 'active',
        }),
      }),
    );
    await page.route('**/api/v1/notifications/unread-count', (route: Route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ unread_count: 3 }),
      }),
    );

    await page.goto('/dashboard');
    await page.getByTestId('mobile-nav-trigger').click();
    await expect(page.getByTestId('mobile-nav-drawer')).toBeVisible();

    // Both exist exactly once each, under distinct ids.
    await expect(page.getByTestId('nav-pilot-portal')).toHaveCount(1);
    await expect(page.getByTestId('nav-pilot-portal-mobile')).toHaveCount(1);
    await expect(page.getByTestId('nav-notifications-badge')).toHaveCount(1);
    await expect(page.getByTestId('nav-notifications-badge-mobile')).toHaveCount(1);
  });
});

test.describe('desktop viewport', () => {
  test('the mobile trigger is hidden and the sidebar shows', async ({ page }) => {
    await page.goto('/dashboard');

    await expect(page.getByTestId('mobile-nav-trigger')).not.toBeVisible();
    await expect(
      page.locator('aside').getByRole('link', { name: /Dashboard/ }),
    ).toBeVisible();
  });
});
