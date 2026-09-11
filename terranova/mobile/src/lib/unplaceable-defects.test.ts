import type { SiteDefect } from '@/lib/db/sync';
import { defectsToGeoJSON, mappableDefects } from '@/lib/map-geo';

/**
 * A fault the phone cannot place must still reach the technician.
 *
 * 🔴 WHAT SHIPPED. `getSiteDefects` did `if (r.lat == null || r.lng == null)
 * continue;` — and that one array fed BOTH the map source and the faults
 * list. So a defect with no coordinate was invisible twice over, while the
 * header above it printed `count(*)` and reported it anyway. A technician in
 * the field read "20 defects synced" over a list they could not scroll to,
 * with nothing saying why.
 *
 * ⚠️ Not hypothetical: block 072's two dead LBDs arrive as exactly 20
 * `module_outage` findings that every one print "(unaddressed)".
 *
 * The list now carries everything and the map takes the narrower subset
 * through ONE filter, so the count that declares the shortfall and the filter
 * that causes it can never disagree.
 */

function d(over: Partial<SiteDefect> = {}): SiteDefect {
  return {
    id: 'd1',
    lat: 31.9,
    lng: -102.1,
    severity: 3,
    status: 'new',
    ...over,
  };
}

describe('mappableDefects', () => {
  it('keeps a defect with real coordinates', () => {
    expect(mappableDefects([d()])).toHaveLength(1);
  });

  it('drops a defect whose coordinate is null', () => {
    expect(mappableDefects([d({ lat: null })])).toHaveLength(0);
    expect(mappableDefects([d({ lng: null })])).toHaveLength(0);
    expect(mappableDefects([d({ lat: null, lng: null })])).toHaveLength(0);
  });

  it('drops a defect whose coordinate is NaN or Infinity', () => {
    // A coordinate that arrived as a number but is not one. `d.lat != null`
    // would keep these and MapLibre would drop them without a word.
    expect(mappableDefects([d({ lat: NaN })])).toHaveLength(0);
    expect(mappableDefects([d({ lng: Infinity })])).toHaveLength(0);
  });

  it('keeps a genuine 0,0 — it is a location, not a missing one', () => {
    expect(mappableDefects([d({ lat: 0, lng: 0 })])).toHaveLength(1);
  });

  it('⛔ THE CONTROL: an all-placeable list loses nothing', () => {
    // Without this, every assertion above would pass on a filter that
    // returns the empty array unconditionally.
    const all = [d({ id: 'a' }), d({ id: 'b' }), d({ id: 'c' })];
    expect(mappableDefects(all).map((x) => x.id)).toEqual(['a', 'b', 'c']);
  });

  it('the shortfall the screen prints equals what the filter removed', () => {
    const list = [d({ id: 'a' }), d({ id: 'b', lat: null }), d({ id: 'c' })];
    const placeable = mappableDefects(list);
    expect(list.length - placeable.length).toBe(1);
    // ⭐ And the LIST still carries the un-placeable one — that is the whole
    // point. It is off the map, not out of the app.
    expect(list.map((x) => x.id)).toContain('b');
  });
});

describe('defectsToGeoJSON', () => {
  it('refuses an un-placeable defect instead of emitting [null, null]', () => {
    // ⛔ MapLibre drops a null coordinate silently, so the pin count would
    // disagree with whatever the screen said — the same silence, one layer
    // down. Callers must filter first; this is the assertion that they did.
    expect(() =>
      defectsToGeoJSON([d({ lat: null }) as never]),
    ).toThrow(/no usable coordinate/);
    expect(() => defectsToGeoJSON([d({ lng: NaN }) as never])).toThrow(
      /no usable coordinate/,
    );
  });

  it('builds normally for placeable defects, lng first', () => {
    const fc = defectsToGeoJSON(mappableDefects([d({ lat: 31.9, lng: -102.1 })]));
    expect(fc.features).toHaveLength(1);
    const geom = fc.features[0].geometry as GeoJSON.Point;
    // Mapbox order is [lng, lat] — easy to get backwards, so pin it.
    expect(geom.coordinates).toEqual([-102.1, 31.9]);
  });

  it('the output of mappableDefects is always accepted', () => {
    // The two functions are a pair: whatever survives the filter must satisfy
    // the assertion. If they ever drift, this fails rather than the field.
    const mixed = [d({ id: 'a' }), d({ id: 'b', lat: null }), d({ id: 'c', lng: NaN })];
    expect(() => defectsToGeoJSON(mappableDefects(mixed))).not.toThrow();
    expect(defectsToGeoJSON(mappableDefects(mixed)).features).toHaveLength(1);
  });
});
