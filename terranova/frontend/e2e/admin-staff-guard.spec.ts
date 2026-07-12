import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * The /admin/* pages are staff-only (backend require_staff). The sidebar hides
 * them from non-staff, but there's no route-level guard — so a non-staff user
 * who navigates directly should get a friendly forbidden panel, not an empty
 * table (role-hardening PR 3). /admin/quotes already did this; leads, invoices,
 * and onboarding now match.
 */

const NOW = new Date().toISOString();

function mockMe(page: Page, isStaff: boolean) {
  // A customer ADMIN who is NOT platform staff is the realistic direct-URL
  // case — even they must be blocked from the cross-org staff pages.
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: '00000000-0000-0000-0000-0000000000bb',
        email: 'admin@test.dev',
        full_name: 'Admin',
        role: 'admin',
        is_platform_staff: isStaff,
        weekly_digest_opt_in: true,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

async function stubChrome(page: Page) {
  await page.route('**/api/v1/pilot/me', (route) =>
    route.fulfill({ status: 401, contentType: 'application/json', body: '{}' }),
  );
  await page.route('**/api/v1/notifications/unread-count', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ unread_count: 0 }),
    }),
  );
  // Data endpoints the staff pages hit — empty so a staff render doesn't hang.
  for (const path of ['leads', 'invoices', 'quotes']) {
    await page.route(`**/api/v1/${path}**`, (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 50 }),
      }),
    );
  }
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await stubChrome(page);
});

const STAFF_PAGES = ['/admin/leads', '/admin/invoices', '/admin/onboarding'];

for (const path of STAFF_PAGES) {
  test(`non-staff sees the forbidden panel on ${path}`, async ({ page }) => {
    await mockMe(page, false);
    await page.goto(path);
    await expect(page.getByTestId('staff-forbidden')).toBeVisible();
  });
}

test('staff can reach /admin/onboarding (no forbidden panel)', async ({
  page,
}) => {
  await mockMe(page, true);
  await page.goto('/admin/onboarding');
  await expect(
    page.getByRole('heading', { name: 'Onboard a customer' }),
  ).toBeVisible();
  await expect(page.getByTestId('staff-forbidden')).toHaveCount(0);
});
