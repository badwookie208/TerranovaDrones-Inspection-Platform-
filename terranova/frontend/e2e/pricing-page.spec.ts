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
 * - D2: Solar $4/MW/yr + $1,500/inspection; Substation $2,400/yr +
 *   $3,500/inspection. Starting defaults; easy to iterate via follow-up.
 * - D4: Public /pricing route, linked from landing CTAs + footer
 * - D5: Substation transparent like solar (consistent with the
 *   "transparency as differentiation" thesis)
 * - Free-first-inspection card included on pricing page (intake form
 *   ships in PR β)
 */

test('pricing page renders solar tier with $4/MW/yr + $1,500/inspection', async ({
  page,
}) => {
  const response = await page.goto('/pricing', { waitUntil: 'commit' });
  expect(response?.status()).toBe(200);
  const html = await response?.text();
  expect(html).toMatch(/\$4 \/ MW \/ year/);
  expect(html).toMatch(/\$1,500 \/ inspection/);
  // Concrete example so the customer can self-estimate without a
  // calculator widget (deferred to a follow-up if metrics show demand).
  expect(html).toMatch(/50 MW portfolio · 2 flights \/ year/);
  expect(html).toMatch(/\$3,200 \/ year/);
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
