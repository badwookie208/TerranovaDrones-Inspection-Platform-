import { test, expect, type Route } from '@playwright/test';

import { installApiMocks, TEST_ORG_ID, TEST_SITE_ID } from './fixtures/api-mocks';
import { signInAsDevUser } from './fixtures/auth';

/**
 * Verifies the Create Site sheet on /sites:
 *  - clicking "New site" opens the sheet
 *  - submitting POSTs to /api/v1/sites with the form payload
 *  - on success the sheet closes
 *  - on backend error the message is shown without closing
 */

const NOW = new Date().toISOString();

function mockCreateSiteOk(page: import('@playwright/test').Page) {
  return page.route('**/api/v1/sites', (route: Route) => {
    if (route.request().method() !== 'POST') return route.fallback();
    return route.fulfill({
      status: 201,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 'new-site-uuid-aaaa-bbbb-cccc-dddddddddddd',
        organization_id: TEST_ORG_ID,
        name: 'Created From Test',
        vertical: 'solar',
        location_text: null,
        centroid: null,
        capacity_mw: 75,
        commissioned_date: null,
        module_count: 120000,
        module_wp: null,
        nerc_cip_classification: null,
        settings: {},
        created_at: NOW,
        updated_at: NOW,
      }),
    });
  });
}

function mockCreateSiteError(page: import('@playwright/test').Page) {
  return page.route('**/api/v1/sites', (route: Route) => {
    if (route.request().method() !== 'POST') return route.fallback();
    return route.fulfill({
      status: 422,
      contentType: 'application/json',
      body: JSON.stringify({
        error: {
          code: 'VALIDATION_ERROR',
          message: 'Name already taken',
          details: {},
        },
      }),
    });
  });
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await installApiMocks(page, { defects: [] });
});

test('clicking "New site" opens the create sheet', async ({ page }) => {
  await page.goto('/sites');
  const button = page.getByTestId('new-site-button');
  await expect(button).toBeVisible({ timeout: 10_000 });
  await button.click();
  await expect(page.getByTestId('create-site-sheet')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'New site' })).toBeVisible();
});

test('submitting a valid form POSTs and closes the sheet', async ({ page }) => {
  await mockCreateSiteOk(page);

  await page.goto('/sites');
  await page.getByTestId('new-site-button').click();
  await page.getByTestId('site-name-input').fill('Created From Test');
  await page.getByTestId('site-capacity-input').fill('75');
  await page.getByTestId('site-modules-input').fill('120000');

  const requestPromise = page.waitForRequest(
    (req) =>
      req.url().endsWith('/api/v1/sites') && req.method() === 'POST',
  );
  await page.getByTestId('create-site-submit').click();
  const req = await requestPromise;
  const body = JSON.parse(req.postData() ?? '{}');
  expect(body).toMatchObject({
    name: 'Created From Test',
    vertical: 'solar',
    capacity_mw: 75,
    module_count: 120000,
  });

  await expect(page.getByTestId('create-site-sheet')).toHaveCount(0);
});

test('backend error keeps the sheet open and shows the message', async ({ page }) => {
  await mockCreateSiteError(page);

  await page.goto('/sites');
  await page.getByTestId('new-site-button').click();
  await page.getByTestId('site-name-input').fill('Duplicate Site');
  await page.getByTestId('create-site-submit').click();

  await expect(page.getByTestId('create-site-error')).toBeVisible();
  await expect(page.getByTestId('create-site-error')).toContainText('Name already taken');
  // Sheet remains open so the operator can adjust + retry.
  await expect(page.getByTestId('create-site-sheet')).toBeVisible();
});

test('submit button is disabled until name is non-empty', async ({ page }) => {
  await page.goto('/sites');
  await page.getByTestId('new-site-button').click();
  const submit = page.getByTestId('create-site-submit');
  await expect(submit).toBeDisabled();
  await page.getByTestId('site-name-input').fill('A');
  await expect(submit).toBeEnabled();
  // Just-whitespace also disables.
  await page.getByTestId('site-name-input').fill('   ');
  await expect(submit).toBeDisabled();
});

test('vertical selector exposes solar + substation options', async ({ page }) => {
  await page.goto('/sites');
  await page.getByTestId('new-site-button').click();
  const select = page.getByTestId('site-vertical-select');
  await expect(select).toHaveValue('solar');
  // Both options are present in the DOM.
  await expect(select.locator('option[value="solar"]')).toHaveCount(1);
  await expect(select.locator('option[value="substation"]')).toHaveCount(1);
});

// Use the unused import so eslint doesn't flag it (TEST_SITE_ID kept for parity
// with the other specs in case future tests want to seed mocked sites).
void TEST_SITE_ID;
