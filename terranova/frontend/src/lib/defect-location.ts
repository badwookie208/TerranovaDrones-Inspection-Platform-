/**
 * Whether a defect can be drawn on the map, and how many cannot.
 *
 * 🔴 TWO DEFECTS LIVED HERE, and they are opposite halves of the same thing.
 *
 * 1. `site-map.tsx` plotted `defects.filter((d) => d.location !== null)`. The
 *    generated API type is `location?: GeoPoint | null` — **optional**. A
 *    response that OMITS the key yields `undefined`, which is not `null`, so
 *    the defect passed the filter and `getPosition` fell through to its
 *    `[0, 0, 0]` default: a defect with no coordinate rendered as a perfectly
 *    ordinary marker in the Gulf of Guinea. The failure path produced a
 *    plausible position.
 *
 * 2. The defects that WERE correctly dropped vanished in silence. The reader
 *    saw "Defects · 3" beside an empty map with no way to tell a broken map
 *    from data that has no positions.
 *
 * ⛔ ONE predicate, used by the map filter and by the rail's badge. When they
 * were two expressions they disagreed — the rail counted `== null` (catching
 * `undefined`) while the map kept it — so the badge could read "0 not on map"
 * while a marker sat at Null Island.
 */

/** A defect the map can place. `!= null` is deliberate: it rejects `undefined`
 *  as well as `null`. ⛔ Do not tighten to `!== null`. */
export function hasMapLocation(d: {
  location?: { lat: number; lng: number } | null;
}): boolean {
  return d.location != null;
}

/** How many of `defects` the map cannot draw.
 *
 *  ⚠️ Count over the SAME list the caller renders. Counting over an unfiltered
 *  set would let the rail say "3 · 2 not on map" while only one filtered row
 *  actually lacks a location. */
export function countUnplaced(
  defects: readonly { location?: { lat: number; lng: number } | null }[],
): number {
  return defects.reduce((n, d) => (hasMapLocation(d) ? n : n + 1), 0);
}
