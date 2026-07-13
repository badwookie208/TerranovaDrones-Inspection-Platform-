import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Inspections list lifecycle filter (commissioning arc PR 2): a routine-vs-
 * commissioning filter + a "Commissioning" badge on post_commissioning rows.
 * Both are purely client-side off the inspection_type field already in the list.
 */

const NOW = new Date().toISOString();
const ROUTINE_ID = '00000000-0000-0000-0000-0000000000r1';
const COMMISSION_ID = '00000000-0000-0000-0000-0000000000c1';

function inspection(id: string, type: 'routine' | 'post_commissioning') {
  return {
    id,
    site_id: '00000000-0000-0000-0000-0000000000a1',
    inspection_date: NOW,
    status: 'processed',
    inspection_type: type,
    drone_model: 'M3T',
    pilot_name: 'Pat',
    defect_count: 3,
    critical_defect_count: 0,
    report_count: 1,
  };
}

async function stub(page: Page) {
  await page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: '00000000-0000-0000-0000-0000000000bb',
        email: 'viewer@test.dev',
        full_name: 'Viewer',
        role: 'viewer',
        is_platform_staff: false,
        weekly_digest_opt_in: true,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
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
  await page.route('**/api/v1/sites**', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [{ id: '00000000-0000-0000-0000-0000000000a1', name: 'Permian A' }],
        total: 1,
        page: 1,
        page_size: 50,
      }),
    }),
  );
  await page.route('**/api/v1/inspections**', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          inspection(ROUTINE_ID, 'routine'),
          inspection(COMMISSION_ID, 'post_commissioning'),
        ],
        total: 2,
        page: 1,
        page_size: 100,
      }),
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await stub(page);
});

test('commissioning inspections show a badge; the filter narrows by type', async ({
  page,
}) => {
  await page.goto('/inspections');

  // Both rows render; only the commissioning one carries the badge.
  await expect(page.getByTestId(`commissioning-badge-${COMMISSION_ID}`)).toBeVisible();
  await expect(page.getByTestId(`commissioning-badge-${ROUTINE_ID}`)).toHaveCount(0);

  // Filter to Commissioning → the routine row's date link disappears.
  await page.getByRole('tab', { name: 'Commissioning' }).click();
  await expect(page.getByTestId(`commissioning-badge-${COMMISSION_ID}`)).toBeVisible();
  await expect(
    page.locator(`a[href="/inspections/${ROUTINE_ID}"]`),
  ).toHaveCount(0);

  // Filter to Routine → the commissioning row disappears.
  await page.getByRole('tab', { name: 'Routine' }).click();
  await expect(
    page.locator(`a[href="/inspections/${ROUTINE_ID}"]`),
  ).toBeVisible();
  await expect(
    page.locator(`a[href="/inspections/${COMMISSION_ID}"]`),
  ).toHaveCount(0);
});
