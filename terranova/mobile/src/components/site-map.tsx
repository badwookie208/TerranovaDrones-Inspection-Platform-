import Mapbox, {
  Camera,
  CircleLayer,
  MapView,
  ShapeSource,
  type CircleLayerStyle,
} from '@rnmapbox/maps';
import { StyleSheet, Text, View } from 'react-native';

import type { MapDefect } from '@/lib/db/sync';
import { boundsOf, defectsToGeoJSON } from '@/lib/map-geo';
import { distanceMeters, type LatLng } from '@/lib/nav';

// Include the tech in the camera frame only when they're near the site; a tech
// driving in from far away shouldn't zoom the map out to a useless scale.
const NEAR_SITE_METERS = 5000;

/** Satellite map of a site with its geolocated defects as severity-colored pins
 * (M4 β.2). β.3 adds tap-to-detail, β.4 the offline tile pack. Coordinates are
 * [longitude, latitude] in Mapbox.
 *
 * NOTE: importing @rnmapbox/maps pulls in a native module, so the app must run
 * as a custom dev build (not Expo Go). The runtime map needs
 * EXPO_PUBLIC_MAPBOX_TOKEN; the native build needs the separate secret
 * downloads token (see README). */

const MAPBOX_TOKEN = process.env.EXPO_PUBLIC_MAPBOX_TOKEN ?? '';
void Mapbox.setAccessToken(MAPBOX_TOKEN);

// Severity 1 (low) → 5 (critical). One data-driven CircleLayer colors every pin
// from its `severity` feature property (green→red; grey = unknown).
const defectCircleStyle: CircleLayerStyle = {
  circleColor: [
    'match',
    ['get', 'severity'],
    1,
    '#22c55e',
    2,
    '#84cc16',
    3,
    '#eab308',
    4,
    '#f97316',
    5,
    '#ef4444',
    '#9ca3af',
  ],
  circleRadius: 7,
  circleStrokeWidth: 1.5,
  circleStrokeColor: '#ffffff',
  circleOpacity: 0.9,
};

// The tech's own position (M5 relative-position) — a distinct blue dot.
const userCircleStyle: CircleLayerStyle = {
  circleColor: '#2563eb',
  circleRadius: 8,
  circleStrokeWidth: 3,
  circleStrokeColor: '#ffffff',
};

interface Props {
  lat: number | null;
  lng: number | null;
  defects?: MapDefect[];
  /** Called with the tapped defect's id (M4 β.3). */
  onSelectDefect?: (defectId: string) => void;
  /** The tech's live location, shown as a blue dot (M5). */
  userLocation?: LatLng | null;
}

export function SiteMap({
  lat,
  lng,
  defects = [],
  onSelectDefect,
  userLocation,
}: Props) {
  if (lat == null || lng == null) {
    return (
      <View style={[styles.map, styles.fallback]}>
        <Text style={styles.fallbackText}>
          This site has no mapped location yet.
        </Text>
      </View>
    );
  }

  // Frame the camera to the site centroid + defects, plus the tech's own dot
  // when they're on-site — so they see themselves relative to the faults. With
  // nothing to frame, center on the centroid.
  const hasDefects = defects.length > 0;
  const nearby =
    userLocation != null &&
    distanceMeters({ lat, lng }, userLocation) <= NEAR_SITE_METERS;
  const framePoints = [
    { lat, lng },
    ...defects,
    ...(nearby && userLocation ? [userLocation] : []),
  ];
  const bounds = boundsOf(framePoints);

  return (
    <MapView style={styles.map} styleURL={Mapbox.StyleURL.SatelliteStreet}>
      {hasDefects || nearby ? (
        <Camera
          animationMode="none"
          bounds={{
            ...bounds,
            paddingTop: 48,
            paddingBottom: 48,
            paddingLeft: 48,
            paddingRight: 48,
          }}
        />
      ) : (
        <Camera
          animationMode="none"
          centerCoordinate={[lng, lat]}
          zoomLevel={15}
        />
      )}

      {hasDefects ? (
        <ShapeSource
          id="defects"
          shape={defectsToGeoJSON(defects)}
          onPress={(e) => {
            const id = e.features[0]?.id;
            if (id != null) onSelectDefect?.(String(id));
          }}
        >
          <CircleLayer id="defect-circles" style={defectCircleStyle} />
        </ShapeSource>
      ) : null}

      {userLocation ? (
        <ShapeSource
          id="me"
          shape={{
            type: 'Feature',
            properties: {},
            geometry: {
              type: 'Point',
              coordinates: [userLocation.lng, userLocation.lat],
            },
          }}
        >
          <CircleLayer id="me-circle" style={userCircleStyle} />
        </ShapeSource>
      ) : null}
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
