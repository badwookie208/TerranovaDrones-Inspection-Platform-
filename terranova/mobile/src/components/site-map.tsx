import Mapbox, { Camera, MapView } from '@rnmapbox/maps';
import { StyleSheet, Text, View } from 'react-native';

/** Satellite base map centered on a site's centroid (M4 β.1). This is the bare
 * map — β.2 adds severity-colored defect markers, β.3 the tap-to-detail sheet,
 * β.4 the offline tile pack. Coordinates are [longitude, latitude] in Mapbox.
 *
 * NOTE: importing @rnmapbox/maps pulls in a native module, so the app must run
 * as a custom dev build (not Expo Go) from this milestone on. The runtime map
 * needs EXPO_PUBLIC_MAPBOX_TOKEN (a public access token); the native build
 * needs the separate secret downloads token (see app.config.js / README). */

const MAPBOX_TOKEN = process.env.EXPO_PUBLIC_MAPBOX_TOKEN ?? '';
// Safe to call at module load; a missing/empty token surfaces as an unauthorized
// tile fetch at runtime rather than a crash.
void Mapbox.setAccessToken(MAPBOX_TOKEN);

interface Props {
  lat: number | null;
  lng: number | null;
}

export function SiteMap({ lat, lng }: Props) {
  if (lat == null || lng == null) {
    return (
      <View style={[styles.map, styles.fallback]}>
        <Text style={styles.fallbackText}>
          This site has no mapped location yet.
        </Text>
      </View>
    );
  }

  return (
    <MapView style={styles.map} styleURL={Mapbox.StyleURL.SatelliteStreet}>
      <Camera
        centerCoordinate={[lng, lat]}
        zoomLevel={15}
        animationMode="none"
      />
    </MapView>
  );
}

const styles = StyleSheet.create({
  map: {
    width: '100%',
    height: 260,
    borderRadius: 12,
    overflow: 'hidden',
  },
  fallback: {
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#f3f4f6',
  },
  fallbackText: {
    color: '#6b7280',
    fontSize: 13,
  },
});
