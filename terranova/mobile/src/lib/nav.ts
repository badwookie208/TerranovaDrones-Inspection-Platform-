/** Relative-position helpers for the field map (M5). Instead of handing off to
 * an external Maps app, we show the tech where they are relative to a defect:
 * straight-line distance + compass bearing. Pure + testable. */

export interface LatLng {
  lat: number;
  lng: number;
}

const R_EARTH_M = 6_371_000;
const toRad = (deg: number) => (deg * Math.PI) / 180;

/** Great-circle distance in metres between two lat/lng points (haversine). */
export function distanceMeters(a: LatLng, b: LatLng): number {
  const dLat = toRad(b.lat - a.lat);
  const dLng = toRad(b.lng - a.lng);
  const la1 = toRad(a.lat);
  const la2 = toRad(b.lat);
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(la1) * Math.cos(la2) * Math.sin(dLng / 2) ** 2;
  return 2 * R_EARTH_M * Math.asin(Math.sqrt(h));
}

const COMPASS = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'] as const;

/** 8-point compass bearing from `from` toward `to` (e.g. "NE"). */
export function bearingLabel(from: LatLng, to: LatLng): string {
  const dLng = toRad(to.lng - from.lng);
  const la1 = toRad(from.lat);
  const la2 = toRad(to.lat);
  const y = Math.sin(dLng) * Math.cos(la2);
  const x =
    Math.cos(la1) * Math.sin(la2) -
    Math.sin(la1) * Math.cos(la2) * Math.cos(dLng);
  const deg = (Math.atan2(y, x) * 180) / Math.PI;
  const idx = Math.round(((deg % 360) + 360) / 45) % 8;
  return COMPASS[idx];
}

/** Human distance: metres under 1 km, else 1-decimal km. */
export function formatDistance(meters: number): string {
  return meters < 1000
    ? `${Math.round(meters)} m`
    : `${(meters / 1000).toFixed(1)} km`;
}
