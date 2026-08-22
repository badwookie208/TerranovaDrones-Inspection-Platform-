/** Offline cache of defect thermal images (field-usability fix, 2026-08-21).
 *
 * 🔴 Why this exists. `GET /field/sites/{id}/sync` returns
 * `DefectRead.thermal_image_url`, which the backend signs as a PRESIGNED S3 URL
 * with `SIGNED_URL_EXPIRY_SECONDS = 900`. The mirror persisted that URL and the
 * detail sheet fetched it at RENDER time — so a tech who synced in the truck and
 * drove to the array got a 403 on every thermal image fifteen minutes later, and
 * the UI blamed being offline. Genuinely offline it never worked at all, because
 * only ever a URL was stored, never the bytes.
 *
 * So the bytes are pulled during sync, while the URL is minutes old and the
 * device is by definition online, and the mirror keeps a local file path.
 *
 * 🔑 A presigned URL is a NEW STRING ON EVERY SYNC — the signature changes even
 * when the object does not. So the URL cannot be the cache key: comparing it
 * would re-download every image on every sync, forever. The key is the defect's
 * `updated_at`, which changes only when the defect actually does. */

/** Columns this module reasons about; a subset of the `defects` row. */
export interface ThermalCacheRow {
  id: string;
  thermalImageUrl: string | null;
  thermalImageLocalUri: string | null;
  /** The defect `updated_at` the cached file corresponds to. */
  thermalImageCachedFor: string | null;
  updatedAt: string;
}

/** True when the bytes for this defect must be (re-)fetched. Pure, so the
 * decision is testable without a filesystem or a network. */
export function needsThermalDownload(row: ThermalCacheRow): boolean {
  if (!row.thermalImageUrl) return false;      // nothing to fetch
  if (!row.thermalImageLocalUri) return true;  // never cached
  // Cached, but against an older revision of the defect.
  return row.thermalImageCachedFor !== row.updatedAt;
}

/** Local filename for a defect's cached image.
 *
 * The extension is taken from the URL PATH, never the whole URL: a presigned URL
 * carries `?X-Amz-Signature=...` and naive extension-sniffing would produce
 * names like `abc.png?X-Amz-Algorithm=AWS4-HMAC-SHA256`. Falls back to `.img`
 * when the path has no usable extension. */
export function cacheFileName(defectId: string, url: string): string {
  let path = url;
  const q = path.indexOf('?');
  if (q >= 0) path = path.slice(0, q);
  const h = path.indexOf('#');
  if (h >= 0) path = path.slice(0, h);
  const seg = path.slice(path.lastIndexOf('/') + 1);
  const dot = seg.lastIndexOf('.');
  const ext = dot > 0 ? seg.slice(dot + 1).toLowerCase() : '';
  const safe = /^[a-z0-9]{1,5}$/.test(ext) ? ext : 'img';
  return `${defectId}.${safe}`;
}

export const THERMAL_CACHE_DIRNAME = 'thermal-cache';

/** Absolute directory for cached images, given the app's document directory. */
export function thermalCacheDir(documentDirectory: string | null): string {
  return `${documentDirectory ?? ''}${THERMAL_CACHE_DIRNAME}/`;
}

/** Drop the columns this DEVICE owns from a server-derived row.
 *
 * 🔴 Used to build the `ON CONFLICT ... SET` clause for a defect upsert. The row
 * comes from `defectToRow`, which cannot know a local cache path and leaves both
 * cache columns null. Writing them into the SET would blank a good cached path
 * on EVERY sync — the image would be re-downloaded each time and be missing in
 * between, which is the exact failure this cache exists to remove.
 *
 * Lives here, beside the columns it protects, so the rule and its reason cannot
 * drift apart. */
export function stripLocalCacheColumns<T extends Record<string, unknown>>(
  row: T,
): Omit<T, 'thermalImageLocalUri' | 'thermalImageCachedFor'> {
  const { thermalImageLocalUri: _l, thermalImageCachedFor: _c, ...rest } = row;
  return rest;
}
