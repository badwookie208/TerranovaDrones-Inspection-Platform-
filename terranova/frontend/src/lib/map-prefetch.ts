'use client';

/**
 * Pre-fetch Mapbox satellite tiles for a site's bounding box so the field
 * tech can pan around offline.
 *
 * Strategy:
 *  1. Compute bbox from the site centroid + defect locations.
 *  2. Walk the tile grid at the given zoom range.
 *  3. Fire `fetch()` per tile URL — the service worker (public/sw.js)
 *     stashes the response into TILES_CACHE on success.
 *  4. Throttle concurrency to 6 requests at a time so we don't hammer
 *     Mapbox or saturate the device's network queue.
 *
 * Hard-capped at MAX_TILES per call so a wide-open site doesn't blow the
 * cache budget. The SW's TILES_CACHE_MAX_ENTRIES (1500) is the
 * downstream backstop.
 */

const MAX_TILES = 200;
const CONCURRENCY = 6;
const DEFAULT_MIN_ZOOM = 14;
const DEFAULT_MAX_ZOOM = 16;
const MAPBOX_STYLE = 'mapbox/satellite-streets-v12';

export interface Bbox {
  minLng: number;
  maxLng: number;
  minLat: number;
  maxLat: number;
}

export function bboxFromPoints(
  points: Array<{ lng: number; lat: number }>,
  padDeg = 0.001,
): Bbox | null {
  if (points.length === 0) return null;
  let minLng = points[0]!.lng;
  let maxLng = points[0]!.lng;
  let minLat = points[0]!.lat;
  let maxLat = points[0]!.lat;
  for (const p of points) {
    if (p.lng < minLng) minLng = p.lng;
    if (p.lng > maxLng) maxLng = p.lng;
    if (p.lat < minLat) minLat = p.lat;
    if (p.lat > maxLat) maxLat = p.lat;
  }
  return {
    minLng: minLng - padDeg,
    maxLng: maxLng + padDeg,
    minLat: minLat - padDeg,
    maxLat: maxLat + padDeg,
  };
}

function lonLat2Tile(lng: number, lat: number, zoom: number): { x: number; y: number } {
  const n = 2 ** zoom;
  const x = Math.floor(((lng + 180) / 360) * n);
  const latRad = (lat * Math.PI) / 180;
  const y = Math.floor(
    ((1 - Math.log(Math.tan(latRad) + 1 / Math.cos(latRad)) / Math.PI) / 2) * n,
  );
  return { x, y };
}

function tileUrlsForBbox(bbox: Bbox, zoom: number, token: string): string[] {
  const topLeft = lonLat2Tile(bbox.minLng, bbox.maxLat, zoom);
  const bottomRight = lonLat2Tile(bbox.maxLng, bbox.minLat, zoom);
  const urls: string[] = [];
  for (let x = topLeft.x; x <= bottomRight.x; x++) {
    for (let y = topLeft.y; y <= bottomRight.y; y++) {
      urls.push(
        `https://api.mapbox.com/styles/v1/${MAPBOX_STYLE}/tiles/256/${zoom}/${x}/${y}?access_token=${encodeURIComponent(token)}`,
      );
    }
  }
  return urls;
}

async function runWithConcurrency(
  urls: string[],
  worker: (u: string) => Promise<void>,
  concurrency: number,
): Promise<void> {
  let next = 0;
  const runners: Promise<void>[] = [];
  for (let i = 0; i < concurrency; i++) {
    runners.push(
      (async () => {
        while (next < urls.length) {
          const idx = next++;
          try {
            await worker(urls[idx]!);
          } catch {
            // swallow — tile prefetch is best-effort
          }
        }
      })(),
    );
  }
  await Promise.all(runners);
}

export interface PrefetchResult {
  attempted: number;
  succeeded: number;
  zoomsCovered: number[];
}

/** Warm the SW tile cache for the given bbox + zoom range. Best-effort. */
export async function prefetchMapboxTiles(opts: {
  bbox: Bbox;
  minZoom?: number;
  maxZoom?: number;
  signal?: AbortSignal;
}): Promise<PrefetchResult> {
  const token = process.env.NEXT_PUBLIC_MAPBOX_TOKEN;
  if (!token) return { attempted: 0, succeeded: 0, zoomsCovered: [] };

  const minZoom = opts.minZoom ?? DEFAULT_MIN_ZOOM;
  const maxZoom = opts.maxZoom ?? DEFAULT_MAX_ZOOM;
  const allUrls: string[] = [];
  const zoomsCovered: number[] = [];
  for (let z = minZoom; z <= maxZoom; z++) {
    const tiles = tileUrlsForBbox(opts.bbox, z, token);
    if (allUrls.length + tiles.length > MAX_TILES) {
      // Stop once we'd exceed the cap — favors lower zooms (wider area).
      const remaining = MAX_TILES - allUrls.length;
      if (remaining > 0) {
        allUrls.push(...tiles.slice(0, remaining));
        zoomsCovered.push(z);
      }
      break;
    }
    allUrls.push(...tiles);
    zoomsCovered.push(z);
  }

  let succeeded = 0;
  await runWithConcurrency(
    allUrls,
    async (url) => {
      const r = await fetch(url, { signal: opts.signal, mode: 'cors' });
      if (r.ok) succeeded++;
    },
    CONCURRENCY,
  );
  return { attempted: allUrls.length, succeeded, zoomsCovered };
}
