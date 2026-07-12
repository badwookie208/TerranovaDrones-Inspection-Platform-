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

test('create form submits latitude/longitude as the centroid', async ({ page }) => {
  await mockCreateSiteOk(page);

  await page.goto('/sites');
  await page.getByTestId('new-site-button').click();
  await page.getByTestId('site-name-input').fill('Created From Test');
  await page.getByTestId('site-location-input').fill('Midland County, TX');
  await page.getByTestId('site-lat-input').fill('31.9');
  await page.getByTestId('site-lng-input').fill('-102.1');

  const requestPromise = page.waitForRequest(
    (req) => req.url().endsWith('/api/v1/sites') && req.method() === 'POST',
  );
  await page.getByTestId('create-site-submit').click();
  const req = await requestPromise;
  const body = JSON.parse(req.postData() ?? '{}');
  expect(body).toMatchObject({
    name: 'Created From Test',
    location_text: 'Midland County, TX',
    centroid: { lat: 31.9, lng: -102.1 },
  });
});

test('one coordinate without the other is rejected client-side', async ({ page }) => {
  await page.goto('/sites');
  await page.getByTestId('new-site-button').click();
  await page.getByTestId('site-name-input').fill('Half Located');
  await page.getByTestId('site-lat-input').fill('31.9'); // longitude left blank
  await page.getByTestId('create-site-submit').click();
  await expect(page.getByTestId('create-site-error')).toBeVisible();
  // Sheet stays open; no POST is sent.
  await expect(page.getByTestId('create-site-sheet')).toBeVisible();
});

function mockUpdateSiteOk(page: import('@playwright/test').Page) {
  return page.route(`**/api/v1/sites/${TEST_SITE_ID}`, (route: Route) => {
    if (route.request().method() !== 'PATCH') return route.fallback();
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: TEST_SITE_ID,
        organization_id: TEST_ORG_ID,
        name: 'Test Solar Site',
        vertical: 'solar',
        location_text: 'Permian Basin',
        centroid: { lat: 31.9, lng: -102.1 },
        capacity_mw: null,
        commissioned_date: null,
        module_count: null,
        module_wp: null,
        nerc_cip_classification: null,
        settings: {},
        created_at: NOW,
        updated_at: NOW,
      }),
    });
  });
}

test('editing a site opens the sheet prefilled and PATCHes the changes', async ({
  page,
}) => {
  await mockUpdateSiteOk(page);

  await page.goto('/sites');
  await page.getByTestId(`edit-site-${TEST_SITE_ID}`).click();
  await expect(page.getByRole('heading', { name: 'Edit site' })).toBeVisible();
  // Pre-filled from the existing site.
  await expect(page.getByTestId('site-name-input')).toHaveValue('Test Solar Site');

  await page.getByTestId('site-lat-input').fill('31.9');
  await page.getByTestId('site-lng-input').fill('-102.1');

  const requestPromise = page.waitForRequest(
    (req) =>
      req.url().includes(`/api/v1/sites/${TEST_SITE_ID}`) &&
      req.method() === 'PATCH',
  );
  await page.getByTestId('create-site-submit').click();
  const req = await requestPromise;
  const body = JSON.parse(req.postData() ?? '{}');
  expect(body).toMatchObject({
    name: 'Test Solar Site',
    centroid: { lat: 31.9, lng: -102.1 },
  });

  await expect(page.getByTestId('create-site-sheet')).toHaveCount(0);
});

function mockDeleteSiteOk(page: import('@playwright/test').Page) {
  return page.route(`**/api/v1/sites/${TEST_SITE_ID}`, (route: Route) => {
    if (route.request().method() !== 'DELETE') return route.fallback();
    return route.fulfill({ status: 204, body: '' });
  });
}

test('admin sees Delete and it DELETEs after confirmation', async ({ page }) => {
  await mockDeleteSiteOk(page);
  page.on('dialog', (d) => d.accept()); // accept the confirm()

  await page.goto('/sites');
  const del = page.getByTestId(`delete-site-${TEST_SITE_ID}`);
  await expect(del).toBeVisible();

  const requestPromise = page.waitForRequest(
    (req) =>
      req.url().includes(`/api/v1/sites/${TEST_SITE_ID}`) &&
      req.method() === 'DELETE',
  );
  await del.click();
  await requestPromise;
});

test('non-admin (customer) does not see the Delete action', async ({ page }) => {
  // Override the current-user mock to a viewer role.
  await page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: TEST_ORG_ID,
        email: 'viewer@terranova.local',
        full_name: 'Viewer',
        role: 'viewer',
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );

  await page.goto('/sites');
  // Since the role-hardening arc a viewer is read-only: the row renders, but
  // both Edit (admin/analyst/staff) and Delete (admin) are hidden.
  await expect(page.getByRole('link', { name: 'Test Solar Site' })).toBeVisible();
  await expect(page.getByTestId(`edit-site-${TEST_SITE_ID}`)).toHaveCount(0);
  await expect(page.getByTestId(`delete-site-${TEST_SITE_ID}`)).toHaveCount(0);
});
