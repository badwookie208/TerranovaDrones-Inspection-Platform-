'use client';

import { useEffect, useRef, useState } from 'react';

import { LassoOverlay, pointInPolygon } from '@/components/site-detail/lasso-overlay';
import { SEVERITY_RGBA, clampSeverity } from '@/lib/severity-colors';
import { loadMapState, saveMapState } from '@/lib/map-state';
import type { DefectRead } from '@/hooks/use-site-detail';
import type { BaseLayer } from '@/components/site-detail/layer-toggles';
import { hasMapLocation } from '@/lib/defect-location';

const MAPBOX_STYLE = 'mapbox://styles/mapbox/satellite-streets-v12';

// E2E escape hatch. When set, the map mounts a stub that supports the lasso
// overlay's unproject() call with a 1:1 pixel→lat/lng identity mapping, and
// skips loading Mapbox GL entirely. This lets Playwright exercise lasso
// drawing, bulk select, and the map UI shell without WebGL / network tiles.
// Keep narrow — never gate user-visible behavior on this.
const TEST_MODE = process.env.NEXT_PUBLIC_TEST_MODE === 'true';

interface Props {
  siteId: string;
  defects: DefectRead[];
  initialCenter: [number, number];
  selectedDefectId: string | null;
  /** Multi-select set (shift-click). Defects in this set get a yellow ring. */
  selectedIds?: Set<string>;
  /**
   * Called when a defect dot is clicked.
   * `opts.multi=true` when the user shift-clicked — caller should toggle in
   * the multi-select set rather than replacing single-selection.
   */
  onSelectDefect: (id: string | null, opts?: { multi?: boolean }) => void;
  baseLayer: BaseLayer;
  thermalTileUrl: string | null;
  rgbTileUrl: string | null;
  /** When 'lasso', renders an SVG capture surface; pan + click are disabled. */
  selectionMode?: 'pan' | 'lasso';
  /** Called once the user closes a lasso polygon. Caller decides what to do
   * with the matched defect IDs (typically union them into selectedIds). */
  onLassoComplete?: (defectIds: string[]) => void;
}

export function SiteMap({
  siteId,
  defects,
  initialCenter,
  selectedDefectId,
  selectedIds,
  onSelectDefect,
  baseLayer,
  thermalTileUrl,
  rgbTileUrl,
  selectionMode = 'pan',
  onLassoComplete,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const mapRef = useRef<any>(null);
  // Tracks Mapbox initialization failure (constructor throw, dynamic-import
  // failure, or a `style.load` error event). Used to surface a customer-facing
  // fallback in addition to the existing token-missing fallback. Resolved
  // 2026-06-15 frontend-rendered polish cycle — pre-polish, a token-present
  // but Mapbox-init-fails state left the canvas blank with no UI signal.
  const [mapboxInitError, setMapboxInitError] = useState<string | null>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const overlayRef = useRef<any>(null);
  // Cache the latest props so the persistent click handler doesn't go stale.
  const defectsRef = useRef(defects);
  const selectedRef = useRef(selectedDefectId);
  const selectedIdsRef = useRef<Set<string>>(selectedIds ?? new Set());
  const onSelectRef = useRef(onSelectDefect);
  useEffect(() => {
    defectsRef.current = defects;
  }, [defects]);
  useEffect(() => {
    selectedRef.current = selectedDefectId;
  }, [selectedDefectId]);
  useEffect(() => {
    selectedIdsRef.current = selectedIds ?? new Set();
  }, [selectedIds]);
  useEffect(() => {
    onSelectRef.current = onSelectDefect;
  }, [onSelectDefect]);

  // Mount map once
  useEffect(() => {
    if (!containerRef.current) return;
    if (mapRef.current) return;

    if (TEST_MODE) {
      // Identity-mapped stub — lng = x, lat = y. Lets Playwright set up
      // defects at known coordinates and draw matching lasso pixel rects.
      // Cast through `unknown` so we don't pull in mapbox's full Map type
      // for a 2-method stub.
      mapRef.current = {
        unproject: ([x, y]: [number, number]) => ({ lng: x, lat: y }),
        remove: () => {},
      } as unknown as import('mapbox-gl').Map;
      return;
    }

    let cancelled = false;

    (async () => {
      const token = process.env.NEXT_PUBLIC_MAPBOX_TOKEN;
      if (!token) {
        console.warn(
          '[SiteMap] NEXT_PUBLIC_MAPBOX_TOKEN is missing; map will not load.',
        );
        return;
      }
      // Surface init failures (dynamic-import network error, GL context
      // unavailable, Mapbox constructor throw, style.load failure) so the
      // component can render a customer-facing fallback instead of leaving
      // the canvas blank. Resolved 2026-06-15 frontend-rendered polish cycle.
      let mapboxgl: typeof import('mapbox-gl').default;
      let MapboxOverlay: typeof import('@deck.gl/mapbox').MapboxOverlay;
      let ScatterplotLayer: typeof import('@deck.gl/layers').ScatterplotLayer;
      try {
        mapboxgl = (await import('mapbox-gl')).default;
        ({ MapboxOverlay } = await import('@deck.gl/mapbox'));
        ({ ScatterplotLayer } = await import('@deck.gl/layers'));
      } catch (err) {
        if (!cancelled) {
          setMapboxInitError(
            err instanceof Error ? err.message : 'unknown init error',
          );
        }
        return;
      }
      if (cancelled || !containerRef.current) return;

      mapboxgl.accessToken = token;

      const saved = loadMapState(siteId);
      let map: import('mapbox-gl').Map;
      try {
        map = new mapboxgl.Map({
          container: containerRef.current,
          style: MAPBOX_STYLE,
          center: saved?.center ?? initialCenter,
          zoom: saved?.zoom ?? 14,
          bearing: saved?.bearing ?? 0,
          pitch: saved?.pitch ?? 0,
          attributionControl: false,
        });
      } catch (err) {
        if (!cancelled) {
          setMapboxInitError(
            err instanceof Error ? err.message : 'unknown map constructor error',
          );
        }
        return;
      }
      // Surface late init failures (style load network error, auth token
      // rejected by Mapbox tile API). Mapbox `error` events fire for many
      // non-fatal cases too; only surface the fallback if the map hasn't
      // succeeded in loading by the time the first error fires.
      let loaded = false;
      map.on('load', () => { loaded = true; });
      map.on('error', (e: { error?: { message?: string } }) => {
        if (loaded || cancelled) return;
        setMapboxInitError(
          e.error?.message ?? 'Mapbox failed to initialize',
        );
      });
      mapRef.current = map;

      map.on('moveend', () => {
        const c = map.getCenter();
        saveMapState(siteId, {
          center: [c.lng, c.lat],
          zoom: map.getZoom(),
          bearing: map.getBearing(),
          pitch: map.getPitch(),
        });
      });

      map.on('load', () => {
        const layer = new ScatterplotLayer<DefectRead>({
          id: 'defects',
          // ⛔ `hasMapLocation`, never an inline `!== null` — `location` is
          // OPTIONAL in the API type, and `undefined !== null` is true, so an
          // absent key used to reach `getPosition`'s `[0, 0, 0]` fallback and
          // draw at Null Island. See lib/defect-location.ts.
          data: defectsRef.current.filter(hasMapLocation),
          pickable: true,
          stroked: true,
          getPosition: (d) =>
            d.location ? [d.location.lng, d.location.lat, 0] : [0, 0, 0],
          getRadius: (d) =>
            d.id === selectedRef.current
              ? 8
              : selectedIdsRef.current.has(d.id)
                ? 7
                : 5,
          radiusMinPixels: 4,
          radiusMaxPixels: 14,
          getFillColor: (d) => SEVERITY_RGBA[clampSeverity(d.severity)],
          getLineColor: (d) =>
            d.id === selectedRef.current
              ? [255, 255, 255, 255]
              : selectedIdsRef.current.has(d.id)
                ? [250, 204, 21, 255] // yellow-400 — multi-select ring
                : [0, 0, 0, 80],
          getLineWidth: (d) =>
            d.id === selectedRef.current
              ? 2
              : selectedIdsRef.current.has(d.id)
                ? 2
                : 1,
          lineWidthUnits: 'pixels',
          updateTriggers: {
            getRadius: [selectedRef.current, selectedIdsRef.current],
            getLineColor: [selectedRef.current, selectedIdsRef.current],
            getLineWidth: [selectedRef.current, selectedIdsRef.current],
          },
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          onClick: ({ object }, evt: any) => {
            if (!object) return;
            const multi = !!evt?.srcEvent?.shiftKey;
            onSelectRef.current(object.id, { multi });
          },
        });

        const overlay = new MapboxOverlay({ layers: [layer] });
        overlayRef.current = overlay;
        map.addControl(overlay);
      });
    })();

    return () => {
      cancelled = true;
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
        overlayRef.current = null;
      }
    };
    // siteId is the only key — re-mount the map only when the site changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [siteId]);

  // Update the scatter layer when defects or selection change
  useEffect(() => {
    if (TEST_MODE) return;
    (async () => {
      if (!overlayRef.current) return;
      const { ScatterplotLayer } = await import('@deck.gl/layers');
      const multi = selectedIds ?? new Set<string>();
      const layer = new ScatterplotLayer<DefectRead>({
        id: 'defects',
        // ⛔ Same predicate as the load-time layer above and as the rail's
        // "not on map" badge. Three inline copies is how they drift.
        data: defects.filter(hasMapLocation),
        pickable: true,
        stroked: true,
        getPosition: (d) =>
          d.location ? [d.location.lng, d.location.lat, 0] : [0, 0, 0],
        getRadius: (d) =>
          d.id === selectedDefectId ? 8 : multi.has(d.id) ? 7 : 5,
        radiusMinPixels: 4,
        radiusMaxPixels: 14,
        getFillColor: (d) => SEVERITY_RGBA[clampSeverity(d.severity)],
        getLineColor: (d) =>
          d.id === selectedDefectId
            ? [255, 255, 255, 255]
            : multi.has(d.id)
              ? [250, 204, 21, 255]
              : [0, 0, 0, 80],
        getLineWidth: (d) =>
          d.id === selectedDefectId ? 2 : multi.has(d.id) ? 2 : 1,
        lineWidthUnits: 'pixels',
        updateTriggers: {
          getRadius: [selectedDefectId, multi],
          getLineColor: [selectedDefectId, multi],
          getLineWidth: [selectedDefectId, multi],
        },
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        onClick: ({ object }, evt: any) => {
          if (!object) return;
          const isMulti = !!evt?.srcEvent?.shiftKey;
          onSelectDefect(object.id, { multi: isMulti });
        },
      });
      overlayRef.current.setProps({ layers: [layer] });
    })();
  }, [defects, selectedDefectId, selectedIds, onSelectDefect]);

  // Swap base raster layers (thermal / RGB) when toggled.
  useEffect(() => {
    if (TEST_MODE) return;
    if (!mapRef.current) return;
    const map = mapRef.current;
    if (!map.isStyleLoaded()) {
      map.once('styledata', () => applyBaseLayer());
      return;
    }
    applyBaseLayer();

    function applyBaseLayer() {
      ['thermal-ortho', 'rgb-ortho'].forEach((id) => {
        if (map.getLayer(id)) map.removeLayer(id);
        if (map.getSource(id)) map.removeSource(id);
      });
      if (baseLayer === 'thermal' && thermalTileUrl) {
        map.addSource('thermal-ortho', {
          type: 'raster',
          tiles: [thermalTileUrl],
          tileSize: 256,
        });
        map.addLayer({ id: 'thermal-ortho', type: 'raster', source: 'thermal-ortho' });
      } else if (baseLayer === 'rgb' && rgbTileUrl) {
        map.addSource('rgb-ortho', {
          type: 'raster',
          tiles: [rgbTileUrl],
          tileSize: 256,
        });
        map.addLayer({ id: 'rgb-ortho', type: 'raster', source: 'rgb-ortho' });
      }
    }
  }, [baseLayer, thermalTileUrl, rgbTileUrl]);

  const handleLasso = (polygon: Array<[number, number]>) => {
    if (!onLassoComplete) return;
    const matched: string[] = [];
    for (const d of defectsRef.current) {
      if (!d.location) continue;
      if (pointInPolygon(d.location, polygon)) matched.push(d.id);
    }
    onLassoComplete(matched);
  };

  return (
    <div className="relative h-full w-full">
      <div ref={containerRef} className="absolute inset-0" />
      <LassoOverlay
        active={selectionMode === 'lasso'}
        getLngLat={(x, y) => {
          const map = mapRef.current;
          if (!map) return null;
          const ll = map.unproject([x, y]);
          return { lng: ll.lng, lat: ll.lat };
        }}
        onComplete={handleLasso}
      />
      {!process.env.NEXT_PUBLIC_MAPBOX_TOKEN ? (
        <MapFallback reason="missing-token" />
      ) : mapboxInitError ? (
        <MapFallback reason="init-failed" detail={mapboxInitError} />
      ) : null}
    </div>
  );
}

/**
 * Overlay shown when the Mapbox canvas can't render. Two reasons:
 * - "missing-token" — `NEXT_PUBLIC_MAPBOX_TOKEN` is unset. Dev path
 *   surfaces the env-var name; prod path tells the customer to
 *   contact their inspection coordinator.
 * - "init-failed" — dynamic-import network error, GL context
 *   unavailable, constructor throw, or a pre-`load` `error` event from
 *   Mapbox. Dev path includes the underlying error message; prod path
 *   stays customer-facing.
 *
 * Pre-polish (#148 era), `site-detail/<id>` could render blank with no
 * UI signal when the token was present but Mapbox failed to init —
 * a customer hitting their first site-detail page after clicking
 * through from `/sites` saw a white page. Resolved 2026-06-15 frontend
 * second-cycle polish.
 */
function MapFallback({
  reason,
  detail,
}: {
  reason: 'missing-token' | 'init-failed';
  detail?: string;
}) {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div className="absolute inset-0 flex items-center justify-center bg-muted/60 p-6 text-center text-sm text-muted-foreground">
      <div className="max-w-md space-y-2">
        <p className="font-medium">Map is unavailable.</p>
        {isDev ? (
          reason === 'missing-token' ? (
            <p className="text-xs">
              <code>NEXT_PUBLIC_MAPBOX_TOKEN</code> is missing. Set it in{' '}
              <code>terranova/frontend/.env.local</code> and reload.
            </p>
          ) : (
            <p className="text-xs">
              Mapbox failed to initialize: {detail ?? 'unknown error'}.
              Check the browser console + your token&apos;s domain restrictions.
            </p>
          )
        ) : (
          <p className="text-xs">
            We couldn&apos;t load the map for this site. Try refreshing; if it
            keeps failing, contact your inspection coordinator. The defect
            list on the right still works.
          </p>
        )}
      </div>
    </div>
  );
}
