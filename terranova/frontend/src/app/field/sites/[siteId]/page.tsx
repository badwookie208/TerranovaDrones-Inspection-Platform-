'use client';

import { useParams } from 'next/navigation';
import { useMemo, useState } from 'react';

import { FieldBottomSheet } from '@/components/field/field-bottom-sheet';
import { FieldTopBar } from '@/components/field/field-top-bar';
import { SiteMap } from '@/components/site-detail/site-map';
import { useSiteDefectsQuery } from '@/hooks/use-site-detail';
import { useSiteQuery } from '@/hooks/use-sites';

export default function FieldSitePage() {
  const { siteId } = useParams<{ siteId: string }>();

  const { data: site } = useSiteQuery(siteId);
  const { data: defects = [] } = useSiteDefectsQuery(siteId);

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
