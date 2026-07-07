import type { MapDefect } from '@/lib/db/sync';

import { boundsOf, defectsToGeoJSON } from './map-geo';

const defect = (over: Partial<MapDefect> & { id: string }): MapDefect => ({
  lat: 31.9,
  lng: -102.1,
  severity: 3,
  status: 'new',
  ...over,
});

describe('defectsToGeoJSON', () => {
  it('builds a FeatureCollection with one point per defect', () => {
    const fc = defectsToGeoJSON([
      defect({ id: 'a' }),
      defect({ id: 'b' }),
    ]);
    expect(fc.type).toBe('FeatureCollection');
    expect(fc.features).toHaveLength(2);
  });

  it('emits coordinates in [lng, lat] order and carries severity', () => {
    const fc = defectsToGeoJSON([
      defect({ id: 'a', lat: 10, lng: 20, severity: 5 }),
    ]);
    const f = fc.features[0];
    expect(f.geometry).toEqual({ type: 'Point', coordinates: [20, 10] });
    expect(f.properties).toMatchObject({ severity: 5, defectId: 'a' });
    expect(f.id).toBe('a');
  });

  it('handles an empty list', () => {
    expect(defectsToGeoJSON([]).features).toEqual([]);
  });
});

describe('boundsOf', () => {
  it('computes ne (max lng/lat) and sw (min lng/lat)', () => {
    const b = boundsOf([
      { lat: 10, lng: -100 },
      { lat: 12, lng: -98 },
      { lat: 11, lng: -101 },
    ]);
    expect(b.ne).toEqual([-98, 12]);
    expect(b.sw).toEqual([-101, 10]);
  });

  it('yields ne === sw for a single point', () => {
    const b = boundsOf([{ lat: 31.9, lng: -102.1 }]);
    expect(b.ne).toEqual([-102.1, 31.9]);
    expect(b.sw).toEqual([-102.1, 31.9]);
  });
});
