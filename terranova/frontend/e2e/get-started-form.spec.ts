import { test, expect } from '@playwright/test';

/**
 * /get-started intake form + /get-started/thanks confirmation —
 * Competitive Move #2 PR β.
 *
 * Frontend half of the free-first-flight funnel. Backend POST
 * `/api/v1/leads/free-flight-request` validated separately by
 * tests/test_leads.py (10 backend tests).
 */

test('get-started form renders all 6 fields', async ({ page }) => {
  const response = await page.goto('/get-started', { waitUntil: 'commit' });
  expect(response?.status()).toBe(200);
  const html = await response?.text();
  // Form structure is in the streamed payload as field labels.
  expect(html).toMatch(/Your name/i);
  expect(html).toMatch(/Work email/i);
  expect(html).toMatch(/Vertical/);
  expect(html).toMatch(/Solar PV/);
  expect(html).toMatch(/Substation/);
  expect(html).toMatch(/Site capacity, MW/i);
  expect(html).toMatch(/Site location/i);
  expect(html).toMatch(/Tell us about your site/i);
  expect(html).toMatch(/Request free first inspection/i);
});

test('get-started form submits + redirects to thanks page', async ({
  page,
}) => {
  // Intercept the POST so the test doesn't depend on a running backend.
  await page.route(
    '**/api/v1/leads/free-flight-request',
    async (route) => {
      const request = route.request();
      const body = request.postDataJSON();
      // Verify the payload shape matches LeadCreate.
      expect(body).toMatchObject({
        name: expect.any(String),
        email: expect.any(String),
        vertical: expect.stringMatching(/^(solar|substation|both)$/),
        location: expect.any(String),
        description: expect.any(String),
      });
      await route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify({ ok: true }),
      });
    },
  );

  await page.goto('/get-started');
  await page.getByLabel('Your name').fill('Real Buyer');
  await page.getByLabel('Work email').fill('buyer@example.com');
  await page.getByLabel(/Site location/i).fill('Midland, TX');
  await page.getByLabel(/Tell us about your site/i).fill('50 MW solar.');

  await page.getByTestId('get-started-submit').click();

  await page.waitForURL('**/get-started/thanks');
  await expect(
    page.getByText(/we'll be in touch within two business days/i),
  ).toBeVisible();
});

test('get-started form surfaces 429 rate-limit message inline', async ({
  page,
}) => {
  await page.route(
    '**/api/v1/leads/free-flight-request',
    async (route) =>
      route.fulfill({
        status: 429,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'Rate limit exceeded' }),
      }),
  );

  await page.goto('/get-started');
  await page.getByLabel('Your name').fill('Burst Tester');
  await page.getByLabel('Work email').fill('burst@example.com');
  await page.getByLabel(/Site location/i).fill('Anywhere');
  await page
    .getByLabel(/Tell us about your site/i)
    .fill('Many forms many quick.');

  await page.getByTestId('get-started-submit').click();

  await expect(page.getByTestId('get-started-error')).toBeVisible();
  await expect(page.getByTestId('get-started-error')).toContainText(
    /too many submissions/i,
  );
});

test('thanks page renders confirmation + back-to-home link', async ({
  page,
}) => {
  const response = await page.goto('/get-started/thanks', {
    waitUntil: 'commit',
  });
  expect(response?.status()).toBe(200);
  const html = await response?.text();
  expect(html).toMatch(/Request received/i);
  expect(html).toMatch(/we'll be in touch/i);
  expect(html).toMatch(/Back to home/i);
  // Back-to-home points at /.
  expect(html).toMatch(/href="\/"/);
});

test('pricing page free-flight CTA points at /get-started', async ({
  page,
}) => {
  const response = await page.goto('/pricing', { waitUntil: 'commit' });
  const html = await response?.text();
  // The free-flight card CTA used to point at /help; PR β flips it to /get-started.
  expect(html).toMatch(/href="\/get-started"/);
  expect(html).toMatch(/Request free first inspection/i);
});

test('robots.txt allows /pricing + /get-started for indexing', async ({
  page,
}) => {
  const response = await page.goto('/robots.txt');
  const body = await response?.text();
  // Multiple Allow lines for the marketing surfaces.
  expect(body).toMatch(/Allow:\s*\//);
  expect(body).toMatch(/Allow:\s*\/pricing/);
  expect(body).toMatch(/Allow:\s*\/get-started/);
});
