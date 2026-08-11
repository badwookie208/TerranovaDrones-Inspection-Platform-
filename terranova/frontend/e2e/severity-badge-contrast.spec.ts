import { test, expect } from '@playwright/test';

import { installApiMocks, TEST_SITE_ID } from './fixtures/api-mocks';
import { signInAsDevUser } from './fixtures/auth';

/**
 * 🔴 THE SEVERITY BADGE USED `text-white` AT EVERY LEVEL, AND THREE OF FIVE
 * FAILED WCAG AA at its 12px bold size (needs 4.5:1):
 *
 *   1 Info     #6b7280  white 4.85  ok
 *   2 Low      #82cb15  white 2.00  FAIL
 *   3 Medium   #f59f0a  white 2.14  FAIL
 *   4 High     #ea640b  white 3.32  FAIL
 *   5 Critical #dc2828  white 4.80  ok
 *
 * ⚠️ The two that PASSED are the extremes, so eyeballing Info and Critical
 * showed nothing wrong. Low and Medium were white-on-lime and white-on-amber.
 *
 * ⭐ Severity is the primary signal in this product, and the badge's LABEL
 * ("3 · Medium") is what keeps it from being colour-only. An unreadable label
 * removes the encoding and its accessibility mitigation in one move.
 *
 * This reads the COMPUTED styles the browser actually applied, so it covers the
 * Tailwind token resolution too — not just the class names in the source.
 */

// WCAG 2.1 AA for text under 18pt / 14pt-bold. The badge is 12px bold.
const AA_NORMAL_TEXT = 4.5;

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('every severity badge on screen meets WCAG AA', async ({ page }) => {
  // One defect per severity level, so all five badges render.
  await installApiMocks(page, {
    defects: [1, 2, 3, 4, 5].map((severity, i) => ({
      id: `00000000-0000-0000-0000-00000000f00${i}`,
      lng: 100 + i * 0.001,
      lat: 100 + i * 0.001,
      severity,
    })),
  });

  await page.goto(`/sites/${TEST_SITE_ID}`);
  await expect(page.getByTestId('defect-rail-count')).toContainText('5', {
    timeout: 15_000,
  });

  const results = await page.evaluate((): Array<{
    text: string;
    fg: string;
    bg: string;
    ratio: number;
  }> => {
    const parse = (value: string): [number, number, number] => {
      const m = value.match(/rgba?\(([^)]+)\)/);
      if (!m) return [0, 0, 0];
      const parts = m[1]!.split(',').map((p) => parseFloat(p.trim()));
      return [parts[0] ?? 0, parts[1] ?? 0, parts[2] ?? 0];
    };
    const luminance = ([r, g, b]: [number, number, number]) => {
      const lin = (c: number) => {
        const s = c / 255;
        return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
      };
      return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
    };

    // Badges are the only elements whose text matches "N · Label".
    const badges = Array.from(document.querySelectorAll('span')).filter((el) =>
      /^\d\s·\s\w/.test((el.textContent ?? '').trim()),
    );

    return badges.map((el) => {
      const style = getComputedStyle(el);
      const fg = parse(style.color);
      const bg = parse(style.backgroundColor);
      const lf = luminance(fg);
      const lb = luminance(bg);
      const ratio = (Math.max(lf, lb) + 0.05) / (Math.min(lf, lb) + 0.05);
      return {
        text: (el.textContent ?? '').trim(),
        fg: style.color,
        bg: style.backgroundColor,
        ratio: Math.round(ratio * 100) / 100,
      };
    });
  });

  // ⚠️ The test is worthless if it found nothing to measure — and the count is
  // NOT five. The severity legend renders all five levels on its own, on top of
  // whatever the rail shows, so this asserts coverage of every LEVEL rather
  // than a badge count that would break whenever the legend or the seeded
  // defects change.
  const levels = new Set(results.map((r) => r.text.charAt(0)));
  expect(
    Array.from(levels).sort(),
    'did not find a badge for every severity level',
  ).toEqual(['1', '2', '3', '4', '5']);

  const failures = results.filter((r) => r.ratio < AA_NORMAL_TEXT);
  expect(
    failures,
    `badges below ${AA_NORMAL_TEXT}:1 — ` +
      failures.map((f) => `"${f.text}" ${f.fg} on ${f.bg} = ${f.ratio}:1`).join('; '),
  ).toEqual([]);
});

test('the badge states the level in text, not colour alone', async ({ page }) => {
  // The reason the contrast above matters: the label is the non-colour
  // encoding. If it were ever reduced to a bare swatch, fixing contrast would
  // not restore accessibility.
  await installApiMocks(page, {
    defects: [{ id: '00000000-0000-0000-0000-00000000f100', lng: 100, lat: 100, severity: 3 }],
  });

  await page.goto(`/sites/${TEST_SITE_ID}`);
  await expect(page.getByTestId('defect-rail-count')).toContainText('1', {
    timeout: 15_000,
  });

  await expect(page.getByText('3 · Medium').first()).toBeVisible();
});
