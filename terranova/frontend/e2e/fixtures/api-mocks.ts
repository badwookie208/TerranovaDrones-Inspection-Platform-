import type { Page, Route } from '@playwright/test';

export const TEST_SITE_ID = '00000000-0000-0000-0000-0000000000aa';
export const TEST_ORG_ID = '00000000-0000-0000-0000-0000000000bb';
export const TEST_INSPECTION_ID = '00000000-0000-0000-0000-0000000000cc';

const NOW_ISO = new Date().toISOString();

export interface MockDefect {
  id: string;
  /** Coordinates are interpreted 1:1 against lasso pixels in TEST_MODE. */
  lng?: number;
  lat?: number;
  severity?: number;
  /**
   * Annual loss for this defect. `null` = the defect exists but nobody has
   * costed it, which is NOT the same as costing zero — the distinction the
   * `?? 0` bug erased. Omit for the default $120.
   */
  annualLossUsd?: number | null;
  /**
   * How `location` appears in the response when there is no coordinate.
   *
   * ⭐ `'omitted'` is not the same case as `'null'` and the distinction is the
   * whole point: the API schema types `location` as OPTIONAL
   * (`location?: GeoPoint | null`), and the map's old `d.location !== null`
   * filter let an omitted key through to a `[0, 0, 0]` position — a marker in
   * the Gulf of Guinea. A fixture that could only emit `null` would never have
   * reproduced it.
   */
  location?: 'null' | 'omitted';
}

export function buildSite(overrides: Partial<Record<string, unknown>> = {}) {
  return {
    id: TEST_SITE_ID,
    organization_id: TEST_ORG_ID,
    name: 'Test Solar Site',
    vertical: 'solar',
    location_text: 'Permian Basin',
    centroid: { lng: 100, lat: 100 },
    capacity_mw: 50,
    commissioned_date: '2024-01-01',
    module_count: 100_000,
    module_wp: 400,
    settings: { kwh_price_usd: 0.05, sun_hours_per_day: 5.0 },
    created_at: NOW_ISO,
    updated_at: NOW_ISO,
    ...overrides,
  };
}

/** The `location` key exactly as the API would emit it — present, explicitly
 *  `null`, or absent entirely.
 *
 *  ⛔ THROWS rather than defaulting to `null` when a caller gives neither
 *  coordinates nor a `location` mode. A silent `null` here would place every
 *  defect in a careless fixture into the un-mappable bucket, and a test
 *  asserting "N not on map" would pass without the code under test ever being
 *  right. The failure path must not produce the value that means "fine". */
function locationField(d: MockDefect): Record<string, unknown> {
  if (d.location === 'omitted') return {};
  if (d.location === 'null') return { location: null };
  if (typeof d.lng !== 'number' || typeof d.lat !== 'number') {
    throw new Error(
      `MockDefect ${d.id} has no lng/lat and no explicit \`location\` mode — ` +
        "pass coordinates, or location: 'null' | 'omitted' to say which " +
        'un-mappable case you mean.',
    );
  }
  return { location: { lng: d.lng, lat: d.lat } };
}

export function buildDefect(d: MockDefect) {
  return {
    id: d.id,
    inspection_id: TEST_INSPECTION_ID,
    asset_id: null,
    defect_type_id: '00000000-0000-0000-0000-0000000000dd',
    severity: d.severity ?? 3,
    status: 'new',
    ...locationField(d),
    delta_temp_c: 8.5,
    affected_module_count: 1,
    thermal_image_url: null,
    rgb_image_url: null,
    estimated_power_loss_kw: 0.4,
    estimated_annual_loss_usd:
      d.annualLossUsd === undefined ? 120 : d.annualLossUsd,
    confidence: 0.92,
    recommended_action: 'Test action',
    notes: null,
    correlation_notes: [],
    acknowledged_at: null,
    acknowledged_by: null,
    resolved_at: null,
    created_at: NOW_ISO,
    updated_at: NOW_ISO,
  };
}

export interface InstallMocksOpts {
  defects: MockDefect[];
  /** Override the mocked site's centroid. Lasso tests use TEST_MODE's
   * identity-mapped pixel coords (lat=100, lng=100) — field tests need
   * real-world lat/lng so the Mapbox tile-URL math doesn't NaN out. */
  centroid?: { lng: number; lat: number };
}

/** Wire backend API stubs onto the page. Call once before page.goto. */
export async function installApiMocks(page: Page, opts: InstallMocksOpts) {
  const site = buildSite(
    opts.centroid ? { centroid: opts.centroid } : {},
  );
  const defects = opts.defects.map(buildDefect);

  const handler = async (route: Route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (path === `/api/v1/sites/${TEST_SITE_ID}`) {
      return route.fulfill({ status: 200, json: site });
    }
    if (path === '/api/v1/sites') {
      return route.fulfill({
        status: 200,
        json: { items: [site], total: 1, page: 1, page_size: 50 },
      });
    }
    if (path === '/api/v1/defects') {
      // The nav polls the office review queue (field flags) from every page
      // for admin users. Nothing in these fixtures is flagged, so answer that
      // query honestly with an empty queue rather than the site's defects —
      // the frontend refuses a queue whose rows are plainly unfiltered.
      if (url.searchParams.get('pending_field_assessment') === 'true') {
        return route.fulfill({
          status: 200,
          json: { items: [], total: 0, page: 1, page_size: 1 },
        });
      }
      // Real pagination: honor `page`/`page_size` so tests that seed more
      // defects than fit in one page (>200) exercise the frontend's
      // page-walking loop (use-site-detail.ts), not just a single response.
      // Existing small-fixture tests are unaffected — with defects.length
      // <= page_size, page 1 already returns everything and the loop stops.
      const page = Number(url.searchParams.get('page') ?? '1');
      const pageSize = Number(url.searchParams.get('page_size') ?? '50');
      const start = (page - 1) * pageSize;
      const pageItems = defects.slice(start, start + pageSize);
      return route.fulfill({
        status: 200,
        json: { items: pageItems, total: defects.length, page, page_size: pageSize },
      });
    }
    if (path === '/api/v1/inspections') {
      return route.fulfill({ status: 200, json: { items: [] } });
    }
    if (path === '/api/v1/users/me') {
      return route.fulfill({
        status: 200,
        json: {
          id: '00000000-0000-0000-0000-0000000000ee',
          organization_id: TEST_ORG_ID,
          email: 'tester@terranova.local',
          full_name: 'Tester',
          role: 'admin',
          created_at: NOW_ISO,
          updated_at: NOW_ISO,
        },
      });
    }
    // Unknown — surface a 404 so the test fails loudly if it depends on it.
    return route.fulfill({
      status: 404,
      json: { detail: `unmocked: ${path}` },
    });
  };

  await page.route('**/api/v1/**', handler);
}
