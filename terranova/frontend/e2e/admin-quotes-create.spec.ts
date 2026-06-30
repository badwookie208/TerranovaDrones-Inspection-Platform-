import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

// Browser tests for /admin/quotes/new (Quote arc PR γ). Covers vertical-swap,
// live formula computation, quick-add line item, submit flow.

const NOW = new Date().toISOString();

function mockAdminUser(page: Page) {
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

function stubSidebarDependencies(page: Page) {
  return Promise.all([
    page.route('**/api/v1/sites**', (route: Route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [], total: 0 }) }),
    ),
    page.route('**/api/v1/dashboard**', (route: Route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({}) }),
    ),
  ]);
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await mockAdminUser(page);
  await stubSidebarDependencies(page);
});

test('renders solar inputs by default', async ({ page }) => {
  await page.goto('/admin/quotes/new');
  await expect(page.getByTestId('solar-inputs')).toBeVisible();
  await expect(page.getByTestId('substation-inputs')).toHaveCount(0);
});

test('switching to substation swaps the input form', async ({ page }) => {
  await page.goto('/admin/quotes/new');
  await page.getByRole('button', { name: 'Substation', exact: true }).click();
  await expect(page.getByTestId('substation-inputs')).toBeVisible();
  await expect(page.getByTestId('solar-inputs')).toHaveCount(0);
});

test('live tier-base computation mirrors backend (D9 revised tier model)', async ({ page }) => {
  await page.goto('/admin/quotes/new');
  // Defaults: mw=0 (so the <10 MW band → $2,800/insp), inspections=1, miles=0, years=1
  // → tier_base = 0 + 2800 + 0 = $2,800
  await expect(page.getByTestId('breakdown-tier-base')).toHaveText('$2,800.00');

  // Set MW to 50 → 50-100 MW band ($1,800/insp); platform = 50*6*1 = $300
  // → tier_base = 300 + 1800 + 0 = $2,100
  await page.locator('#system-size-mw-').fill('50');
  await expect(page.getByTestId('breakdown-tier-base')).toHaveText('$2,100.00');

  // Set travel to 250 mi → 200-500 long bracket ($1000) → $3,100
  await page.locator('#travel-distance-miles-').fill('250');
  await expect(page.getByTestId('breakdown-tier-base')).toHaveText('$3,100.00');

  // Bump MW to 300 → 250+ floor band ($1,200/insp); platform = 300*6*1 = $1,800
  // → tier_base = 1800 + 1200 + 1000 = $4,000
  await page.locator('#system-size-mw-').fill('300');
  await expect(page.getByTestId('breakdown-tier-base')).toHaveText('$4,000.00');
});

test('quick-add template inserts a line item with the label', async ({ page }) => {
  await page.goto('/admin/quotes/new');
  await page.getByRole('button', { name: /Special payload/ }).click();
  const rows = page.getByTestId('line-item-row');
  await expect(rows).toHaveCount(1);
  const labelInput = rows.first().getByLabel('Label');
  await expect(labelInput).toHaveValue(/Special payload/);
});

test('total override field replaces computed total', async ({ page }) => {
  await page.goto('/admin/quotes/new');
  // Default solar tier_base = $2,800 (mw=0 → <10MW band $2800, 1 insp, 0 mi)
  await expect(page.getByTestId('breakdown-effective-total')).toHaveText('$2,800.00');
  await page.locator('#total-override').fill('9999.99');
  await expect(page.getByTestId('breakdown-effective-total')).toHaveText('$9,999.99');
});

test('submit POSTs to /api/v1/quotes and redirects to detail page', async ({ page }) => {
  const captured: { body: Record<string, unknown> | null } = { body: null };
  await page.route('**/api/v1/quotes', async (route: Route) => {
    const req = route.request();
    if (req.method() !== 'POST') return route.fallback();
    captured.body = req.postDataJSON() as Record<string, unknown>;
    return route.fulfill({
      status: 201,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 42,
        created_at: NOW,
        updated_at: NOW,
        created_by: null,
        customer_name: 'Acme',
        customer_email: 'a@acme.com',
        customer_company: null,
        customer_location: 'Midland, TX',
        vertical: 'solar',
        inputs: { vertical: 'solar', mw: 50 },
        tier_base_amount_usd: '1700.00',
        total_amount_usd: '1700.00',
        status: 'draft',
        expires_at: NOW,
        pdf_s3_key: null,
        notes: null,
        line_items: [],
      }),
    });
  });

  // Detail-page GET fires after the redirect; mock that too.
  await page.route('**/api/v1/quotes/42', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 42,
        created_at: NOW,
        updated_at: NOW,
        created_by: null,
        customer_name: 'Acme',
        customer_email: 'a@acme.com',
        customer_company: null,
        customer_location: 'Midland, TX',
        vertical: 'solar',
        inputs: { vertical: 'solar', mw: 50 },
        tier_base_amount_usd: '1700.00',
        total_amount_usd: '1700.00',
        status: 'draft',
        expires_at: NOW,
        pdf_s3_key: null,
        notes: null,
        line_items: [],
      }),
    }),
  );

  await page.goto('/admin/quotes/new');
  await page.locator('#customer-name').fill('Acme');
  await page.locator('#customer-email').fill('a@acme.com');
  await page.locator('#customer-location').fill('Midland, TX');
  await page.locator('#system-size-mw-').fill('50');
  await page.getByTestId('submit-quote').click();

  await page.waitForURL('**/admin/quotes/42');
  await expect(page.getByTestId('quote-detail')).toBeVisible();
  expect(captured.body?.customer_name).toBe('Acme');
  expect(captured.body?.customer_email).toBe('a@acme.com');
});
