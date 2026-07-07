import { bearingLabel, distanceMeters, formatDistance } from './nav';

describe('distanceMeters', () => {
  it('is ~0 for the same point', () => {
    expect(distanceMeters({ lat: 31.9, lng: -102.1 }, { lat: 31.9, lng: -102.1 })).toBeCloseTo(0, 5);
  });

  it('matches a known ~1.11 km per 0.01° of latitude', () => {
    const d = distanceMeters({ lat: 31.9, lng: -102.1 }, { lat: 31.91, lng: -102.1 });
    expect(d).toBeGreaterThan(1050);
    expect(d).toBeLessThan(1170);
  });
});

describe('bearingLabel', () => {
  const me = { lat: 31.9, lng: -102.1 };
  it('reads N / E / S / W correctly', () => {
    expect(bearingLabel(me, { lat: 31.95, lng: -102.1 })).toBe('N');
    expect(bearingLabel(me, { lat: 31.9, lng: -102.05 })).toBe('E');
    expect(bearingLabel(me, { lat: 31.85, lng: -102.1 })).toBe('S');
    expect(bearingLabel(me, { lat: 31.9, lng: -102.15 })).toBe('W');
  });

  it('reads a NE diagonal', () => {
    expect(bearingLabel(me, { lat: 31.95, lng: -102.05 })).toBe('NE');
  });
});

describe('formatDistance', () => {
  it('uses metres under 1 km', () => {
    expect(formatDistance(118.4)).toBe('118 m');
  });
  it('uses km at/over 1 km', () => {
    expect(formatDistance(1540)).toBe('1.5 km');
  });
});
