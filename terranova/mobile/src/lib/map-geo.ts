/** Pure geo helpers for the site map (M4 β.2). No native/DB imports (the only
 * import is a type, erased at runtime), so these are unit-testable on plain
 * Node. Mapbox uses [longitude, latitude] order — easy to get backwards. */

import type { MapDefect, SiteDefect } from '@/lib/db/sync';

export interface LngLatBounds {
  ne: [number, number]; // [maxLng, maxLat]
  sw: [number, number]; // [minLng, minLat]
}

/** The subset of `defects` the map can place.
 *
 * ⛔ ONE filter, used by the map source and by the count that declares the
 * shortfall. When the filter and the count are two expressions they drift, and
 * the screen says "0 not on map" beside an empty map.
 *
 * 🔴 `getSiteDefects` used to do this skip itself, silently, on the single
 * array that fed BOTH the map and the faults list — so an un-placeable defect
 * was invisible twice while the header counted it anyway. */
export function mappableDefects(defects: SiteDefect[]): MapDefect[] {
  return defects.filter(
    (d): d is MapDefect =>
      typeof d.lat === 'number' &&
      Number.isFinite(d.lat) &&
      typeof d.lng === 'number' &&
      Number.isFinite(d.lng),
  );
}

/** A defect FeatureCollection for a ShapeSource. `severity` rides along as a
 * feature property so the CircleLayer can color each pin data-driven. */
export function defectsToGeoJSON(
  defects: MapDefect[],
): GeoJSON.FeatureCollection {
  assertPlaceable(defects);
  return {
    type: 'FeatureCollection',
    features: defects.map((d) => ({
      type: 'Feature',
      id: d.id,
      properties: { severity: d.severity, status: d.status, defectId: d.id },
      geometry: { type: 'Point', coordinates: [d.lng, d.lat] },
    })),
  };
}

/** ⛔ REFUSE a defect with no usable coordinate instead of emitting
 *  `[null, null]`, which MapLibre drops without a word — the pin count would
 *  then silently disagree with whatever the screen said. Callers must filter
 *  with `mappableDefects` first; this is the assertion that they did. */
function assertPlaceable(defects: MapDefect[]): void {
  for (const d of defects) {
    if (!Number.isFinite(d.lat) || !Number.isFinite(d.lng)) {
      throw new Error(
        `defect ${d.id} has no usable coordinate (lat=${d.lat}, lng=${d.lng}); ` +
          'filter with mappableDefects() before building the map source',
      );
    }
  }
}

/** Bounding box over lng/lat points, for framing the camera. Assumes ≥1 point;
 * a single point yields ne === sw (the caller applies padding). */
export function boundsOf(points: { lat: number; lng: number }[]): LngLatBounds {
  let minLat = Infinity;
  let maxLat = -Infinity;
  let minLng = Infinity;
  let maxLng = -Infinity;
  for (const p of points) {
    if (p.lat < minLat) minLat = p.lat;
    if (p.lat > maxLat) maxLat = p.lat;
    if (p.lng < minLng) minLng = p.lng;
    if (p.lng > maxLng) maxLng = p.lng;
  }
  return { ne: [maxLng, maxLat], sw: [minLng, minLat] };
}

const clampLat = (v: number) => Math.max(-90, Math.min(90, v));
const clampLng = (v: number) => Math.max(-180, Math.min(180, v));

/** Expand a bounds box by a degree margin on every side (clamped to valid
 * lat/lng), so an offline tile pack covers the area around a site — including
 * single-point sites where the raw box has zero size (M4 β.4). */
export function padBounds(b: LngLatBounds, marginDeg: number): LngLatBounds {
  return {
    ne: [clampLng(b.ne[0] + marginDeg), clampLat(b.ne[1] + marginDeg)],
    sw: [clampLng(b.sw[0] - marginDeg), clampLat(b.sw[1] - marginDeg)],
  };
}
