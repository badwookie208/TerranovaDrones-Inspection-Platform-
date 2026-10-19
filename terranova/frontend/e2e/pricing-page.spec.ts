import { test, expect } from '@playwright/test';

/**
 * Public /pricing route — Competitive Move #2 PR α.
 *
 * Closes the differentiation gap surfaced by competitive-pricing-
 * transparency-2026-06-28.md: every competitor hides pricing behind
 * "contact sales"; we publish flat fees. This is a customer-facing
 * marketing surface; it MUST SSR cleanly + be indexable.
 *
 * Decisions resolved via AskUserQuestion before code:
 * - D1: $/MW/yr subscription + $/inspection (solar); flat $/yr platform
 *   fee + $/inspection (substation, because pure-utility substations
 *   aren't MW-denominated)
 * - D2: Solar $4/MW/yr + $1,500/inspection (revised 2026-06-30 to $6/MW/yr
 *   + a 5-tier size-BANDED per-inspection rate; revised again 2026-08-09 to
 *   $6/MW/yr + $1,200 mobilization + MARGINAL per-MW brackets, minimum
 *   $2,800). Substation $2,400/yr + $3,500/inspection (stays flat).
 *
 *   🔴 Why the 2026-08-09 change: the banded rate made price a STEP function
 *   of capacity and every step went DOWN — a 10.1 MW site billed $599 less
 *   than a 9.9 MW one, and the same held at 50, 100 and 250 MW. This page
 *   ADVERTISED that, so the table itself told customers a bigger site costs
 *   less. Marginal brackets are monotonic by construction.
 * - D4: Public /pricing route, linked from landing CTAs + footer
 * - D5: Substation transparent like solar (consistent with the
 *   "transparency as differentiation" thesis)
 * - Free-first-inspection card included on pricing page (intake form
 *   ships in PR β)
 */

test('pricing page renders solar tier with $6/MW/yr + marginal per-MW brackets', async ({
  page,
}) => {
  const response = await page.goto('/pricing', { waitUntil: 'commit' });
  expect(response?.status()).toBe(200);
  const html = await response?.text();
  expect(html).toMatch(/\$6 \/ MW \/ year/);
  expect(html).toMatch(/\$1,200 per inspection/);
  // Each of the 5 marginal bands appears with its $/MW rate.
  expect(html).toMatch(/First 10 MW/);
  expect(html).toMatch(/\$160 \/ MW/);
  expect(html).toMatch(/Next 10 [\s\S]{0,5} 50/);  // en-dash or hyphen
  expect(html).toMatch(/\$100 \/ MW/);
  expect(html).toMatch(/Next 50 [\s\S]{0,5} 100/);
  expect(html).toMatch(/\$70 \/ MW/);
  expect(html).toMatch(/Next 100 [\s\S]{0,5} 250/);
  expect(html).toMatch(/\$45 \/ MW/);
  expect(html).toMatch(/Above 250 MW/);
  expect(html).toMatch(/\$60 \/ MW/);
  expect(html).not.toMatch(/\$30 \/ MW/);  // the 250+ tail moved to $60 on 2026-10-19
  // The minimum, and the word that makes the table readable correctly.
  expect(html).toMatch(/Minimum \$2,800 per inspection/);
  expect(html).toMatch(/marginal/i);
  // Concrete example so the customer can self-estimate without a
  // calculator widget (deferred to a follow-up if metrics show demand).
  expect(html).toMatch(/50 MW portfolio · 2 flights \/ year/);
  // (50×6) + 2×(1200 + 10×160 + 40×100) = 300 + 2×6,800 = $13,900
  expect(html).toMatch(/\$13,900 \/ year/);
});

test('the advertised solar table cannot say a bigger site costs less', async ({
  page,
}) => {
  /**
   * 🔴 REGRESSION PIN FOR WHAT THIS PAGE USED TO CLAIM. The old table listed a
   * flat per-SITE fee that FELL with each band ($2,800 → $2,200 → $1,800 →
   * $1,500 → $1,200), so a customer reading it could correctly conclude that
   * growing past 10 MW reduced their bill. The backend agreed with the page,
   * which is exactly why nobody caught it.
   *
   * A marginal table cannot express that, so this asserts the shape: rates
   * decline (the volume discount is real) but they are per-MW, not per-site.
   */
  await page.goto('/pricing');

  // The old flat per-site fees must not reappear as band labels.
  const table = page.locator('[data-testid="solar-tier-table"]');
  await expect(table).toBeVisible();
  const tableText = (await table.textContent()) ?? '';
  expect(tableText).not.toMatch(/Under 10 MW/);
  expect(tableText).not.toMatch(/250 MW and up/);

  // ⚠️ READ THE DOM, NOT THE RAW HTML. The first version of this test regexed
  // `response.text()` and failed: Next's App Router embeds the RSC payload in
  // the document, so every rate string appears TWICE and the parsed sequence
  // was [160,100,70,45,30,160,...] — not declining, for a reason that had
  // nothing to do with pricing. Scoping to the rendered table also tests what
  // a customer actually sees.
  const cells = await table.locator('tbody tr td:nth-child(2)').allTextContents();
  const bandRates = cells.map((t) => Number(t.replace(/[^0-9]/g, '')));

  expect(bandRates.length).toBeGreaterThanOrEqual(5);
  // Since 2026-10-19 the marginal column is allowed ONE deliberate step up: the
  // above-250 band is held at the screening rate ($60) so a census is never
  // cheaper than a screening scan. What a customer must still see fall is the
  // ALL-IN $/MW. Rebuild it from the rendered marginal rates exactly as the
  // engine does (mobilization $1,200, floor $2,800, band edges 10/50/100/250,
  // the open band evaluated at 1,000 MW) and assert that declines.
  const edges = [10, 50, 100, 250, 1000];
  let cumulative = 1200;
  let lower = 0;
  const allInPerMw: number[] = [];
  edges.forEach((edge, i) => {
    cumulative += (edge - lower) * (bandRates[i] ?? 0);
    lower = edge;
    allInPerMw.push(Math.max(2800, cumulative) / edge);
  });
  const declining = allInPerMw.slice(1).every((r, i) => r <= (allInPerMw[i] ?? Infinity));
  expect(
    declining,
    `all-in $/MW at band edges: ${JSON.stringify(allInPerMw)} from marginal rates ${JSON.stringify(bandRates)}`,
  ).toBe(true);
  // And the one permitted step-up is exactly the last band, at the screening rate.
  expect(bandRates.slice(1, -1).every((r, i) => r <= (bandRates[i] ?? Infinity))).toBe(true);
  expect(bandRates.at(-1)).toBe(60);
});

test('pricing page renders the thermal screening tier honestly', async ({ page }) => {
  await page.goto('/pricing');
  const card = page.locator('[data-testid="pricing-tier-screening"]');
  await expect(card).toBeVisible();
  const text = (await card.textContent()) ?? '';
  expect(text).toMatch(/\$60 \/ MW per scan/);
  expect(text).toMatch(/MW actually flown/);
  expect(text).toMatch(/rated capacity of the panels/);  // the unit is defined on the card, in plain words
  expect(text).toMatch(/minimum \$2,800 per scan/);
  expect(text).toMatch(/no platform fee/);
  expect(text).toMatch(/triage list, not a census/);
  expect(text).toMatch(/what was not screened/);
  // Claims the product cannot honour must not appear on its card.
  for (const banned of [/every module/i, /\bcomplete\b/i, /full inspection of/i, /module count/i, /per-module position/i, /replace module/i, /bypass.diode/i, /recovered/i]) {
    expect(text, `banned claim ${banned} on the screening card`).not.toMatch(banned);
  }
  // Worked example matches the engine: 100 MW × $60 = $6,000; a 3 MW block hits the floor.
  expect(text).toMatch(/100 MW scan is \$6,000/);
});

test('pricing page renders substation tier with $2,400/yr + $3,500/inspection', async ({
  page,
}) => {
  const response = await page.goto('/pricing', { waitUntil: 'commit' });
  const html = await response?.text();
  expect(html).toMatch(/\$2,400 \/ year platform fee/);
  expect(html).toMatch(/\$3,500 \/ substation flown/);
  // Substation tier explicitly carries NERC CIP language (Move #1 D3
  // posture extended into pricing surface).
  expect(html).toMatch(/NERC CIP/i);
});

test('pricing page renders the free-first-inspection card', async ({
  page,
}) => {
  const response = await page.goto('/pricing', { waitUntil: 'commit' });
  const html = await response?.text();
  expect(html).toMatch(/Free first inspection/i);
  expect(html).toMatch(/Try Terranova on us/i);
  // CTA points at /help until PR β ships the intake form.
  expect(html).toMatch(/href="\/help"/);
});

test('pricing page is reachable from the landing page', async ({ page }) => {
  const response = await page.goto('/', { waitUntil: 'commit' });
  const html = await response?.text();
  // Both header nav + hero CTA + footer should expose /pricing.
  expect(html).toMatch(/href="\/pricing"/);
  // Match the "See pricing" CTA text specifically (the hero CTA).
  expect(html).toMatch(/See pricing/i);
});

test('pricing page carries common-questions FAQ', async ({ page }) => {
  const response = await page.goto('/pricing', { waitUntil: 'commit' });
  const html = await response?.text();
  // FAQ exists + answers the load-bearing questions the customer
  // probably has: what's included, who flies, can I change mid-year,
  // multi-year contract gate.
  expect(html).toMatch(/Common questions/i);
  expect(html).toMatch(/Who runs the inspection\?/i);
  expect(html).toMatch(/multi-year contract/i);
});
