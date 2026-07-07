import Mapbox from '@rnmapbox/maps';
import { useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import type { MapDefect } from '@/lib/db/sync';
import { boundsOf, padBounds } from '@/lib/map-geo';

/** "Download for offline use" — downloads a Mapbox tile pack for the site's
 * area so the map renders with no signal (M4 β.4). One pack per site (named
 * `site-<id>`); covers the padded bounds of the centroid + defects at zoom
 * 12–17. Runs on device only (offlineManager is native). */

type PackState = 'checking' | 'idle' | 'downloading' | 'available' | 'error';

const PACK_MIN_ZOOM = 12;
const PACK_MAX_ZOOM = 17;
const PACK_MARGIN_DEG = 0.02; // ~2 km padding around the site

interface Props {
  siteId: string;
  lat: number;
  lng: number;
  defects: MapDefect[];
}

export function OfflineTileButton({ siteId, lat, lng, defects }: Props) {
  const packName = `site-${siteId}`;
  const [state, setState] = useState<PackState>('checking');
  const [pct, setPct] = useState(0);

  useEffect(() => {
    let active = true;
    Mapbox.offlineManager
      .getPack(packName)
      .then((pack) => {
        if (active) setState(pack ? 'available' : 'idle');
      })
      .catch(() => {
        if (active) setState('idle');
      });
    return () => {
      active = false;
    };
  }, [packName]);

  const download = async () => {
    setState('downloading');
    setPct(0);
    const b = padBounds(boundsOf([{ lat, lng }, ...defects]), PACK_MARGIN_DEG);
    try {
      await Mapbox.offlineManager.createPack(
        {
          name: packName,
          styleURL: Mapbox.StyleURL.SatelliteStreet,
          bounds: [b.ne, b.sw],
          minZoom: PACK_MIN_ZOOM,
          maxZoom: PACK_MAX_ZOOM,
        },
        (_pack, status) => {
          setPct(Math.round(status.percentage));
          if (status.percentage >= 100) setState('available');
        },
        () => setState('error'),
      );
    } catch {
      setState('error');
    }
  };

  const remove = async () => {
    try {
      await Mapbox.offlineManager.deletePack(packName);
    } catch {
      // Treat a failed delete as removed — the UI resets either way.
    }
    setPct(0);
    setState('idle');
  };

  if (state === 'checking') return null;

  return (
    <View style={styles.row}>
      {state === 'available' ? (
        <>
          <Text style={styles.available}>✓ Available offline</Text>
          <Pressable onPress={remove} hitSlop={8}>
            <Text style={styles.remove}>Remove</Text>
          </Pressable>
        </>
      ) : state === 'downloading' ? (
        <View style={styles.downloading}>
          <ActivityIndicator size="small" />
          <Text style={styles.muted}>Downloading map… {pct}%</Text>
        </View>
      ) : (
        <Pressable style={styles.button} onPress={download}>
          <Text style={styles.buttonText}>
            {state === 'error'
              ? 'Retry offline download'
              : 'Download for offline use'}
          </Text>
        </Pressable>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
  },
  button: {
    backgroundColor: '#1e3a5f',
    borderRadius: 8,
    paddingVertical: 10,
    paddingHorizontal: 14,
    alignItems: 'center',
  },
  buttonText: { color: '#ffffff', fontWeight: '600', fontSize: 14 },
  downloading: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  muted: { color: '#6b7280', fontSize: 13 },
  available: { color: '#15803d', fontSize: 14, fontWeight: '600' },
  remove: { color: '#b45309', fontSize: 13 },
});
