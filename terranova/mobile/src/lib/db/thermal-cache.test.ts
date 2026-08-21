import {
  cacheFileName,
  needsThermalDownload,
  stripLocalCacheColumns,
  thermalCacheDir,
  type ThermalCacheRow,
} from './thermal-cache';

const row = (o: Partial<ThermalCacheRow> = {}): ThermalCacheRow => ({
  id: 'd1',
  thermalImageUrl: 'https://s3/x/t.png?X-Amz-Signature=abc',
  thermalImageLocalUri: null,
  thermalImageCachedFor: null,
  updatedAt: '2026-08-21T10:00:00Z',
  ...o,
});

describe('needsThermalDownload', () => {
  it('skips a defect with no image at all', () => {
    expect(needsThermalDownload(row({ thermalImageUrl: null }))).toBe(false);
  });

  it('downloads when nothing is cached yet', () => {
    expect(needsThermalDownload(row())).toBe(true);
  });

  it('does NOT re-download when the cache matches the defect revision', () => {
    // 🔴 The whole point. A presigned URL is a different string on every sync
    // (new signature, same object). Keying on the URL would make this case
    // re-download every image on every sync, forever.
    expect(
      needsThermalDownload(
        row({
          thermalImageUrl: 'https://s3/x/t.png?X-Amz-Signature=TOTALLY-DIFFERENT',
          thermalImageLocalUri: 'file:///doc/thermal-cache/d1.png',
          thermalImageCachedFor: '2026-08-21T10:00:00Z',
        }),
      ),
    ).toBe(false);
  });

  it('re-downloads when the defect changed after it was cached', () => {
    expect(
      needsThermalDownload(
        row({
          thermalImageLocalUri: 'file:///doc/thermal-cache/d1.png',
          thermalImageCachedFor: '2026-08-20T09:00:00Z',
          updatedAt: '2026-08-21T10:00:00Z',
        }),
      ),
    ).toBe(true);
  });
});

describe('cacheFileName', () => {
  it('strips the presigned query before sniffing the extension', () => {
    // Naive sniffing yields 'd1.png?X-Amz-Algorithm=AWS4-HMAC-SHA256'.
    expect(
      cacheFileName('d1', 'https://s3/x/t.png?X-Amz-Algorithm=AWS4-HMAC-SHA256&sig=1'),
    ).toBe('d1.png');
  });

  it('strips a fragment too', () => {
    expect(cacheFileName('d1', 'https://s3/x/t.jpg#frag')).toBe('d1.jpg');
  });

  it('falls back to .img when the path has no usable extension', () => {
    expect(cacheFileName('d1', 'https://s3/x/objectkey')).toBe('d1.img');
    expect(cacheFileName('d1', 'https://s3/x/t.averylongextension')).toBe('d1.img');
  });

  it('names the file after the defect, not the object', () => {
    // Two defects can point at the same object key; one file each.
    expect(cacheFileName('d2', 'https://s3/x/t.png?s=1')).toBe('d2.png');
  });
});

describe('thermalCacheDir', () => {
  it('sits under the document directory', () => {
    expect(thermalCacheDir('file:///doc/')).toBe('file:///doc/thermal-cache/');
  });

  it('tolerates a null document directory rather than writing "null/"', () => {
    expect(thermalCacheDir(null)).toBe('thermal-cache/');
  });
});

describe('stripLocalCacheColumns', () => {
  const serverRow = {
    inspectionId: 'i1',
    severity: 3,
    thermalImageUrl: 'https://s3/x/t.png?sig=new',
    thermalImageLocalUri: null,
    thermalImageCachedFor: null,
    updatedAt: '2026-08-21T10:00:00Z',
  };

  it('removes both device-owned columns from an upsert SET', () => {
    // Without this, every sync writes null over a good cached path.
    const set = stripLocalCacheColumns(serverRow);
    expect('thermalImageLocalUri' in set).toBe(false);
    expect('thermalImageCachedFor' in set).toBe(false);
  });

  it('keeps every server-owned column', () => {
    const set = stripLocalCacheColumns(serverRow);
    expect(set).toEqual({
      inspectionId: 'i1',
      severity: 3,
      thermalImageUrl: 'https://s3/x/t.png?sig=new',
      updatedAt: '2026-08-21T10:00:00Z',
    });
  });
});
