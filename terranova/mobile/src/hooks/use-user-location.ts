import { useEffect, useState } from 'react';

import type { LatLng } from '@/lib/nav';

/** The tech's live location for the site map (M5 relative-position). Requests
 * foreground permission and watches position while `enabled`. expo-location is
 * lazy-loaded (dynamic import) so a dev build without it doesn't crash — the
 * location just stays null and the map/detail degrade gracefully. */
export function useUserLocation(enabled: boolean): LatLng | null {
  const [location, setLocation] = useState<LatLng | null>(null);

  useEffect(() => {
    if (!enabled) return;
    let active = true;
    let sub: { remove: () => void } | null = null;

    (async () => {
      try {
        const Location = await import('expo-location');
        const perm = await Location.requestForegroundPermissionsAsync();
        if (!perm.granted || !active) return;
        sub = await Location.watchPositionAsync(
          { accuracy: Location.Accuracy.Balanced, distanceInterval: 5 },
          (pos) => {
            if (active) {
              setLocation({ lat: pos.coords.latitude, lng: pos.coords.longitude });
            }
          },
        );
      } catch {
        // Location unavailable (permission denied, missing native module on an
        // out-of-date build) — leave null.
      }
    })();

    return () => {
      active = false;
      sub?.remove();
    };
  }, [enabled]);

  return location;
}
