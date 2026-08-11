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

// 🔴 WHAT THIS TEST USED TO DO, AND WHY IT WAS WORSE THAN NO TEST.
//
// It was titled "live tier-base computation mirrors backend" and asserted
// $2,100 for a 50 MW quote. The backend bills $6,800 for that quote. The test
// asserted the FRONTEND's own local formula back to itself, so it passed while
// certifying prices up to 14x below what the customer is invoiced — and it
// pinned the non-monotonic curve #603 had already removed, in a repo whose
// pricing-page spec forbids exactly that curve.
//
// The form no longer computes prices. These tests now check the only thing the
// browser is responsible for: that it DISPLAYS what the pricing endpoint
// returned, and never invents a number when the endpoint does not answer.
// Whether that number is right is asserted where the number is produced —
// backend `tests/test_quotes_endpoint.py`, which drives preview and create
// through identical inputs and requires them to agree.

/** Stub the pricing endpoint and record the inputs it was asked to price. */
function stubPricingPreview(page: Page, amount: string) {
  const seen: unknown[] = [];
  const ready = page.route('**/api/v1/quotes/preview', async (route: Route) => {
    seen.push(JSON.parse(route.request().postData() ?? '{}'));
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ tier_base_amount_usd: amount }),
    });
  });
  return { seen, ready };
}

test('the tier base shown is the one the pricing endpoint returned', async ({ page }) => {
  const pricing = stubPricingPreview(page, '6800.00');
  await pricing.ready;

  await page.goto('/admin/quotes/new');
  await page.locator('#system-size-mw-').fill('50');

  // The displayed figure comes from the API, not from arithmetic in the page.
  await expect(page.getByTestId('breakdown-tier-base')).toHaveText('$6,800.00');

  // ...and the page asked about the capacity the rep actually typed. Without
  // this, a form that ignored its own inputs would still pass.
  await expect
    .poll(() => pricing.seen.some(
      (s) => (s as { inputs?: { mw?: number } })?.inputs?.mw === 50))
    .toBe(true);
});

test('a failed pricing lookup shows no figure at all', async ({ page }) => {
  await page.route('**/api/v1/quotes/preview', (route: Route) =>
    route.fulfill({ status: 500, contentType: 'application/json', body: '{}' }),
  );

  await page.goto('/admin/quotes/new');

  // ⭐ The point of the whole change: when the price cannot be fetched the rep
  // is told so, rather than shown a locally-computed guess that looks real.
  await expect(page.getByTestId('pricing-unavailable')).toBeVisible();
  await expect(page.getByTestId('breakdown-tier-base')).toHaveText('Unavailable');
  await expect(page.getByTestId('breakdown-tier-base')).not.toContainText('$');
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
  const pricing = stubPricingPreview(page, '2800.00');
  await pricing.ready;

  await page.goto('/admin/quotes/new');
  await expect(page.getByTestId('breakdown-effective-total')).toHaveText('$2,800.00');
  await page.locator('#total-override').fill('9999.99');
  await expect(page.getByTestId('breakdown-effective-total')).toHaveText('$9,999.99');
});

test('an override still works when pricing is unavailable', async ({ page }) => {
  // The rep must not be blocked from quoting by a pricing outage — but the
  // figure has to be one they entered deliberately, not one the page guessed.
  await page.route('**/api/v1/quotes/preview', (route: Route) =>
    route.fulfill({ status: 500, contentType: 'application/json', body: '{}' }),
  );

  await page.goto('/admin/quotes/new');
  await expect(page.getByTestId('breakdown-effective-total')).toHaveText('Unavailable');
  await page.locator('#total-override').fill('12500.00');
  await expect(page.getByTestId('breakdown-effective-total')).toHaveText('$12,500.00');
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
