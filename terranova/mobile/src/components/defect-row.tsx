import { Pressable, StyleSheet, Text, View } from 'react-native';

import type { MapDefect } from '@/lib/db/sync';
import { distanceMeters, formatDistance, type LatLng } from '@/lib/nav';
import { severityColor, severityLabel } from '@/lib/severity';

/** One row in the site's faults list (M5). Severity dot + label, status, and
 * distance-of-you when a location is available. Tap → the detail sheet. */
export function DefectRow({
  defect,
  userLocation,
  onPress,
}: {
  defect: MapDefect;
  userLocation?: LatLng | null;
  onPress: () => void;
}) {
  const dist = userLocation
    ? formatDistance(
        distanceMeters(userLocation, { lat: defect.lat, lng: defect.lng }),
      )
    : null;
  const resolved = defect.status === 'resolved';

  return (
    <Pressable onPress={onPress} style={styles.row}>
      <View
        style={[styles.dot, { backgroundColor: severityColor(defect.severity) }]}
      />
      <View style={styles.body}>
        <Text style={styles.title}>{severityLabel(defect.severity)}</Text>
        <Text style={styles.sub}>
          {resolved ? '✓ resolved' : defect.status}
          {dist ? ` · ${dist}` : ''}
        </Text>
      </View>
      <Text style={styles.chevron}>›</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingVertical: 12,
    paddingHorizontal: 4,
    borderBottomWidth: 0.5,
    borderBottomColor: '#e5e7eb',
  },
  dot: { width: 14, height: 14, borderRadius: 7 },
  body: { flex: 1 },
  title: { fontSize: 15, fontWeight: '600', color: '#111827' },
  sub: { fontSize: 13, color: '#6b7280', marginTop: 1 },
  chevron: { fontSize: 20, color: '#9ca3af' },
});
