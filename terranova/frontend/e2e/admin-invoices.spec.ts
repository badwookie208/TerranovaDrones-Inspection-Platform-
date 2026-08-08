import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Staff /admin/invoices page (customer-org-hierarchy PR 11): generate an
 * invoice from an accepted quote + change invoice status. Backend mocked.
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

function invoice(id: number, status: string) {
  return {
    id,
    number: `INV-${String(id).padStart(5, '0')}`,
    organization_id: ORG_ID,
    organization_name: 'Orsted',
    quote_id: null,
    status,
    amount_total_usd: '2100.00',
    issued_at: null,
    due_at: null,
    paid_at: null,
    created_at: NOW,
  };
}

async function setup(page: Page) {
  await mockUsersMe(page);
  // Bare /invoices list (staff).
  await page.route(/\/api\/v1\/invoices$/, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [invoice(1, 'sent')], total: 1 }),
    }),
  );
  // Accepted quotes.
  await page.route(/\/api\/v1\/quotes(\?|$)/, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [{
          id: 101, customer_name: 'Acme', customer_company: 'Acme Solar',
          vertical: 'solar', total_amount_usd: '4960.00', status: 'accepted',
          created_at: NOW,
        }],
        total: 1,
      }),
    }),
  );
  await page.route('**/api/v1/invoices/from-quote/*', (route: Route) =>
    route.fulfill({ status: 201, contentType: 'application/json', body: '{}' }),
  );
  await page.route(/\/api\/v1\/invoices\/\d+$/, (route: Route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: '{}' }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('staff generates an invoice from an accepted quote', async ({ page }) => {
  await setup(page);
  await page.goto('/admin/invoices');
  await expect(page.getByTestId('accepted-quotes-card')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('accepted-quote-101')).toContainText('Acme Solar');

  const [req] = await Promise.all([
    page.waitForRequest(
      (r) =>
        /\/invoices\/from-quote\/101$/.test(r.url()) && r.method() === 'POST',
    ),
    page.getByTestId('generate-invoice-101').click(),
  ]);
  expect(req.url()).toContain('/invoices/from-quote/101');
});

test('a quote that is already invoiced shows WHICH invoice', async ({ page }) => {
  // 🔴 The double-billing refusal is only useful if the operator can read it.
  // The hook used to look for FastAPI's bare `detail`, but the API returns the
  // `{ error: { code, message } }` envelope — so this message was replaced by a
  // generic "Failed to generate invoice" and the operator had no idea which
  // invoice already existed.
  await setup(page);
  await page.unroute('**/api/v1/invoices/from-quote/*');
  await page.route('**/api/v1/invoices/from-quote/*', (route: Route) =>
    route.fulfill({
      status: 409,
      contentType: 'application/json',
      body: JSON.stringify({
        error: {
          code: 'CONFLICT',
          message:
            'Quote 101 is already invoiced as INV-00042 (status "sent"). ' +
            'Void that invoice to reissue.',
          details: {},
        },
      }),
    }),
  );

  await page.goto('/admin/invoices');
  await expect(page.getByTestId('accepted-quotes-card')).toBeVisible({
    timeout: 10_000,
  });
  await page.getByTestId('generate-invoice-101').click();

  await expect(page.getByText(/INV-00042/)).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText(/Void that invoice to reissue/)).toBeVisible();
});

test('staff changes an invoice status', async ({ page }) => {
  await setup(page);
  await page.goto('/admin/invoices');
  await expect(page.getByTestId('admin-invoices-table')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('admin-invoice-1')).toContainText('Orsted');

  const [req] = await Promise.all([
    page.waitForRequest(
      (r) => /\/invoices\/1$/.test(r.url()) && r.method() === 'PATCH',
    ),
    page.getByTestId('invoice-status-1').selectOption('paid'),
  ]);
  expect(JSON.parse(req.postData() || '{}')).toMatchObject({ status: 'paid' });
});
