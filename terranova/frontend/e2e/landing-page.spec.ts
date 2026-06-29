import { test, expect } from '@playwright/test';

/**
 * Customer landing page at `/` + auth-page brand chrome.
 *
 * Closes S1.2 + S2.1 from `customer-onboarding-newcomer-assessment-
 * 2026-06-28.md` plus Move #1 positioning from
 * `competitive-substation-positioning-2026-06-28.md`:
 * - Hero: solar+substation co-equal headline + founder text-only chip
 * - Pillar row: solar PV / NERC CIP-aware substation / operator-owned data
 * - Operator Qt app named inside the data pillar
 * - Sign-in + sign-up pages wrapped in Terranova brand chrome
 *
 * Playwright runs with NEXT_PUBLIC_AUTH_DEV_BYPASS=true so a fresh page
 * load at `/` would normally redirect to /dev-login. The page short-
 * circuits AUTH_DEV_BYPASS_ENABLED before rendering landing, so to test
 * the landing surface we clear the dev-bypass cookie/storage by visiting
 * the page with the dev flag *off* via storage manipulation... actually
 * simpler: route around the redirect by inspecting the static HTML
 * before client-side hydration runs the redirect effect.
 *
 * page.goto with `waitUntil: 'commit'` returns once the navigation
 * commits (server HTML loaded) but BEFORE useEffect runs the redirect.
 * That gives us a window to verify the landing markup is in the
 * server-rendered HTML (which IS what a real signed-out customer
 * arriving via referral sees before client JS boots).
 */

test('landing page hero renders solar+substation co-equal headline', async ({
  page,
}) => {
  const response = await page.goto('/', { waitUntil: 'commit' });
  expect(response?.status()).toBe(200);
  const html = await response?.text();
  // Server-rendered HTML must carry the hero copy so a customer hitting
  // the URL cold sees product context before client JS boots.
  expect(html).toMatch(/Solar and substation drone inspections/i);
  expect(html).toMatch(/built by field techs/i);
});

test('landing page hero carries founder text-only chip', async ({ page }) => {
  const response = await page.goto('/', { waitUntil: 'commit' });
  const html = await response?.text();
  expect(html).toMatch(/10-year solar field service tech/i);
  expect(html).toMatch(/Part 107 pilot/i);
});

test('landing page substation pillar names NERC CIP explicitly', async ({
  page,
}) => {
  const response = await page.goto('/', { waitUntil: 'commit' });
  const html = await response?.text();
  expect(html).toMatch(/NERC CIP-aware substation inspections/i);
});

test('landing page data pillar names the operator desktop app', async ({
  page,
}) => {
  const response = await page.goto('/', { waitUntil: 'commit' });
  const html = await response?.text();
  // Memo D4=a: explicitly mention the Qt app so the customer
  // understands the architectural split (field crew runs operator app,
  // customer sees dashboard).
  expect(html).toMatch(/field crew/i);
  expect(html).toMatch(/desktop operator app/i);
});

test('landing page CTAs link to sign-up + sign-in + help', async ({ page }) => {
  const response = await page.goto('/', { waitUntil: 'commit' });
  const html = await response?.text();
  expect(html).toMatch(/href="\/sign-up"/);
  expect(html).toMatch(/href="\/sign-in"/);
  expect(html).toMatch(/href="\/help"/);
});

test('sign-in page is wrapped in Terranova brand chrome', async ({ page }) => {
  const response = await page.goto('/sign-in', { waitUntil: 'commit' });
  const html = await response?.text();
  // Brand chrome: logo + "Terranova" wordmark + back-to-home link.
  // Clerk's default SignIn widget doesn't render "Back to home" copy,
  // so its presence is a positive signal for our chrome wrapper.
  // (We can't regex on data-testid attributes here because Next.js
  // streams the page payload as escaped JSON \"data-testid\":\"...\"
  // which doesn't match the unescaped form.)
  expect(html).toMatch(/Back to home/i);
  expect(html).toMatch(/Terranova/);
});

test('sign-up page is wrapped in Terranova brand chrome', async ({ page }) => {
  const response = await page.goto('/sign-up', { waitUntil: 'commit' });
  const html = await response?.text();
  expect(html).toMatch(/Back to home/i);
  expect(html).toMatch(/Terranova/);
});
