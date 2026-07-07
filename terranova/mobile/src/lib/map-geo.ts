/** Pure geo helpers for the site map (M4 β.2). No native/DB imports (the only
 * import is a type, erased at runtime), so these are unit-testable on plain
 * Node. Mapbox uses [longitude, latitude] order — easy to get backwards. */

import type { MapDefect } from '@/lib/db/sync';

export interface LngLatBounds {
  ne: [number, number]; // [maxLng, maxLat]
  sw: [number, number]; // [minLng, minLat]
}

/** A defect FeatureCollection for a ShapeSource. `severity` rides along as a
 * feature property so the CircleLayer can color each pin data-driven. */
export function defectsToGeoJSON(
  defects: MapDefect[],
): GeoJSON.FeatureCollection {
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
