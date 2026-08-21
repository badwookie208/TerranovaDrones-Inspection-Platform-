/** What to tell the tech when a defect's thermal image will not render.
 *
 * Split out of the detail sheet because the three cases are genuinely different
 * and the old single string ('Thermal image unavailable offline.') asserted the
 * wrong one. A defect that HAS an image but was never cached is not an offline
 * problem — it is a not-yet-synced problem, and it is fixed by reconnecting and
 * syncing, which is what the tech needs to be told. */

export interface ThermalFallbackDefect {
  thermalImageUrl: string | null;
  thermalImageLocalUri: string | null;
}

export function thermalFallbackText(d: ThermalFallbackDefect): string {
  if (!d.thermalImageUrl) return 'No thermal image.';
  if (!d.thermalImageLocalUri) return 'Thermal image not downloaded — sync while online.';
  return 'Thermal image could not be displayed.';
}
