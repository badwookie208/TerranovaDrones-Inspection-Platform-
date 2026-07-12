import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Staff /admin/leads inbox (customer-onboarding PR 1): list inbound
 * "Request an inspection" leads + triage status/note. Backend mocked.
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';

function mockUsersMe(page: Page) {
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: ORG_ID,
        email: 'staff@test.dev',
        full_name: 'Staff',
        role: 'admin',
        is_platform_staff: true,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

function lead(id: number, overrides: Record<string, unknown> = {}) {
  return {
    id,
    created_at: NOW,
    name: 'Asset Manager',
    email: 'am@example-utility.com',
    vertical: 'solar',
    capacity_mw: 45,
    location: 'Midland, TX',
    description: 'We have 4 sites, want to evaluate.',
    status: 'new',
    source: 'pricing_page',
    reviewed_by: null,
    reviewed_at: null,
    reviewer_note: null,
    ...overrides,
  };
}

async function setup(page: Page) {
  await mockUsersMe(page);
  await page.route(/\/api\/v1\/leads(\?[^/]*)?$/, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [lead(1)], total: 1 }),
    }),
  );
  await page.route(/\/api\/v1\/leads\/\d+$/, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(lead(1, { status: 'contacted' })),
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('staff sees the leads inbox with a submitted request', async ({ page }) => {
  await setup(page);
  await page.goto('/admin/leads');
  await expect(page.getByTestId('admin-leads-table')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('admin-lead-1')).toContainText('Asset Manager');
  await expect(page.getByTestId('admin-lead-1')).toContainText('Midland, TX');
});

test('staff triages a lead status (PATCH)', async ({ page }) => {
  await setup(page);
  await page.goto('/admin/leads');
  await expect(page.getByTestId('admin-lead-1')).toBeVisible({ timeout: 10_000 });

  const [req] = await Promise.all([
    page.waitForRequest(
      (r) => /\/leads\/1$/.test(r.url()) && r.method() === 'PATCH',
    ),
    page.getByTestId('lead-status-1').selectOption('contacted'),
  ]);
  expect(JSON.parse(req.postData() || '{}')).toMatchObject({ status: 'contacted' });
});

test('staff saves a reviewer note (PATCH)', async ({ page }) => {
  await setup(page);
  await page.goto('/admin/leads');
  await expect(page.getByTestId('admin-lead-1')).toBeVisible({ timeout: 10_000 });

  await page.getByTestId('lead-note-1').fill('Called, sending a quote.');
  const [req] = await Promise.all([
    page.waitForRequest(
      (r) => /\/leads\/1$/.test(r.url()) && r.method() === 'PATCH',
    ),
    page.getByTestId('lead-note-save-1').click(),
  ]);
  expect(JSON.parse(req.postData() || '{}')).toMatchObject({
    reviewer_note: 'Called, sending a quote.',
  });
});

test('Convert deep-links to the onboarding form prefilled from the lead', async ({
  page,
}) => {
  await setup(page);
  await page.goto('/admin/leads');
  const convert = page.getByTestId('lead-convert-1');
  await expect(convert).toBeVisible({ timeout: 10_000 });
  const href = await convert.getAttribute('href');
  expect(href).toContain('/admin/onboarding?');
  expect(href).toContain('email=am%40example-utility.com');
  expect(href).toContain('lead_id=1');
});
