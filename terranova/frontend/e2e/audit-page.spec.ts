import { test, expect, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Browser verification for the customer-side /audit page (audit-arc PR γ).
 * Mocks GET /api/v1/audit-log per-test so no live backend is required.
 */

const NOW = new Date().toISOString();

// Role-gated sidebar (#176) fetches /api/v1/users/me — mock as admin so
// the Audit-log link stays visible. Viewer-role gating is exercised in
// sidebar-role-gate.spec.ts, not here.
function mockUsersMeAsAdmin(page: import('@playwright/test').Page) {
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
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

function mkEntry(id: number, overrides: Partial<Record<string, unknown>> = {}) {
  return {
    id,
    timestamp: NOW,
    organization_id: '00000000-0000-0000-0000-0000000000bb',
    user_id: '00000000-0000-0000-0000-0000000000cc',
    actor_type: 'user',
    actor_label: 'admin@test.dev',
    method: 'POST',
    path: '/api/v1/sites',
    resource_type: 'site',
    resource_id: null,
    action: 'create',
    status_code: 201,
    request_id: 'abc123',
    extra: {},
    ...overrides,
  };
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await mockUsersMeAsAdmin(page);
});

test('renders the table with mocked entries', async ({ page }) => {
  await page.route('**/api/v1/audit-log**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          mkEntry(3, { action: 'delete', method: 'DELETE', status_code: 204 }),
          mkEntry(2, { action: 'update', method: 'PATCH', status_code: 200 }),
          mkEntry(1, { action: 'create', method: 'POST', status_code: 201 }),
        ],
        total: 3,
        limit: 50,
        offset: 0,
      }),
    }),
  );

  await page.goto('/audit');

  await expect(page.getByRole('heading', { name: 'Audit log' })).toBeVisible();
  // 3 data rows + 1 header.
  await expect(page.locator('tbody tr')).toHaveCount(3);
  await expect(page.getByText('1–3 of 3')).toBeVisible();
});

test('forbidden state renders for non-admin viewer (403)', async ({ page }) => {
  await page.route('**/api/v1/audit-log**', (route: Route) =>
    route.fulfill({
      status: 403,
      contentType: 'application/json',
      body: JSON.stringify({ detail: 'Insufficient role' }),
    }),
  );

  await page.goto('/audit');

  await expect(page.getByText('Admin access required.')).toBeVisible();
  await expect(page.getByText(/only visible to organisation admins/)).toBeVisible();
});

test('empty state renders when the org has no audit entries', async ({ page }) => {
  await page.route('**/api/v1/audit-log**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }),
    }),
  );

  await page.goto('/audit');

  // Dev-mode copy (test runs with NODE_ENV != 'production').
  await expect(page.getByText(/No audit-log entries yet/)).toBeVisible();
});

test('filter change re-fetches with new params', async ({ page }) => {
  const captured: string[] = [];
  await page.route('**/api/v1/audit-log**', (route: Route) => {
    captured.push(route.request().url());
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [mkEntry(1)],
        total: 1,
        limit: 50,
        offset: 0,
      }),
    });
  });

  await page.goto('/audit');
  await expect(page.locator('tbody tr')).toHaveCount(1);

  // Pick a non-default action; new request should fire with `action=delete`.
  await page.locator('select').nth(1).selectOption('delete');
  await expect(page.locator('tbody tr')).toHaveCount(1);

  await expect
    .poll(() => captured.some((u) => u.includes('action=delete')))
    .toBe(true);
});

test('sidebar shows the Audit log link', async ({ page }) => {
  await page.route('**/api/v1/audit-log**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }),
    }),
  );

  await page.goto('/audit');
  const link = page.getByRole('link', { name: /Audit log/ });
  await expect(link).toBeVisible();
});
