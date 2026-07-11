import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Staff /admin/onboarding form (customer-onboarding PR 3b): create a customer
 * org + admin + invite via POST /onboarding/customer. Backend mocked.
 */

const NOW = new Date().toISOString();

function mockUsersMe(page: Page) {
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: '00000000-0000-0000-0000-0000000000bb',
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

function mockOnboard(page: Page, invited = true) {
  return page.route('**/api/v1/onboarding/customer', (route: Route) =>
    route.fulfill({
      status: 201,
      contentType: 'application/json',
      body: JSON.stringify({
        organization: { id: 'org1', slug: 'permian-solar', name: 'Permian Solar' },
        primary_user_id: 'u1',
        primary_user_email: 'dana@permian-solar.com',
        invited,
        invite_error: invited ? null : 'no_secret',
      }),
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('staff onboards a customer; slug auto-derives from company name', async ({
  page,
}) => {
  await mockUsersMe(page);
  await mockOnboard(page, true);
  await page.goto('/admin/onboarding');
  await expect(page.getByTestId('onboard-form')).toBeVisible({ timeout: 10_000 });

  await page.getByTestId('onboard-org-name').fill('Permian Solar');
  await expect(page.getByTestId('onboard-slug')).toHaveValue('permian-solar');
  await page.getByTestId('onboard-email').fill('dana@permian-solar.com');

  const [req] = await Promise.all([
    page.waitForRequest(
      (r) => /\/onboarding\/customer$/.test(r.url()) && r.method() === 'POST',
    ),
    page.getByTestId('onboard-submit').click(),
  ]);
  expect(JSON.parse(req.postData() || '{}')).toMatchObject({
    org_name: 'Permian Solar',
    slug: 'permian-solar',
    primary_email: 'dana@permian-solar.com',
  });
  await expect(page.getByTestId('onboard-result')).toBeVisible();
  await expect(page.getByTestId('onboard-invited')).toBeVisible();
});

test('form prefills from query params (lead → convert deep-link)', async ({
  page,
}) => {
  await mockUsersMe(page);
  await mockOnboard(page);
  await page.goto(
    '/admin/onboarding?org_name=Acme%20Wind&email=ops@acme.com&lead_id=7',
  );
  await expect(page.getByTestId('onboard-org-name')).toHaveValue('Acme Wind', {
    timeout: 10_000,
  });
  await expect(page.getByTestId('onboard-slug')).toHaveValue('acme-wind');
  await expect(page.getByTestId('onboard-email')).toHaveValue('ops@acme.com');

  const [req] = await Promise.all([
    page.waitForRequest(
      (r) => /\/onboarding\/customer$/.test(r.url()) && r.method() === 'POST',
    ),
    page.getByTestId('onboard-submit').click(),
  ]);
  // lead_id from the query is threaded into the payload so the backend can
  // mark the lead converted.
  expect(JSON.parse(req.postData() || '{}')).toMatchObject({ lead_id: 7 });
});

test('shows a warning when the invite was not sent', async ({ page }) => {
  await mockUsersMe(page);
  await mockOnboard(page, false);
  await page.goto('/admin/onboarding');
  await page.getByTestId('onboard-org-name').fill('Permian Solar');
  await page.getByTestId('onboard-email').fill('dana@permian-solar.com');
  await page.getByTestId('onboard-submit').click();
  await expect(page.getByTestId('onboard-not-invited')).toBeVisible({
    timeout: 10_000,
  });
});
