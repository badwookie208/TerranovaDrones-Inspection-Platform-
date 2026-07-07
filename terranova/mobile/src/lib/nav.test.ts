import { directionsUrl } from './nav';

describe('directionsUrl', () => {
  it('builds a Google Maps directions URL to the coordinates', () => {
    expect(directionsUrl(31.9, -102.1)).toBe(
      'https://www.google.com/maps/dir/?api=1&destination=31.9,-102.1',
    );
  });

  it('handles negative and zero coordinates', () => {
    expect(directionsUrl(0, 0)).toContain('destination=0,0');
    expect(directionsUrl(-33.8, 151.2)).toContain('destination=-33.8,151.2');
  });
});
