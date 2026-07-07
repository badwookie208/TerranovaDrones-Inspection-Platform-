import { useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  SafeAreaView,
  Text,
  View,
} from 'react-native';

import { DefectDetailSheet } from '@/components/defect-detail-sheet';
import { OfflineTileButton } from '@/components/offline-tile-button';
import { SiteMap } from '@/components/site-map';
import { getDefectDetail, queueResolve } from '@/lib/db/sync';
import { captureResolutionPhoto } from '@/lib/photo';
import { useSiteDetail } from '@/hooks/use-sites';
import { useUserLocation } from '@/hooks/use-user-location';

/** Site screen. Reads the offline mirror for this site's cached header + a
 * satellite map with severity-colored defect pins (M4) and the tech's live
 * position (M5). Tap a pin for detail + relative position, mark it resolved, or
 * add a photo — all queued offline. */
export default function SiteScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { detail, defects, syncing, error, reload } = useSiteDetail(id);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selected = selectedId ? getDefectDetail(selectedId) : null;
  const userLocation = useUserLocation(
    detail?.lat != null && detail?.lng != null,
  );

  const handleResolve = (defectId: string) => {
    // Offline-durable: queue the resolve + optimistic mirror update, re-read the
    // mirror so the pin/detail reflect it, and close the sheet. Syncs later.
    queueResolve(defectId);
    reload();
    setSelectedId(null);
  };

  const handleAddPhoto = async (defectId: string) => {
    const result = await captureResolutionPhoto(defectId);
    if (result === 'queued') {
      reload();
      Alert.alert('Photo queued', 'It will upload when you’re back online.');
    } else if (result === 'denied') {
      Alert.alert(
        'Camera permission needed',
        'Enable camera access in Settings to attach photos.',
      );
    } else if (result === 'error') {
      Alert.alert('Could not add photo', 'Please try again.');
    }
    // 'canceled' → no-op
  };

  return (
    <SafeAreaView style={{ flex: 1 }}>
      <View style={{ flex: 1, padding: 24, gap: 12 }}>
        <Text style={{ fontSize: 18, fontWeight: '700' }}>
          {detail?.name ?? 'Site'}
        </Text>

        <SiteMap
          lat={detail?.lat ?? null}
          lng={detail?.lng ?? null}
          defects={defects}
          onSelectDefect={setSelectedId}
          userLocation={userLocation}
        />

        <DefectDetailSheet
          defect={selected}
          onClose={() => setSelectedId(null)}
          onResolve={handleResolve}
          onAddPhoto={handleAddPhoto}
          userLocation={userLocation}
        />

        {detail?.lat != null && detail?.lng != null ? (
          <OfflineTileButton
            siteId={id}
            lat={detail.lat}
            lng={detail.lng}
            defects={defects}
          />
        ) : null}

        {detail ? (
          <View style={{ gap: 4 }}>
            <Text style={{ fontSize: 15 }}>
              {detail.defectCount}{' '}
              {detail.defectCount === 1 ? 'defect' : 'defects'} synced
              {detail.defectCount > 0
                ? ` · ${defects.length} on the map`
                : ''}
            </Text>
            {detail.pendingCount > 0 ? (
              <Text style={{ fontSize: 13, color: '#b45309' }}>
                {detail.pendingCount} pending upload
              </Text>
            ) : null}
          </View>
        ) : syncing ? (
          <ActivityIndicator />
        ) : (
          <Text style={{ color: '#6b7280' }}>
            {error ?? 'This site has not synced yet.'}
          </Text>
        )}

        <Text style={{ color: '#6b7280' }}>
          Pins are colored by severity (green→red) — tap one to navigate to it or
          mark it resolved, or download the area for offline use. Resolution
          photos come next (M5 β.2).
        </Text>

        {detail?.lastSyncedAt ? (
          <Text style={{ color: '#9ca3af', fontSize: 12 }}>
            Synced {new Date(detail.lastSyncedAt).toLocaleTimeString()}
          </Text>
        ) : null}
        {error ? (
          <Text style={{ color: '#b45309', fontSize: 12 }}>{error}</Text>
        ) : null}
        <Text style={{ color: '#9ca3af', fontSize: 12 }}>site {id}</Text>
      </View>
    </SafeAreaView>
  );
}
