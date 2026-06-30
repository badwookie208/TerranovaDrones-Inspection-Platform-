import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

const NOW = new Date().toISOString();

function mockUsersMe(page: Page, role: 'admin' | 'viewer') {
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
  await stubSidebarDependencies(page);
});

test('admin sees the quote breakdown', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await page.route('**/api/v1/quotes/7', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 7,
        created_at: NOW,
        updated_at: NOW,
        created_by: null,
        customer_name: 'Acme Solar',
        customer_email: 'ops@acme-solar.com',
        customer_company: 'Acme LLC',
        customer_location: 'Midland, TX',
        vertical: 'solar',
        inputs: { vertical: 'solar', mw: 50, inspections_per_year: 1, travel_distance_miles: 0 },
        tier_base_amount_usd: '1700.00',
        total_amount_usd: '1900.00',
        status: 'draft',
        expires_at: NOW,
        pdf_s3_key: null,
        notes: 'high-priority pilot lead',
        line_items: [
          { id: 1, position: 0, label: 'Travel surcharge', amount_usd: '400.00', created_at: NOW },
          { id: 2, position: 1, label: 'Multi-year discount', amount_usd: '-200.00', created_at: NOW },
        ],
      }),
    }),
  );

  await page.goto('/admin/quotes/7');
  await expect(page.getByTestId('quote-detail')).toBeVisible();
  await expect(page.getByTestId('detail-tier-base')).toHaveText('$1,700.00');
  await expect(page.getByTestId('detail-total')).toHaveText('$1,900.00');
  // Both line items render
  await expect(page.getByTestId('detail-line-items').locator('div').filter({ hasText: 'Travel surcharge' })).toBeVisible();
  await expect(page.getByTestId('detail-line-items').locator('div').filter({ hasText: 'Multi-year discount' })).toBeVisible();
  // Internal notes visible
  await expect(page.getByText('high-priority pilot lead')).toBeVisible();
});

test('viewer hitting a quote detail sees the forbidden panel', async ({ page }) => {
  await mockUsersMe(page, 'viewer');
  await page.route('**/api/v1/quotes/7', (route: Route) =>
    route.fulfill({
      status: 403,
      contentType: 'application/json',
      body: JSON.stringify({ error: { code: 'forbidden', message: 'admin role required', details: null } }),
    }),
  );

  await page.goto('/admin/quotes/7');
  await expect(page.getByTestId('quote-forbidden')).toBeVisible();
});

test('admin can download the quote PDF', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await page.route('**/api/v1/quotes/7', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 7,
        created_at: NOW,
        updated_at: NOW,
        created_by: null,
        customer_name: 'Acme Solar',
        customer_email: 'ops@acme-solar.com',
        customer_company: null,
        customer_location: 'Midland, TX',
        vertical: 'solar',
        inputs: { vertical: 'solar' },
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

  let pdfRequested = false;
  await page.route('**/api/v1/quotes/7/pdf', (route: Route) => {
    pdfRequested = true;
    return route.fulfill({
      status: 200,
      contentType: 'application/pdf',
      body: Buffer.from('%PDF-FAKE'),
    });
  });

  await page.goto('/admin/quotes/7');
  await expect(page.getByTestId('download-pdf')).toBeVisible();
  await page.getByTestId('download-pdf').click();
  // Wait for the button to flip back from "Downloading…" to "Download PDF"
  await expect(page.getByTestId('download-pdf')).toContainText('Download PDF', { timeout: 5000 });
  expect(pdfRequested).toBe(true);
});

test('draft quote shows Mark as sent button (PR δ)', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await page.route('**/api/v1/quotes/30', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 30, created_at: NOW, updated_at: NOW, created_by: null,
        customer_name: 'Acme', customer_email: 'a@acme.com', customer_company: null,
        customer_location: 'Midland, TX', vertical: 'solar', inputs: { vertical: 'solar' },
        tier_base_amount_usd: '1700.00', total_amount_usd: '1700.00',
        status: 'draft', expires_at: NOW, pdf_s3_key: null, notes: null, line_items: [],
      }),
    }),
  );

  await page.goto('/admin/quotes/30');
  await expect(page.getByTestId('status-transitions')).toBeVisible();
  await expect(page.getByTestId('status-action-sent')).toBeVisible();
  await expect(page.getByTestId('status-action-accepted')).toHaveCount(0);
  await expect(page.getByTestId('status-action-declined')).toHaveCount(0);
});

test('sent quote shows accepted + declined buttons (PR δ)', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await page.route('**/api/v1/quotes/31', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 31, created_at: NOW, updated_at: NOW, created_by: null,
        customer_name: 'Acme', customer_email: 'a@acme.com', customer_company: null,
        customer_location: 'Midland, TX', vertical: 'solar', inputs: { vertical: 'solar' },
        tier_base_amount_usd: '1700.00', total_amount_usd: '1700.00',
        status: 'sent', expires_at: NOW, pdf_s3_key: null, notes: null, line_items: [],
      }),
    }),
  );

  await page.goto('/admin/quotes/31');
  await expect(page.getByTestId('status-action-accepted')).toBeVisible();
  await expect(page.getByTestId('status-action-declined')).toBeVisible();
  await expect(page.getByTestId('status-action-sent')).toHaveCount(0);
});

test('terminal status (accepted) shows no transition buttons (PR δ)', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await page.route('**/api/v1/quotes/32', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 32, created_at: NOW, updated_at: NOW, created_by: null,
        customer_name: 'Acme', customer_email: 'a@acme.com', customer_company: null,
        customer_location: 'Midland, TX', vertical: 'solar', inputs: { vertical: 'solar' },
        tier_base_amount_usd: '1700.00', total_amount_usd: '1700.00',
        status: 'accepted', expires_at: NOW, pdf_s3_key: null, notes: null, line_items: [],
      }),
    }),
  );

  await page.goto('/admin/quotes/32');
  await expect(page.getByTestId('quote-detail')).toBeVisible();
  await expect(page.getByTestId('status-transitions')).toHaveCount(0);
});

test('expiry warning badge appears within 7 days (PR δ)', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  const inThreeDays = new Date(Date.now() + 3 * 86_400_000).toISOString();
  await page.route('**/api/v1/quotes/33', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 33, created_at: NOW, updated_at: NOW, created_by: null,
        customer_name: 'Acme', customer_email: 'a@acme.com', customer_company: null,
        customer_location: 'Midland, TX', vertical: 'solar', inputs: { vertical: 'solar' },
        tier_base_amount_usd: '1700.00', total_amount_usd: '1700.00',
        status: 'sent', expires_at: inThreeDays, pdf_s3_key: null, notes: null, line_items: [],
      }),
    }),
  );

  await page.goto('/admin/quotes/33');
  await expect(page.getByTestId('expiring-soon-badge')).toBeVisible();
});

test('error state shows production-facing copy + back link', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await page.route('**/api/v1/quotes/9999', (route: Route) =>
    route.fulfill({
      status: 404,
      contentType: 'application/json',
      body: JSON.stringify({ error: { code: 'not_found', message: 'quote not found', details: null } }),
    }),
  );

  await page.goto('/admin/quotes/9999');
  await expect(page.getByTestId('quote-error')).toBeVisible();
  await expect(page.getByRole('link', { name: /Back to new quote/ })).toBeVisible();
});
