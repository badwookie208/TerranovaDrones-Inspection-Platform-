import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Staff-only defect-visibility toggle on the defect detail page
 * (customer-org-hierarchy PR 12). Staff can hide a defect from the customer
 * via POST /defects/{id}/visibility; non-staff never see the control.
 * Backend mocked.
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';
const DEFECT_ID = '00000000-0000-0000-0000-0000000000d1';

function mockUsersMe(page: Page, staff: boolean) {
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: ORG_ID,
        email: staff ? 'staff@test.dev' : 'admin@test.dev',
        full_name: staff ? 'Staff' : 'Admin',
        role: 'admin',
        is_platform_staff: staff,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

function defect(visible: boolean) {
  return {
    id: DEFECT_ID,
    inspection_id: '00000000-0000-0000-0000-0000000000c1',
    asset_id: null,
    defect_type_id: '00000000-0000-0000-0000-0000000000a1',
    severity: 4,
    status: 'new',
    location: null,
    delta_temp_c: 12.3,
    affected_module_count: 2,
    thermal_image_url: null,
    rgb_image_url: null,
    estimated_power_loss_kw: null,
    estimated_annual_loss_usd: null,
    confidence: 0.9,
    recommended_action: 'Replace bypass diode',
    notes: null,
    correlation_notes: [],
    acknowledged_at: null,
    acknowledged_by: null,
    resolved_at: null,
    visible_to_customer: visible,
    created_at: NOW,
    updated_at: NOW,
  };
}

async function setup(page: Page, { staff, visible }: { staff: boolean; visible: boolean }) {
  await mockUsersMe(page, staff);
  await page.route(/\/api\/v1\/defects\/[^/]+\/asset-path$/, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ defect_id: DEFECT_ID, crumbs: [] }),
    }),
  );
  await page.route('**/api/v1/defects/*/visibility', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(defect(!visible)),
    }),
  );
  // Plain defect GET (must be registered last so it doesn't shadow the
  // /asset-path and /visibility routes above).
  await page.route(/\/api\/v1\/defects\/[^/]+$/, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(defect(visible)),
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('staff hides a visible defect from the customer', async ({ page }) => {
  await setup(page, { staff: true, visible: true });
  await page.goto(`/defects/${DEFECT_ID}`);

  const toggle = page.getByTestId('defect-visibility-toggle');
  await expect(toggle).toBeVisible({ timeout: 10_000 });
  await expect(toggle).toContainText('Hide from customer');

  const [req] = await Promise.all([
    page.waitForRequest(
      (r) =>
        /\/defects\/[^/]+\/visibility$/.test(r.url()) && r.method() === 'POST',
    ),
    toggle.click(),
  ]);
  expect(JSON.parse(req.postData() || '{}')).toMatchObject({ visible: false });
});

test('hidden defect shows the badge and a Show control', async ({ page }) => {
  await setup(page, { staff: true, visible: false });
  await page.goto(`/defects/${DEFECT_ID}`);

  await expect(page.getByTestId('defect-hidden-badge')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('defect-visibility-toggle')).toContainText(
    'Show to customer',
  );
});

test('non-staff never sees the visibility control', async ({ page }) => {
  await setup(page, { staff: false, visible: true });
  await page.goto(`/defects/${DEFECT_ID}`);

  // Wait for the page to render (the export button always shows).
  await expect(page.getByRole('button', { name: /Export work order/ })).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('defect-visibility-toggle')).toHaveCount(0);
});
