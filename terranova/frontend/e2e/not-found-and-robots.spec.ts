import { test, expect } from '@playwright/test';

/**
 * Frontend professionalism polish (customer-onboarding-newcomer-
 * assessment-2026-06-28 S3.1 + S3.2 + S3.3):
 * - favicon.ico is served (no longer 404)
 * - robots.txt is served + disallows everything (no public landing page
 *   yet; flip when PR 1 lands)
 * - 404 page is the custom Terranova chrome, not Next.js's bare default
 *
 * These tests don't need auth; they hit static + framework-handled
 * routes that work the same way for signed-in + signed-out visitors.
 */

test('favicon.ico is served from /public', async ({ page }) => {
  const response = await page.goto('/favicon.ico');
  expect(response?.status()).toBe(200);
  // Should be a real binary, not the SPA shell's HTML 404 fallback.
  const headers = response?.headers() ?? {};
  expect(headers['content-type']).toMatch(/image\/(x-icon|vnd\.microsoft\.icon)/);
});

test('robots.txt allows landing + disallows auth-gated routes', async ({ page }) => {
  const response = await page.goto('/robots.txt');
  expect(response?.status()).toBe(200);
  const body = await response?.text();
  expect(body).toMatch(/User-Agent:\s*\*/i);
  // Landing page at / is now public + indexable.
  expect(body).toMatch(/Allow:\s*\//i);
  // Auth-gated routes are Disallowed individually so route names don't
  // leak via crawled robots.txt + no value indexing auth-required pages.
  expect(body).toMatch(/Disallow:\s*\/dashboard/i);
  expect(body).toMatch(/Disallow:\s*\/sign-in/i);
});

test('unknown URL renders the custom Terranova 404 page', async ({ page }) => {
  // Use a path that's structurally invalid (no matching route + no
  // dynamic segment that would match). signal: status 404 + our
  // testid + the friendly Terranova chrome.
  const response = await page.goto('/this-path-does-not-exist-abc123');
  expect(response?.status()).toBe(404);
  await expect(page.getByTestId('terranova-404')).toBeVisible({ timeout: 10_000 });
  await expect(page.getByTestId('terranova-404')).toContainText('Page not found');
  // CTA buttons resolve to real routes.
  await expect(page.getByRole('link', { name: /Go to your dashboard/i })).toHaveAttribute(
    'href',
    '/dashboard',
  );
  await expect(page.getByRole('link', { name: /Get help/i })).toHaveAttribute(
    'href',
    '/help',
  );
});

test('Next.js default 404 markup is not rendered', async ({ page }) => {
  // Regression guard: if the not-found.tsx component is accidentally
  // deleted, Next.js falls back to its bare default which uses an
  // `.next-error-h1` class. Pin against that markup.
  const response = await page.goto('/another-nonexistent-route');
  expect(response?.status()).toBe(404);
  await expect(page.locator('.next-error-h1')).toHaveCount(0);
});
