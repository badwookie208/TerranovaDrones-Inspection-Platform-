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
 * - D2: Solar $4/MW/yr + $1,500/inspection (REVISED 2026-06-30 evening
 *   to $6/MW/yr + 5-tier size-banded per-inspection rate per the
 *   Raptor-Maps-CEO competitive review). Substation $2,400/yr +
 *   $3,500/inspection (stays flat per founder).
 * - D4: Public /pricing route, linked from landing CTAs + footer
 * - D5: Substation transparent like solar (consistent with the
 *   "transparency as differentiation" thesis)
 * - Free-first-inspection card included on pricing page (intake form
 *   ships in PR β)
 */

test('pricing page renders solar tier with $6/MW/yr + 5-tier size-banded rate', async ({
  page,
}) => {
  const response = await page.goto('/pricing', { waitUntil: 'commit' });
  expect(response?.status()).toBe(200);
  const html = await response?.text();
  expect(html).toMatch(/\$6 \/ MW \/ year/);
  // Each of the 5 size bands appears with its $/inspection rate.
  expect(html).toMatch(/Under 10 MW/);
  expect(html).toMatch(/\$2,800/);
  expect(html).toMatch(/10 [\s\S]{0,5} 50 MW/);  // en-dash or hyphen
  expect(html).toMatch(/\$2,200/);
  expect(html).toMatch(/50 [\s\S]{0,5} 100 MW/);
  expect(html).toMatch(/\$1,800/);
  expect(html).toMatch(/100 [\s\S]{0,5} 250 MW/);
  expect(html).toMatch(/\$1,500/);
  expect(html).toMatch(/250 MW and up/);
  expect(html).toMatch(/\$1,200/);
  // Concrete example so the customer can self-estimate without a
  // calculator widget (deferred to a follow-up if metrics show demand).
  expect(html).toMatch(/50 MW portfolio · 2 flights \/ year/);
  expect(html).toMatch(/\$3,900 \/ year/);  // 50×6 + 2×1800 = $3,900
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
