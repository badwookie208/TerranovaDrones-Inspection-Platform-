/** Persist Mapbox viewport per site in localStorage so navigation away/back
 * returns to the same view. */

export interface MapViewState {
  center: [number, number];
  zoom: number;
  bearing?: number;
  pitch?: number;
}

const KEY = (siteId: string) => `terranova:map_state:${siteId}`;

export function loadMapState(siteId: string): MapViewState | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = localStorage.getItem(KEY(siteId));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as MapViewState;
    if (
      Array.isArray(parsed.center) &&
      parsed.center.length === 2 &&
      typeof parsed.zoom === 'number'
    ) {
      return parsed;
    }
    return null;
  } catch {
    return null;
  }
}

export function saveMapState(siteId: string, state: MapViewState): void {
  if (typeof window === 'undefined') return;
  try {
    localStorage.setItem(KEY(siteId), JSON.stringify(state));
  } catch {
    // localStorage may throw in private mode — ignore.
  }
}
