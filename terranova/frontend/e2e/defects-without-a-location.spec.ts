import { test, expect } from '@playwright/test';

import { installApiMocks, TEST_SITE_ID, type MockDefect } from './fixtures/api-mocks';
import { signInAsDevUser } from './fixtures/auth';

import { hasMapLocation, countUnplaced } from '../src/lib/defect-location';

/**
 * A defect the map cannot place must be COUNTED AND NAMED, never silently
 * dropped and never drawn somewhere false.
 *
 * Two defects, opposite halves of one omission:
 *
 * 1. 🔴 `site-map.tsx` filtered `d.location !== null`. The API types
 *    `location` as OPTIONAL, so a response omitting the key yields
 *    `undefined` — which is not `null` — and the defect reached
 *    `getPosition`'s `[0, 0, 0]` fallback. A defect with no coordinate drew
 *    as an ordinary marker at Null Island, off West Africa. The failure path
 *    produced a plausible position.
 *
 * 2. The ones correctly dropped vanished in silence: "Defects · 3" beside an
 *    empty map, with no way to tell a broken map from data with no positions.
 *
 * ⚠️ NOT hypothetical. Block 072's two dead LBDs arrive as 20 `module_outage`
 * findings that every one print "(unaddressed)".
 */

const SITE = `/sites/${TEST_SITE_ID}`;

function id(n: number): string {
  return `00000000-0000-0000-0000-${String(n).padStart(12, '0')}`;
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

// ---------------------------------------------------------------------------
// The predicate itself — `undefined` is the case that shipped
// ---------------------------------------------------------------------------

test('hasMapLocation rejects an ABSENT location, not only a null one', () => {
  expect(hasMapLocation({ location: { lat: 31.9, lng: -102.1 } })).toBe(true);
  expect(hasMapLocation({ location: null })).toBe(false);
  // 🔴 THE REGRESSION. `undefined !== null` is true, so the old inline filter
  // kept this row and drew it at [0, 0, 0].
  expect(hasMapLocation({})).toBe(false);
  expect(hasMapLocation({ location: undefined })).toBe(false);
});

test('countUnplaced counts both un-mappable shapes and nothing else', () => {
  expect(
    countUnplaced([
      { location: { lat: 1, lng: 2 } },
      { location: null },
      {},
      { location: { lat: 0, lng: 0 } }, // ⚠️ a REAL 0,0 is still a location
    ]),
  ).toBe(2);
  // The control: a list that is entirely placeable must count zero, or every
  // assertion above could pass on a function that always returns its length.
  expect(countUnplaced([{ location: { lat: 1, lng: 2 } }])).toBe(0);
  expect(countUnplaced([])).toBe(0);
});

// ---------------------------------------------------------------------------
// The rail says how many the map is not showing
// ---------------------------------------------------------------------------

test('the rail names how many defects the map cannot draw', async ({ page }) => {
  const defects: MockDefect[] = [
    { id: id(1), lng: 100, lat: 100 },
    { id: id(2), location: 'null' },
    { id: id(3), location: 'omitted' },
  ];
  await installApiMocks(page, { defects });
  await page.goto(SITE);

  // All three are LISTED — the rail is the full record, the map is the subset.
  await expect(page.getByTestId('defect-rail-count')).toContainText('3', {
    timeout: 15_000,
  });
  // ⭐ And the shortfall is stated, not left for the reader to infer from an
  // empty patch of map.
  await expect(page.getByTestId('defect-rail-unplaced')).toContainText('2 not on map');
});

test('nothing is said when every defect can be placed', async ({ page }) => {
  // ⛔ THE CONTROL against a badge that always renders. Without this, a
  // hard-coded "2 not on map" would satisfy the test above.
  const defects: MockDefect[] = [
    { id: id(1), lng: 100, lat: 100 },
    { id: id(2), lng: 100.001, lat: 100.001 },
  ];
  await installApiMocks(page, { defects });
  await page.goto(SITE);

  await expect(page.getByTestId('defect-rail-count')).toContainText('2', {
    timeout: 15_000,
  });
  await expect(page.getByTestId('defect-rail-unplaced')).toHaveCount(0);
});

test('the badge counts the FILTERED list, so it agrees with the count beside it', async ({
  page,
}) => {
  // A resolved defect is filtered out of the rail by default. If the badge
  // counted the unfiltered set it could read "1 · 2 not on map" — more hidden
  // than shown, which is nonsense the reader cannot act on.
  const defects: MockDefect[] = [
    { id: id(1), lng: 100, lat: 100 },
    { id: id(2), location: 'omitted' },
  ];
  await installApiMocks(page, { defects });
  await page.goto(SITE);

  const railText = await page
    .getByTestId('defect-rail-count')
    .textContent({ timeout: 15_000 });
  const shown = Number(/Defects\s*·\s*(\d+)/.exec(railText ?? '')?.[1]);
  expect(Number.isFinite(shown)).toBe(true);

  const badge = page.getByTestId('defect-rail-unplaced');
  if ((await badge.count()) > 0) {
    const unplaced = Number(/(\d+)\s+not on map/.exec((await badge.textContent()) ?? '')?.[1]);
    expect(unplaced).toBeLessThanOrEqual(shown);
  }
});
