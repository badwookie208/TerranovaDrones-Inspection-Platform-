import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Customer "My quotes" page (customer-org-hierarchy PR 6b): view attached
 * quotes + accept/e-sign a 'sent' quote (admin only). Backend mocked via
 * page.route.
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';

function mockUsersMe(page: Page, role: string = 'admin') {
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: ORG_ID,
        email: 'admin@test.dev',
        full_name: 'Admin',
        role,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

function quote(id: number, status: string, signature: string | null = null) {
  return {
    id,
    customer_name: 'Acme',
    customer_company: 'Acme Solar',
    vertical: 'solar',
    total_amount_usd: '2100.00',
    status,
    expires_at: NOW,
    organization_id: ORG_ID,
    accepted_at: status === 'accepted' ? NOW : null,
    signature_name: signature,
    created_at: NOW,
  };
}

function mockQuotes(page: Page, store: Array<Record<string, unknown>>) {
  // Accept route registered first; Playwright matches most-recently-added
  // first, so register the broader list route LAST.
  page.route('**/api/v1/quotes/mine/*/accept', (route: Route) => {
    const m = route.request().url().match(/\/quotes\/mine\/(\d+)\/accept/);
    const id = m ? Number(m[1]) : -1;
    const body = JSON.parse(route.request().postData() || '{}');
    const q = store.find((x) => x.id === id) as Record<string, unknown>;
    if (q) {
      q.status = 'accepted';
      q.signature_name = body.signature_name;
      q.accepted_at = NOW;
    }
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(q),
    });
  });
  // Customer quote PDF stream. Registered before the broad list route; its
  // URL (/mine/{id}/pdf) is disjoint from the list glob (ends in /mine) so
  // order is belt-and-suspenders.
  page.route('**/api/v1/quotes/mine/*/pdf', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/pdf',
      body: '%PDF-1.4 test quote',
    }),
  );
  return page.route('**/api/v1/quotes/mine', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: store, total: store.length }),
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('admin sees quotes and accepts a sent one', async ({ page }) => {
  const store: Array<Record<string, unknown>> = [
    quote(101, 'sent'),
    quote(102, 'accepted', 'Bob Prior'),
  ];
  await mockUsersMe(page, 'admin');
  await mockQuotes(page, store);

  await page.goto('/quotes');
  await expect(page.getByTestId('customer-quotes-page')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('quote-row-101')).toBeVisible();
  // Already-accepted quote shows the signer, not an accept button.
  await expect(page.getByTestId('quote-row-102')).toContainText('Bob Prior');

  await page.getByTestId('accept-quote-101').click();
  await expect(page.getByTestId('sign-quote-sheet')).toBeVisible();
  await page.getByTestId('signature-input').fill('Jane Buyer');

  const [req] = await Promise.all([
    page.waitForRequest(
      (r) =>
        /\/quotes\/mine\/101\/accept$/.test(r.url()) && r.method() === 'POST',
    ),
    page.getByTestId('sign-submit').click(),
  ]);
  expect(JSON.parse(req.postData() || '{}')).toMatchObject({
    signature_name: 'Jane Buyer',
  });

  // After the mutation invalidates + refetches, #101 shows as signed.
  await expect(page.getByTestId('quote-row-101')).toContainText('Jane Buyer');
});

test('any customer can view the quote PDF before signing', async ({ page }) => {
  const store: Array<Record<string, unknown>> = [quote(301, 'sent')];
  // A viewer (can't sign) can still download the PDF — it's a read action.
  await mockUsersMe(page, 'viewer');
  await mockQuotes(page, store);

  await page.goto('/quotes');
  await expect(page.getByTestId('customer-quotes-page')).toBeVisible({
    timeout: 10_000,
  });

  // The per-row "View PDF" button streams the customer PDF endpoint.
  const [rowReq] = await Promise.all([
    page.waitForRequest(
      (r) =>
        /\/quotes\/mine\/301\/pdf$/.test(r.url()) && r.method() === 'GET',
    ),
    page.getByTestId('view-quote-pdf-301').click(),
  ]);
  expect(rowReq.url()).toContain('/quotes/mine/301/pdf');
});

test('admin can review the quote PDF from inside the sign sheet', async ({
  page,
}) => {
  const store: Array<Record<string, unknown>> = [quote(401, 'sent')];
  await mockUsersMe(page, 'admin');
  await mockQuotes(page, store);

  await page.goto('/quotes');
  await expect(page.getByTestId('customer-quotes-page')).toBeVisible({
    timeout: 10_000,
  });

  await page.getByTestId('accept-quote-401').click();
  await expect(page.getByTestId('sign-quote-sheet')).toBeVisible();

  // The review-before-sign link inside the sheet hits the same PDF endpoint.
  const [sheetReq] = await Promise.all([
    page.waitForRequest(
      (r) =>
        /\/quotes\/mine\/401\/pdf$/.test(r.url()) && r.method() === 'GET',
    ),
    page.getByTestId('sign-sheet-view-pdf').click(),
  ]);
  expect(sheetReq.url()).toContain('/quotes/mine/401/pdf');
});

test('viewer cannot accept (no sign button)', async ({ page }) => {
  const store: Array<Record<string, unknown>> = [quote(201, 'sent')];
  await mockUsersMe(page, 'viewer');
  await mockQuotes(page, store);

  await page.goto('/quotes');
  await expect(page.getByTestId('customer-quotes-page')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('quote-row-201')).toBeVisible();
  await expect(page.getByTestId('accept-quote-201')).toHaveCount(0);
});
