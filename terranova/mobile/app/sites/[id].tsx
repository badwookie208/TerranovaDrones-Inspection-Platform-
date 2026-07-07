import { useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, SafeAreaView, Text, View } from 'react-native';

import { DefectDetailSheet } from '@/components/defect-detail-sheet';
import { OfflineTileButton } from '@/components/offline-tile-button';
import { SiteMap } from '@/components/site-map';
import { getDefectDetail } from '@/lib/db/sync';
import { useSiteDetail } from '@/hooks/use-sites';

/** Site screen. Reads the offline mirror for this site's cached header + a
 * satellite map with its defects as severity-colored pins (M4 β.2), syncing in
 * the background. β.3 adds tap-to-detail, β.4 the offline tile pack; M5 adds GPS
 * navigation, mark-resolved, and resolution photos. */
export default function SiteScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { detail, defects, syncing, error } = useSiteDetail(id);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selected = selectedId ? getDefectDetail(selectedId) : null;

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
        />

        <DefectDetailSheet
          defect={selected}
          onClose={() => setSelectedId(null)}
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
          Pins are colored by severity (green→red) — tap one for detail, or
          download the area for offline use. Navigate + mark-resolved come in M5.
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
