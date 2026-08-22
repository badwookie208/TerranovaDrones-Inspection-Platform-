import { thermalFallbackText } from './thermal-fallback';

describe('thermalFallbackText', () => {
  it('says there is no image when the defect has none', () => {
    expect(
      thermalFallbackText({ thermalImageUrl: null, thermalImageLocalUri: null }),
    ).toBe('No thermal image.');
  });

  it('does not blame being offline when the image was simply never cached', () => {
    // The old copy said 'Thermal image unavailable offline.' for this case. It
    // is not an offline problem — the fix is to sync while online, and that is
    // what the tech must be told.
    const text = thermalFallbackText({
      thermalImageUrl: 'https://s3/x/t.png?sig=1',
      thermalImageLocalUri: null,
    });
    expect(text).toContain('sync while online');
    expect(text).not.toContain('offline');
  });

  it('distinguishes a cached-but-undisplayable image', () => {
    expect(
      thermalFallbackText({
        thermalImageUrl: 'https://s3/x/t.png?sig=1',
        thermalImageLocalUri: 'file:///doc/thermal-cache/d1.png',
      }),
    ).toBe('Thermal image could not be displayed.');
  });
});
