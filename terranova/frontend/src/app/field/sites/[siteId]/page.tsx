'use client';

import { useParams } from 'next/navigation';
import { useEffect, useMemo, useState } from 'react';

import { FieldBottomSheet } from '@/components/field/field-bottom-sheet';
import { FieldTopBar } from '@/components/field/field-top-bar';
import { SiteMap } from '@/components/site-detail/site-map';
import { useSiteDefectsQuery, type DefectRead } from '@/hooks/use-site-detail';
import { useSiteQuery } from '@/hooks/use-sites';
import { bboxFromPoints, prefetchMapboxTiles } from '@/lib/map-prefetch';

// Stable empty-array reference — see sites/[id]/page.tsx for why a fresh
// `?? []` default breaks the downstream useMemo/useEffect dependencies.
const EMPTY_DEFECTS: DefectRead[] = [];

export default function FieldSitePage() {
  const { siteId } = useParams<{ siteId: string }>();

  const { data: site } = useSiteQuery(siteId);
  const { data: defectsPage } = useSiteDefectsQuery(siteId);
  const defects = defectsPage?.items ?? EMPTY_DEFECTS;

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selectedDefect = useMemo(
    () => defects.find((d) => d.id === selectedId) ?? null,
    [defects, selectedId],
  );

  const initialCenter = useMemo<[number, number]>(() => {
    if (site?.centroid) return [site.centroid.lng, site.centroid.lat];
    const first = defects.find((d) => d.location);
    if (first?.location) return [first.location.lng, first.location.lat];
    return [-115.5, 36.0];
  }, [site, defects]);

  // Pin the site's tile range in the SW cache so panning works offline.
  // Best-effort; fires once per site visit once defects are known.
  useEffect(() => {
    if (defects.length === 0 && !site?.centroid) return;
    const points: Array<{ lng: number; lat: number }> = defects
      .map((d) => d.location)
      .filter((p): p is { lng: number; lat: number } => p !== null);
    if (site?.centroid) points.push(site.centroid);
    const bbox = bboxFromPoints(points);
    if (!bbox) return;

    const ac = new AbortController();
    void prefetchMapboxTiles({ bbox, signal: ac.signal });
    return () => ac.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [siteId, defects.length, !!site?.centroid]);

  return (
    <div className="flex h-[100dvh] flex-col bg-background">
      <FieldTopBar
        siteName={site?.name ?? 'Loading…'}
        defectCount={defects.length}
      />

      <div className="relative flex-1 overflow-hidden">
        <SiteMap
          siteId={siteId}
          defects={defects}
          initialCenter={initialCenter}
          selectedDefectId={selectedId}
          onSelectDefect={setSelectedId}
          baseLayer="satellite"
          thermalTileUrl={null}
          rgbTileUrl={null}
        />
      </div>

      <FieldBottomSheet
        defect={selectedDefect}
        siteId={siteId}
        onClose={() => setSelectedId(null)}
      />
    </div>
  );
}
