'use client';

import { useParams } from 'next/navigation';
import { useMemo, useState } from 'react';

import { FieldTopBar } from '@/components/field/field-top-bar';
import { BayQueue } from '@/components/field-substation/bay-queue';
import { BayDefectsPanel } from '@/components/field-substation/bay-defects-panel';
import { useSiteQuery } from '@/hooks/use-sites';
import {
  useSubstationBaysQuery,
  useSubstationDefectsQuery,
} from '@/hooks/use-substations';

/**
 * Field-tablet view for one substation site (G1.ε).
 *
 * Differs from `/field/sites/[siteId]` (the solar field-tablet) by
 * design — substation work is bay-by-bay, not polygon-by-polygon, so
 * the layout is list-based not map-based:
 *
 *  - Top bar: site name + visible-defect count (backend role-gates,
 *    so this number reflects what the tech can see)
 *  - Left panel (or top on narrow): bay queue sorted by max-severity
 *    descending (CRIT bays first → INFO → no-defects last)
 *  - Right panel (or bottom on narrow): defects for the selected bay,
 *    severity-sorted; tap a defect to open the existing
 *    FieldBottomSheet for resolution actions
 *
 * Scoping decisions (G1.ε): bay queue sorted by max-severity (D1);
 * LOTO surface deferred to G1.ε.2 (D2); no map / no offline queue
 * for v1 — relies on the layout-level OnlineStatusBanner for the
 * network signal (D3).
 */
export default function FieldSubstationPage() {
  const { id } = useParams<{ id: string }>();
  const siteId = id;

  const { data: site } = useSiteQuery(siteId);
  const { data: defects = [] } = useSubstationDefectsQuery(siteId);
  const { data: bays = [] } = useSubstationBaysQuery(siteId);

  const [selectedBayId, setSelectedBayId] = useState<string | null>(null);

  // Auto-select the first bay (highest priority after sort) on load so
  // a field tech opens the page + sees defects immediately, not a
  // blank right panel.
  const sortedBays = useMemo(() => sortBaysBySeverity(bays, defects), [bays, defects]);
  const effectiveSelected = selectedBayId ?? sortedBays[0]?.id ?? null;

  const defectsForSelectedBay = useMemo(
    () =>
      effectiveSelected
        ? defects.filter((d) => d.asset_id === effectiveSelected)
        : [],
    [defects, effectiveSelected],
  );

  return (
    <div className="flex h-[100dvh] flex-col bg-background">
      <FieldTopBar
        siteName={site?.name ?? 'Loading…'}
        defectCount={defects.length}
      />

      <div className="grid flex-1 grid-cols-1 overflow-hidden lg:grid-cols-[320px_1fr]">
        <BayQueue
          bays={sortedBays}
          defects={defects}
          selectedBayId={effectiveSelected}
          onSelect={setSelectedBayId}
        />

        <BayDefectsPanel
          bay={sortedBays.find((b) => b.id === effectiveSelected) ?? null}
          defects={defectsForSelectedBay}
        />
      </div>
    </div>
  );
}

/**
 * Sort by max-severity-per-bay descending. Bays with no visible
 * defects sort last alphabetically by external_id so the queue is
 * deterministic even when severities tie.
 */
function sortBaysBySeverity<
  B extends { id: string; external_id: string | null },
  D extends { asset_id: string | null; severity: number },
>(bays: readonly B[], defects: readonly D[]): B[] {
  const maxByBay = new Map<string, number>();
  for (const d of defects) {
    if (d.asset_id === null) continue;
    const prev = maxByBay.get(d.asset_id) ?? 0;
    if (d.severity > prev) maxByBay.set(d.asset_id, d.severity);
  }
  return [...bays].sort((a, b) => {
    const sevA = maxByBay.get(a.id) ?? 0;
    const sevB = maxByBay.get(b.id) ?? 0;
    if (sevA !== sevB) return sevB - sevA;
    const eidA = a.external_id ?? '';
    const eidB = b.external_id ?? '';
    return eidA.localeCompare(eidB);
  });
}
