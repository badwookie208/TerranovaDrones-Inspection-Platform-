import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Browser verification that data-write controls are hidden from read-only
 * roles (role-hardening PR 2). `canEditData` = staff || admin || analyst;
 * viewers/field_techs are read-only. Mirrors the backend
 * require_staff_or_role gate from PR 1.
 */

const NOW = new Date().toISOString();

function mockMe(page: Page, role: 'admin' | 'analyst' | 'viewer') {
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
}

const ONE_SITE = {
  items: [
    {
      id: '00000000-0000-0000-0000-0000000000a1',
      organization_id: '00000000-0000-0000-0000-0000000000bb',
      name: 'Permian A',
      vertical: 'solar',
      capacity_mw: 100,
      module_count: 1000,
      commissioned_date: null,
      latitude: null,
      longitude: null,
      location_text: null,
    },
  ],
  total: 1,
  page: 1,
  page_size: 50,
};

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await stubChrome(page);
  await page.route('**/api/v1/sites?*', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(ONE_SITE),
    }),
  );
});

test('viewer sees no New-site or Edit controls on /sites', async ({ page }) => {
  await mockMe(page, 'viewer');
  await page.goto('/sites');

  // The row renders (read access), but no write controls.
  await expect(page.getByRole('link', { name: 'Permian A' })).toBeVisible();
  await expect(page.getByTestId('new-site-button')).toHaveCount(0);
  await expect(
    page.getByTestId('edit-site-00000000-0000-0000-0000-0000000000a1'),
  ).toHaveCount(0);
});

test('analyst sees New-site and Edit controls on /sites', async ({ page }) => {
  await mockMe(page, 'analyst');
  await page.goto('/sites');

  await expect(page.getByTestId('new-site-button')).toBeVisible();
  await expect(
    page.getByTestId('edit-site-00000000-0000-0000-0000-0000000000a1'),
  ).toBeVisible();
});

test('admin sees New-site and Edit controls on /sites', async ({ page }) => {
  await mockMe(page, 'admin');
  await page.goto('/sites');

  await expect(page.getByTestId('new-site-button')).toBeVisible();
  await expect(
    page.getByTestId('edit-site-00000000-0000-0000-0000-0000000000a1'),
  ).toBeVisible();
});
