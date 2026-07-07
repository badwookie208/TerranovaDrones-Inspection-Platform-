import { useState } from 'react';
import {
  Image,
  Linking,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import type { DefectDetail } from '@/lib/db/sync';
import { directionsUrl } from '@/lib/nav';

/** Tap-to-detail sheet for a defect pin (M4 β.3 + M5 β.1). Shows the cached
 * thermal image + severity / Δtemp / recommended action / status, plus Navigate
 * (GPS hand-off) and Mark-resolved actions. Mark-resolved is offline-queued via
 * the parent (queueResolve). */

const SEVERITY_COLORS = ['#9ca3af', '#22c55e', '#84cc16', '#eab308', '#f97316', '#ef4444'];
const SEVERITY_LABELS = ['Unknown', 'Low', 'Minor', 'Moderate', 'High', 'Critical'];

function severityColor(n: number): string {
  return SEVERITY_COLORS[n] ?? SEVERITY_COLORS[0];
}
function severityLabel(n: number): string {
  return SEVERITY_LABELS[n] ?? `Severity ${n}`;
}

interface Props {
  defect: DefectDetail | null;
  onClose: () => void;
  /** Offline-queue a mark-resolved for this defect (parent calls queueResolve
   * + refreshes the mirror). */
  onResolve: (defectId: string) => void;
  /** Capture + offline-queue a resolution photo (M5 β.2). */
  onAddPhoto: (defectId: string) => void;
}

export function DefectDetailSheet({
  defect,
  onClose,
  onResolve,
  onAddPhoto,
}: Props) {
  const [imageFailed, setImageFailed] = useState(false);

  const navigate = () => {
    if (defect?.lat != null && defect.lng != null) {
      void Linking.openURL(directionsUrl(defect.lat, defect.lng));
    }
  };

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

              {defect.thermalImageUrl && !imageFailed ? (
                <Image
                  source={{ uri: defect.thermalImageUrl }}
                  style={styles.image}
                  resizeMode="cover"
                  onError={() => setImageFailed(true)}
                />
              ) : (
                <View style={[styles.image, styles.imageFallback]}>
                  <Text style={styles.muted}>
                    {defect.thermalImageUrl
                      ? 'Thermal image unavailable offline.'
                      : 'No thermal image.'}
                  </Text>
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

              <View style={styles.actions}>
                {defect.lat != null && defect.lng != null ? (
                  <Pressable
                    style={[styles.actionBtn, styles.navBtn]}
                    onPress={navigate}
                  >
                    <Text style={styles.navText}>Navigate</Text>
                  </Pressable>
                ) : null}
                {defect.status === 'resolved' ? (
                  <View style={[styles.actionBtn, styles.resolvedPill]}>
                    <Text style={styles.resolvedPillText}>✓ Resolved</Text>
                  </View>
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
  navBtn: { backgroundColor: '#1e3a5f' },
  navText: { color: '#ffffff', fontWeight: '600', fontSize: 15 },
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
