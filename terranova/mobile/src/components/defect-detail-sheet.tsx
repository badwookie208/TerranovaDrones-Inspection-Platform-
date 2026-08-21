import { useState } from 'react';
import {
  Image,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import type { DefectDetail } from '@/lib/db/sync';
import {
  bearingLabel,
  distanceMeters,
  formatDistance,
  type LatLng,
} from '@/lib/nav';
import { severityColor, severityLabel } from '@/lib/severity';
import { thermalFallbackText } from '@/lib/thermal-fallback';

/** Tap-to-detail sheet for a defect (M4 β.3 + M5). Shows the cached thermal
 * image + severity / Δtemp / recommended action / status, the defect's position
 * relative to the tech (distance + bearing), and Mark-resolved / Undo /
 * Add-photo — all offline-queued via the parent. */

interface Props {
  defect: DefectDetail | null;
  onClose: () => void;
  /** Offline-queue a mark-resolved for this defect (parent calls queueResolve
   * + refreshes the mirror). */
  onResolve: (defectId: string) => void;
  /** Offline-queue an un-resolve (revert to "new") — for an accidental tap. */
  onUnresolve: (defectId: string) => void;
  /** Capture + offline-queue a resolution photo (M5 β.2). */
  onAddPhoto: (defectId: string) => void;
  /** The tech's live location, for the relative-position readout (M5). */
  userLocation?: LatLng | null;
}

function relativePosition(
  defect: DefectDetail,
  userLocation: LatLng | null | undefined,
): string | null {
  if (defect.lat == null || defect.lng == null) return null;
  if (!userLocation) return 'Locating you…';
  const target = { lat: defect.lat, lng: defect.lng };
  const dist = formatDistance(distanceMeters(userLocation, target));
  return `${dist} ${bearingLabel(userLocation, target)} of you`;
}

export function DefectDetailSheet({
  defect,
  onClose,
  onResolve,
  onUnresolve,
  onAddPhoto,
  userLocation,
}: Props) {
  const [imageFailed, setImageFailed] = useState(false);
  // Prefer the on-device copy. `thermalImageUrl` is a 900-second presigned link
  // from the last sync; on site it has almost always expired, and rendering it
  // produces a 403 that the old fallback copy blamed on being offline.
  const thermalSource = defect ? defect.thermalImageLocalUri ?? defect.thermalImageUrl : null;

  return (
    <Modal
      visible={defect != null}
      transparent
      animationType="slide"
      onRequestClose={onClose}
    >
      <Pressable style={styles.backdrop} onPress={onClose}>
        {/* Stop taps on the card from closing the sheet. */}
        <Pressable style={styles.card} onPress={() => {}}>
          {defect ? (
            <ScrollView showsVerticalScrollIndicator={false}>
              <View style={styles.headerRow}>
                <View style={styles.badgeRow}>
                  <View
                    style={[
                      styles.dot,
                      { backgroundColor: severityColor(defect.severity) },
                    ]}
                  />
                  <Text style={styles.title}>
                    {severityLabel(defect.severity)}
                  </Text>
                  <Text style={styles.status}>· {defect.status}</Text>
                </View>
                <Pressable onPress={onClose} hitSlop={12}>
                  <Text style={styles.close}>Close</Text>
                </Pressable>
              </View>

              {thermalSource && !imageFailed ? (
                <Image
                  source={{ uri: thermalSource }}
                  style={styles.image}
                  resizeMode="cover"
                  onError={() => setImageFailed(true)}
                />
              ) : (
                <View style={[styles.image, styles.imageFallback]}>
                  <Text style={styles.muted}>{thermalFallbackText(defect)}</Text>
                </View>
              )}

              {defect.deltaTempC != null ? (
                <Row label="Δ Temperature" value={`${defect.deltaTempC.toFixed(1)}°C`} />
              ) : null}
              {defect.recommendedAction ? (
                <Row label="Recommended action" value={defect.recommendedAction} />
              ) : null}
              {defect.notes ? <Row label="Notes" value={defect.notes} /> : null}
              {defect.resolvedAt ? (
                <Row
                  label="Resolved"
                  value={new Date(defect.resolvedAt).toLocaleString()}
                />
              ) : null}

              {relativePosition(defect, userLocation) ? (
                <View style={styles.positionRow}>
                  <View style={styles.youDot} />
                  <Text style={styles.positionText}>
                    {relativePosition(defect, userLocation)}
                  </Text>
                </View>
              ) : null}

              <View style={styles.actions}>
                {defect.status === 'resolved' ? (
                  <Pressable
                    style={[styles.actionBtn, styles.resolvedPill]}
                    onPress={() => onUnresolve(defect.id)}
                  >
                    <Text style={styles.resolvedPillText}>✓ Resolved · Undo</Text>
                  </Pressable>
                ) : (
                  <Pressable
                    style={[styles.actionBtn, styles.resolveBtn]}
                    onPress={() => onResolve(defect.id)}
                  >
                    <Text style={styles.resolveText}>Mark resolved</Text>
                  </Pressable>
                )}
              </View>

              <Pressable
                style={styles.photoBtn}
                onPress={() => onAddPhoto(defect.id)}
              >
                <Text style={styles.photoText}>＋ Add resolution photo</Text>
              </Pressable>
            </ScrollView>
          ) : null}
        </Pressable>
      </Pressable>
    </Modal>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.row}>
      <Text style={styles.rowLabel}>{label}</Text>
      <Text style={styles.rowValue}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    justifyContent: 'flex-end',
    backgroundColor: 'rgba(0,0,0,0.4)',
  },
  card: {
    backgroundColor: '#ffffff',
    borderTopLeftRadius: 20,
    borderTopRightRadius: 20,
    padding: 20,
    maxHeight: '80%',
  },
  headerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: 12,
  },
  badgeRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  dot: { width: 12, height: 12, borderRadius: 6 },
  title: { fontSize: 18, fontWeight: '700' },
  status: { fontSize: 14, color: '#6b7280' },
  close: { color: '#1e3a5f', fontWeight: '600' },
  image: {
    width: '100%',
    height: 200,
    borderRadius: 12,
    marginBottom: 12,
    backgroundColor: '#f3f4f6',
  },
  imageFallback: { alignItems: 'center', justifyContent: 'center' },
  muted: { color: '#9ca3af', fontSize: 13 },
  row: { paddingVertical: 8, borderTopWidth: 0.5, borderTopColor: '#e5e7eb' },
  rowLabel: { fontSize: 12, color: '#6b7280', marginBottom: 2 },
  rowValue: { fontSize: 15, color: '#111827' },
  actions: { flexDirection: 'row', gap: 10, marginTop: 16, marginBottom: 8 },
  actionBtn: {
    flex: 1,
    borderRadius: 10,
    paddingVertical: 14,
    alignItems: 'center',
  },
  positionRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    marginTop: 12,
  },
  youDot: {
    width: 12,
    height: 12,
    borderRadius: 6,
    backgroundColor: '#2563eb',
    borderWidth: 2,
    borderColor: '#ffffff',
  },
  positionText: { fontSize: 15, color: '#1e3a5f', fontWeight: '600' },
  resolveBtn: { backgroundColor: '#15803d' },
  resolveText: { color: '#ffffff', fontWeight: '600', fontSize: 15 },
  resolvedPill: { backgroundColor: '#dcfce7' },
  resolvedPillText: { color: '#15803d', fontWeight: '600', fontSize: 15 },
  photoBtn: {
    marginTop: 10,
    borderRadius: 10,
    paddingVertical: 12,
    alignItems: 'center',
    borderWidth: 1,
    borderColor: '#1e3a5f',
  },
  photoText: { color: '#1e3a5f', fontWeight: '600', fontSize: 15 },
});
