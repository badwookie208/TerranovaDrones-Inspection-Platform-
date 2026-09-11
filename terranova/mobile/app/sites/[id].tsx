import { useLocalSearchParams } from 'expo-router';
import { useMemo, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  FlatList,
  SafeAreaView,
  Text,
  View,
} from 'react-native';

import { DefectDetailSheet } from '@/components/defect-detail-sheet';
import { DefectRow } from '@/components/defect-row';
import { OfflineTileButton } from '@/components/offline-tile-button';
import { SiteMap } from '@/components/site-map';
import { getDefectDetail, queueResolve, queueUnresolve } from '@/lib/db/sync';
import { mappableDefects } from '@/lib/map-geo';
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

  // Faults list: most severe first.
  const sortedDefects = useMemo(
    () => [...defects].sort((a, b) => b.severity - a.severity),
    [defects],
  );

  // The map's subset, and the shortfall it must declare. ⛔ Both derived from
  // the SAME list the screen renders — counting over a different population is
  // how a screen ends up saying "2 not on map" beside one listed fault.
  const placeable = useMemo(() => mappableDefects(defects), [defects]);
  const unplaced = defects.length - placeable.length;

  const handleResolve = (defectId: string) => {
    // Offline-durable: queue the resolve + optimistic mirror update, re-read the
    // mirror so the pin/detail reflect it, and close the sheet. Syncs later.
    queueResolve(defectId);
    reload();
    setSelectedId(null);
  };

  const handleUnresolve = (defectId: string) => {
    // Revert an accidental resolve; keep the sheet open so the tech sees it flip.
    queueUnresolve(defectId);
    reload();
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
      <FlatList
        data={sortedDefects}
        keyExtractor={(d) => d.id}
        contentContainerStyle={{ padding: 24 }}
        renderItem={({ item }) => (
          <DefectRow
            defect={item}
            userLocation={userLocation}
            onPress={() => setSelectedId(item.id)}
          />
        )}
        ListHeaderComponent={
          <View style={{ gap: 12, marginBottom: 8 }}>
            <Text style={{ fontSize: 18, fontWeight: '700' }}>
              {detail?.name ?? 'Site'}
            </Text>

            {/*
              ⛔ The MAP gets only what it can place; the LIST below gets
              everything. They used to be the same filtered array, so a defect
              with no coordinate was invisible in both while the header went on
              counting it — see `SiteDefect` in lib/db/sync.ts.
            */}
            <SiteMap
              lat={detail?.lat ?? null}
              lng={detail?.lng ?? null}
              defects={placeable}
              onSelectDefect={setSelectedId}
              userLocation={userLocation}
            />

            {unplaced > 0 ? (
              <Text style={{ fontSize: 13, color: '#b45309' }}>
                {unplaced} {unplaced === 1 ? 'fault has' : 'faults have'} no
                location and {unplaced === 1 ? 'is' : 'are'} not on the map —
                {unplaced === 1 ? ' it is' : ' they are'} in the list below.
              </Text>
            ) : null}

            {detail?.lat != null && detail?.lng != null ? (
              <OfflineTileButton
                siteId={id}
                lat={detail.lat}
                lng={detail.lng}
                defects={placeable}
              />
            ) : null}

            {detail ? (
              <View style={{ gap: 4 }}>
                <Text style={{ fontSize: 14, color: '#6b7280' }}>
                  {detail.defectCount}{' '}
                  {detail.defectCount === 1 ? 'defect' : 'defects'} synced
                  {detail.lastSyncedAt
                    ? ` · ${new Date(detail.lastSyncedAt).toLocaleTimeString()}`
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

            <Text style={{ fontSize: 16, fontWeight: '700', marginTop: 8 }}>
              Faults ({sortedDefects.length})
            </Text>
          </View>
        }
        ListEmptyComponent={
          <Text style={{ color: '#6b7280', paddingVertical: 8 }}>
            No geolocated faults on this site yet.
          </Text>
        }
      />

      <DefectDetailSheet
        defect={selected}
        onClose={() => setSelectedId(null)}
        onResolve={handleResolve}
        onUnresolve={handleUnresolve}
        onAddPhoto={handleAddPhoto}
        userLocation={userLocation}
      />
    </SafeAreaView>
  );
}
