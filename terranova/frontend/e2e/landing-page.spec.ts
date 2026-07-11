import { test, expect } from '@playwright/test';

/**
 * Customer landing page at `/` + auth-page brand chrome.
 *
 * Closes S1.2 + S2.1 from `customer-onboarding-newcomer-assessment-
 * 2026-06-28.md` plus Move #1 positioning from
 * `competitive-substation-positioning-2026-06-28.md` (D1=solar-led,
 * substation-strong; D5/D6=founder text-only chip only):
 * - Hero: solar-led headline + a prominent substation wedge callout
 *   (NERC CIP-aware + small-cloud-footprint) + founder text-only chip
 * - Pillar row: solar PV / NERC CIP-aware substation / controlled local
 *   processing
 * - Operator app named inside the data pillar, framed as Terranova-operated
 *   (managed service — the customer never runs it)
 * - Sign-in wrapped in Terranova brand chrome; /sign-up is an invite-only
 *   notice (no self-serve registration)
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

test('landing page hero renders the solar-led headline', async ({
  page,
}) => {
  const response = await page.goto('/', { waitUntil: 'commit' });
  expect(response?.status()).toBe(200);
  const html = await response?.text();
  // Server-rendered HTML must carry the hero copy so a customer hitting
  // the URL cold sees product context before client JS boots. D1 resolved
  // to solar-led: the headline leads with solar (near-term revenue), and
  // substation gets its own strong wedge callout (asserted below).
  expect(html).toMatch(/Solar drone inspections/i);
  expect(html).toMatch(/built by field techs/i);
});

test('landing page hero carries the substation owned-data wedge callout', async ({
  page,
}) => {
  const response = await page.goto('/', { waitUntil: 'commit' });
  const html = await response?.text();
  // D1 substation-strong: even with a solar-led headline, the substation
  // differentiator (NERC CIP-aware + a small cloud footprint from on-site
  // processing — the wedge full-cloud vendors structurally can't serve) sits
  // prominently in the hero, not buried below the fold.
  expect(html).toMatch(/Substations too/i);
  expect(html).toMatch(/NERC CIP-aware substation inspections/i);
  expect(html).toMatch(/small cloud footprint/i);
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

test('landing page data pillar frames Terranova as the operator', async ({
  page,
}) => {
  const response = await page.goto('/', { waitUntil: 'commit' });
  const html = await response?.text();
  // Managed-service framing: Terranova runs the (proprietary) desktop operator
  // app on-site; the customer only sees the portal. Guards against the copy
  // regressing to the old "your crew runs it / your data on your machines"
  // self-operated narrative.
  expect(html).toMatch(/desktop operator app/i);
  expect(html).toMatch(/We run the inspection/i);
});

test('landing page CTAs link to request-an-inspection + sign-in + help', async ({
  page,
}) => {
  const response = await page.goto('/', { waitUntil: 'commit' });
  const html = await response?.text();
  // No self-serve sign-up: the primary CTA is "request an inspection"
  // (lead capture), not a registration form.
  expect(html).toMatch(/href="\/get-started"/);
  expect(html).toMatch(/href="\/sign-in"/);
  expect(html).toMatch(/href="\/help"/);
  expect(html).not.toMatch(/href="\/sign-up"/);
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

test('sign-up page is an invite-only notice, not a registration form', async ({
  page,
}) => {
  const response = await page.goto('/sign-up', { waitUntil: 'commit' });
  const html = await response?.text();
  // Brand chrome is still present…
  expect(html).toMatch(/Back to home/i);
  expect(html).toMatch(/Terranova/);
  // …but there's no self-serve registration — it routes to request-an-
  // inspection / sign-in instead (Terranova is a proprietary managed service).
  expect(html).toMatch(/Access is by invitation/i);
  expect(html).toMatch(/href="\/get-started"/);
  expect(html).toMatch(/href="\/sign-in"/);
});
