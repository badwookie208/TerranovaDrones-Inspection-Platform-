import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Customer "Invoices" page (customer-org-hierarchy PR 7b): read-only list of
 * the org's invoices with number / amount / status. Backend mocked.
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';

function mockUsersMe(page: Page, role: string = 'viewer') {
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: ORG_ID,
        email: 'user@test.dev',
        full_name: 'User',
        role,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

function invoice(
  id: number,
  status: string,
  paidAt: string | null = null,
  opts: { amount?: string; dueAt?: string | null } = {},
) {
  return {
    id,
    number: `INV-${String(id).padStart(5, '0')}`,
    organization_id: ORG_ID,
    quote_id: null,
    status,
    amount_total_usd: opts.amount ?? '2100.00',
    issued_at: NOW,
    due_at: opts.dueAt !== undefined ? opts.dueAt : NOW,
    paid_at: paidAt,
    created_at: NOW,
  };
}

function mockInvoices(page: Page, items: Array<Record<string, unknown>>) {
  return page.route('**/api/v1/invoices/mine', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items, total: items.length }),
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('customer sees their invoices with number + status', async ({ page }) => {
  await mockUsersMe(page, 'viewer');
  await mockInvoices(page, [
    invoice(1, 'paid', NOW),
    invoice(2, 'sent'),
  ]);

  await page.goto('/invoices');
  await expect(page.getByTestId('customer-invoices-page')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('invoice-row-1')).toContainText('INV-00001');
  await expect(page.getByTestId('invoice-row-1')).toContainText('paid');
  await expect(page.getByTestId('invoice-row-2')).toContainText('sent');
});

test('PDF button fetches the invoice PDF endpoint', async ({ page }) => {
  await mockUsersMe(page, 'viewer');
  await mockInvoices(page, [invoice(1, 'sent')]);
  await page.route('**/api/v1/invoices/mine/1/pdf', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/pdf',
      body: '%PDF-STUB',
    }),
  );

  await page.goto('/invoices');
  await expect(page.getByTestId('customer-invoices-page')).toBeVisible({
    timeout: 10_000,
  });
  const [req] = await Promise.all([
    page.waitForRequest(
      (r) => /\/invoices\/mine\/1\/pdf$/.test(r.url()) && r.method() === 'GET',
    ),
    page.getByTestId('invoice-pdf-1').click(),
  ]);
  expect(req.url()).toContain('/invoices/mine/1/pdf');
});

test('empty state renders when there are no invoices', async ({ page }) => {
  await mockUsersMe(page, 'viewer');
  await mockInvoices(page, []);

  await page.goto('/invoices');
  await expect(page.getByTestId('invoices-empty')).toBeVisible({
    timeout: 10_000,
  });
});

test('"Unpaid only" filters to outstanding (sent) invoices', async ({
  page,
}) => {
  await mockUsersMe(page, 'viewer');
  await mockInvoices(page, [
    invoice(1, 'paid', NOW),
    invoice(2, 'sent'),
    invoice(3, 'void'),
  ]);

  await page.goto('/invoices');
  await expect(page.getByTestId('customer-invoices-page')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('invoice-row-1')).toBeVisible();
  await expect(page.getByTestId('invoice-row-3')).toBeVisible();

  await page.getByTestId('invoices-unpaid-toggle').click();
  // Only the 'sent' invoice remains.
  await expect(page.getByTestId('invoice-row-2')).toBeVisible();
  await expect(page.getByTestId('invoice-row-1')).toHaveCount(0);
  await expect(page.getByTestId('invoice-row-3')).toHaveCount(0);

  // Toggling off restores the full list.
  await page.getByTestId('invoices-unpaid-toggle').click();
  await expect(page.getByTestId('invoice-row-1')).toBeVisible();
});

test('"Unpaid only" shows the all-paid-up message when nothing is owed', async ({
  page,
}) => {
  await mockUsersMe(page, 'viewer');
  await mockInvoices(page, [invoice(1, 'paid', NOW)]);

  await page.goto('/invoices');
  await expect(page.getByTestId('invoice-row-1')).toBeVisible({
    timeout: 10_000,
  });
  await page.getByTestId('invoices-unpaid-toggle').click();
  await expect(page.getByTestId('invoices-empty')).toContainText('all paid up');
});

test('sorting by amount orders rows ascending then descending', async ({
  page,
}) => {
  await mockUsersMe(page, 'viewer');
  await mockInvoices(page, [
    invoice(1, 'sent', null, { amount: '300.00' }),
    invoice(2, 'sent', null, { amount: '100.00' }),
    invoice(3, 'sent', null, { amount: '200.00' }),
  ]);

  await page.goto('/invoices');
  await expect(page.getByTestId('customer-invoices-page')).toBeVisible({
    timeout: 10_000,
  });

  // Ascending: 100, 200, 300 → rows 2, 3, 1.
  await page.getByTestId('invoices-sort-amount').click();
  const asc = page.getByTestId(/^invoice-row-\d+$/);
  await expect(asc.nth(0)).toHaveAttribute('data-testid', 'invoice-row-2');
  await expect(asc.nth(1)).toHaveAttribute('data-testid', 'invoice-row-3');
  await expect(asc.nth(2)).toHaveAttribute('data-testid', 'invoice-row-1');

  // Descending: 300, 200, 100 → rows 1, 3, 2.
  await page.getByTestId('invoices-sort-amount').click();
  const desc = page.getByTestId(/^invoice-row-\d+$/);
  await expect(desc.nth(0)).toHaveAttribute('data-testid', 'invoice-row-1');
  await expect(desc.nth(2)).toHaveAttribute('data-testid', 'invoice-row-2');
});
