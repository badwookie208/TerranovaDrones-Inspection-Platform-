'use client';

import Link from 'next/link';
import { useParams, useRouter } from 'next/navigation';
import { Activity, Lasso, LineChart, Map as MapIcon, MousePointer2 } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';

import { BulkActionsToolbar } from '@/components/site-detail/bulk-actions-toolbar';
import { CorrelationTab } from '@/components/site-detail/correlation-tab';
import { DefectListRail } from '@/components/site-detail/defect-list-rail';
import { DefectSlideOver } from '@/components/site-detail/defect-slide-over';
import { LayerToggles, type BaseLayer } from '@/components/site-detail/layer-toggles';
import { MapControlsSheet } from '@/components/site-detail/map-controls-sheet';
import {
  ProductionOverlayToggle,
  type OverlaySummaryRow,
} from '@/components/site-detail/production-overlay-toggle';
import { SeverityLegend } from '@/components/site-detail/severity-legend';
import { SiteMap } from '@/components/site-detail/site-map';
import { YoyPanel } from '@/components/site-detail/yoy-panel';
import { Button } from '@/components/ui/button';
import { useCorrelationQuery } from '@/hooks/use-correlation';
import { useCurrentUser } from '@/hooks/use-current-user';
import {
  useSiteDefectsQuery,
  useSiteInspectionsQuery,
  type DefectRead,
} from '@/hooks/use-site-detail';
import { useSiteQuery } from '@/hooks/use-sites';
import { track } from '@/lib/analytics';
import { cn, formatDate } from '@/lib/utils';

const ALL_SEVERITIES = new Set([1, 2, 3, 4, 5]);
const DEFAULT_STATUSES = new Set(['new', 'acknowledged', 'work_ordered', 'in_progress']);
// Stable empty-array reference: a fresh `[] `default on every render would
// change identity each time and defeat the downstream useMemo hooks keyed
// on `defects`.
const EMPTY_DEFECTS: DefectRead[] = [];

type Tab = 'map' | 'correlation' | 'trends';

export default function SiteDetailPage() {
  const { id } = useParams<{ id: string }>();
  const siteId = id;

  const [tab, setTab] = useState<Tab>('map');
  const [productionOverlayOn, setProductionOverlayOn] = useState(false);

  const { data: site, isLoading: siteLoading, error: siteError } = useSiteQuery(siteId);
  const { data: me } = useCurrentUser();
  const { data: defectsPage, error: defectsError } = useSiteDefectsQuery(siteId);
  const defects = defectsPage?.items ?? EMPTY_DEFECTS;
  const totalDefects = defectsPage?.total ?? 0;
  const defectsTruncated = defectsPage?.truncated ?? false;
  const { data: inspections = [] } = useSiteInspectionsQuery(siteId);
  // Fetch correlation only when needed: correlation tab open OR overlay on.
  const correlationEnabled = tab === 'correlation' || productionOverlayOn;
  const { data: correlation } = useCorrelationQuery(siteId, correlationEnabled);

  const latestInspection = useMemo(() => {
    return [...inspections]
      .filter((i) => i.status === 'processed' || i.status === 'delivered')
      .sort(
        (a, b) =>
          new Date(b.inspection_date).getTime() -
          new Date(a.inspection_date).getTime(),
      )[0];
  }, [inspections]);

  const titilerBase = process.env.NEXT_PUBLIC_TITILER_BASE_URL;
  const thermalTileUrl = useMemo(() => {
    if (!titilerBase || !latestInspection?.orthomosaic_thermal_url) return null;
    const u = encodeURIComponent(latestInspection.orthomosaic_thermal_url);
    return `${titilerBase}/cog/tiles/{z}/{x}/{y}.png?url=${u}`;
  }, [titilerBase, latestInspection]);
  const rgbTileUrl = useMemo(() => {
    if (!titilerBase || !latestInspection?.orthomosaic_rgb_url) return null;
    const u = encodeURIComponent(latestInspection.orthomosaic_rgb_url);
    return `${titilerBase}/cog/tiles/{z}/{x}/{y}.png?url=${u}`;
  }, [titilerBase, latestInspection]);

  // Filter state
  const [search, setSearch] = useState('');
  const [severityFilter, setSeverityFilter] = useState<Set<number>>(
    new Set(ALL_SEVERITIES),
  );
  const [statusFilter, setStatusFilter] = useState<Set<string>>(
    new Set(DEFAULT_STATUSES),
  );
  const [railCollapsed, setRailCollapsed] = useState(false);
  const [baseLayer, setBaseLayer] = useState<BaseLayer>('satellite');
  const [selectionMode, setSelectionMode] = useState<'pan' | 'lasso'>('pan');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  const handleSelectDefect = useCallback(
    (id: string | null, opts?: { multi?: boolean }) => {
      if (!id) {
        setSelectedId(null);
        return;
      }
      if (opts?.multi) {
        setSelectedIds((prev) => {
          const next = new Set(prev);
          if (next.has(id)) next.delete(id);
          else next.add(id);
          return next;
        });
      } else {
        setSelectedId(id);
      }
    },
    [],
  );

  const selectedDefects = useMemo(
    () => defects.filter((d) => selectedIds.has(d.id)),
    [defects, selectedIds],
  );

  const filteredDefects = useMemo(() => {
    const q = search.toLowerCase().trim();
    return defects.filter((d) => {
      if (!severityFilter.has(d.severity)) return false;
      if (!statusFilter.has(d.status)) return false;
      if (q) {
        const hay = `${d.recommended_action ?? ''} ${d.notes ?? ''} ${d.status}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [defects, search, severityFilter, statusFilter]);

  const selectedDefect = useMemo(
    () => defects.find((d) => d.id === selectedId) ?? null,
    [defects, selectedId],
  );

  const initialCenter = useMemo<[number, number]>(() => {
    if (site?.centroid) return [site.centroid.lng, site.centroid.lat];
    const firstLoc = defects.find((d) => d.location);
    if (firstLoc?.location) return [firstLoc.location.lng, firstLoc.location.lat];
    return [-115.5, 36.0];
  }, [site, defects]);

  const navigateDefect = useCallback(
    (dir: 'next' | 'prev') => {
      if (filteredDefects.length === 0) return;
      const idx = selectedId
        ? filteredDefects.findIndex((d) => d.id === selectedId)
        : -1;
      const nextIdx =
        dir === 'next'
          ? (idx + 1) % filteredDefects.length
          : (idx - 1 + filteredDefects.length) % filteredDefects.length;
      setSelectedId(filteredDefects[nextIdx]!.id);
    },
    [filteredDefects, selectedId],
  );

  useEffect(() => {
    if (siteId) track('site_detail_opened', { site_id: siteId });
  }, [siteId]);

  useEffect(() => {
    if (selectedId) track('defect_viewed', { defect_id: selectedId });
  }, [selectedId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target;
      if (
        t instanceof HTMLInputElement ||
        t instanceof HTMLTextAreaElement ||
        t instanceof HTMLSelectElement ||
        (t instanceof HTMLElement && t.isContentEditable)
      ) {
        return;
      }
      if (e.key === 'j' || e.key === 'J') {
        e.preventDefault();
        navigateDefect('next');
      } else if (e.key === 'k' || e.key === 'K') {
        e.preventDefault();
        navigateDefect('prev');
      } else if (e.key === 'Escape') {
        setSelectedId(null);
        setSelectedIds(new Set());
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [navigateDefect]);

  if (siteLoading) {
    return (
      <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
        Loading site…
      </div>
    );
  }

  // 🔴 THIS USED TO READ `if (siteLoading || !site)`, SO EVERY FAILURE SPUN
  // FOREVER. On a 403 (another org's site), a 404 (deleted) or a 500,
  // `isLoading` is false and `site` is undefined — which fell into the same
  // branch and rendered "Loading site…" with no message and no way out. The
  // sibling routes `/defects/[id]` and `/reports/[id]` both got this right;
  // the heaviest customer surface was the one missing it.
  if (siteError || !site) {
    return (
      <div className="flex h-full items-center justify-center p-6">
        <div
          data-testid="site-load-error"
          className="max-w-md rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive"
        >
          <p className="font-medium">This site couldn&apos;t be loaded.</p>
          <p className="mt-1 text-xs">
            It may have been removed, or you may not have access to it. Try
            reloading; if it keeps failing, contact your inspection coordinator.
          </p>
        </div>
      </div>
    );
  }

  // 🔴 A SUBSTATION MUST NOT RENDER ON THE SOLAR SURFACE.
  //
  // The sites LIST already scopes itself to solar (`useSitesQuery({ vertical:
  // 'solar' })`), but this detail page never read `site.vertical` — so a
  // substation id reached here through a dashboard deep link and rendered the
  // full solar surface: map, defect rail with thermal/RGB imagery, orthomosaic
  // tiles and bulk CSV export, with NO NERC CIP classification shown anywhere.
  // Meanwhile `/substations/[id]`, which deliberately shows LESS, is the page
  // that badges. The less capable surface was the labelled one.
  //
  // Same shape as the `[identity].vertical` defect that let a substation site
  // resolve to a cloud-eligible class, one layer up.
  if (site.vertical === 'substation') {
    return <WrongVerticalNotice siteId={siteId} siteName={site.name} />;
  }

  // ONE derivation of "underperforming", feeding both the Correlation tab badge
  // and the production-overlay summary. They were two expressions with the same
  // `>= 3` literal in them; the badge count and the list it belongs to must not
  // be able to disagree.
  //
  // 🔴 `correlation?.assets ?? []`, not `correlation.assets`. The badge was
  // already written defensively and the summary, four lines below it, was not —
  // so a 200 whose body is missing `assets` (an error envelope, a stale schema)
  // crashed the whole site-detail page with "Cannot read properties of
  // undefined". Reproduced in the browser before changing it; the two
  // expressions now share the guard instead of one of them having it.
  const underperformingAssets = (correlation?.assets ?? []).filter(
    (a) => a.underperformance_pct >= 3,
  );
  const underperformingCount = underperformingAssets.length;

  // Hoisted out of the JSX so the desktop column and the below-`lg` options
  // sheet read the SAME rows. Two copies of this map is how one breakpoint
  // quietly starts reporting different assets than the other.
  const overlaySummary: OverlaySummaryRow[] | null =
    productionOverlayOn && correlation
      ? underperformingAssets.map((a) => ({
          label: a.asset_external_id ?? a.asset_name ?? '?',
          pct: a.underperformance_pct,
          loss: a.estimated_annual_loss_usd,
        }))
      : null;

  return (
    <div className="flex h-full flex-col lg:flex-row">
      {/* Stacked below `lg`: side by side, the 320px rail left roughly 230px
          of map on a phone-width window and the control column blanketed it. */}
      <DefectListRail
        defects={filteredDefects}
        totalCount={totalDefects}
        truncated={defectsTruncated}
        selectedId={selectedId}
        onSelect={setSelectedId}
        search={search}
        onSearchChange={setSearch}
        severityFilter={severityFilter}
        onSeverityToggle={(s) => toggleSet(setSeverityFilter, s)}
        statusFilter={statusFilter}
        onStatusToggle={(st) => toggleSet(setStatusFilter, st)}
        collapsed={railCollapsed}
        onToggleCollapsed={() => setRailCollapsed((v) => !v)}
      />

      <div className="relative flex-1">
        {tab === 'map' ? (
          <SiteMap
            siteId={siteId}
            defects={filteredDefects}
            initialCenter={initialCenter}
            selectedDefectId={selectedId}
            selectedIds={selectedIds}
            onSelectDefect={handleSelectDefect}
            baseLayer={baseLayer}
            thermalTileUrl={thermalTileUrl}
            rgbTileUrl={rgbTileUrl}
            selectionMode={selectionMode}
            onLassoComplete={(ids) => {
              setSelectedIds((prev) => {
                const next = new Set(prev);
                for (const id of ids) next.add(id);
                return next;
              });
              setSelectionMode('pan');
            }}
          />
        ) : tab === 'correlation' ? (
          <CorrelationTab siteId={siteId} onSelectDefect={setSelectedId} />
        ) : (
          <div className="h-full overflow-y-auto">
            <YoyPanel siteId={siteId} />
          </div>
        )}

        {/* Top-left: site info + tab switcher */}
        <div className="pointer-events-none absolute left-4 top-4 z-10">
          {/* The panel is content-sized, so a real site name ("Permian Basin
              Block 087 — West Texas Utility Array") made it ~500px wide and
              `main`'s overflow-hidden simply CLIPPED the Inspect / Technicians
              buttons off the right of a 390px screen — silently, with no
              scrollbar to hint at it. Cap it to the viewport below `lg` and let
              the name ellipsize instead; `lg:max-w-none` keeps desktop
              content-sized as before. */}
          <div className="pointer-events-auto rounded-md border border-border/60 bg-background/80 px-4 py-3 backdrop-blur shadow-sm max-lg:max-w-[calc(100vw-2rem)]">
            <div className="flex items-center gap-3">
              <div className="max-lg:min-w-0">
                <p className="text-sm font-semibold leading-tight max-lg:truncate">
                  {site.name}
                </p>
                <p className="text-[11px] text-muted-foreground max-lg:truncate">
                  {site.capacity_mw ?? '—'} MW ·{' '}
                  {latestInspection
                    ? `Last inspected ${formatDate(latestInspection.inspection_date)}`
                    : 'No processed inspection'}
                </p>
              </div>
              <Button asChild size="sm" variant="default" className="max-lg:h-11 max-lg:shrink-0">
                <Link href={`/inspections?site_id=${siteId}`}>Inspect</Link>
              </Button>
              {me?.role === 'admin' ? (
                <Button asChild size="sm" variant="outline" className="max-lg:h-11 max-lg:shrink-0">
                  <Link href={`/sites/${siteId}/technicians`}>Technicians</Link>
                </Button>
              ) : null}
            </div>
            <div className="mt-2 flex items-center gap-1 rounded-md border border-border/60 bg-muted/40 p-0.5">
              <TabButton active={tab === 'map'} onClick={() => setTab('map')}>
                <MapIcon className="h-3.5 w-3.5" /> Map
              </TabButton>
              <TabButton
                active={tab === 'correlation'}
                onClick={() => setTab('correlation')}
              >
                <Activity className="h-3.5 w-3.5" /> Correlation
                {correlation?.has_scada_data && underperformingCount > 0 ? (
                  <span className="ml-1 rounded-full bg-severity-5 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                    {underperformingCount}
                  </span>
                ) : null}
              </TabButton>
              <TabButton
                active={tab === 'trends'}
                onClick={() => setTab('trends')}
              >
                <LineChart className="h-3.5 w-3.5" /> Trends
              </TabButton>
            </div>
          </div>
        </div>

        {/* Top-right: legend + layer toggles + production overlay (map tab only).
            `lg` AND ABOVE ONLY — below it these four panels covered roughly two
            thirds of the map pane's height, so MapControlsSheet stands in. The
            only change to this block is `hidden … lg:flex`; at `lg` the computed
            layout is byte-for-byte what it was. */}
        {tab === 'map' ? (
          <div className="pointer-events-none absolute right-4 top-4 z-10 flex flex-col gap-2 max-lg:hidden">
            <div className="pointer-events-auto">
              <LayerToggles
                active={baseLayer}
                thermalAvailable={!!thermalTileUrl}
                rgbAvailable={!!rgbTileUrl}
                onChange={setBaseLayer}
              />
            </div>
            <div className="pointer-events-auto">
              <SeverityLegend />
            </div>
            <div className="pointer-events-auto">
              <ProductionOverlayToggle
                on={productionOverlayOn}
                onToggle={() => setProductionOverlayOn((v) => !v)}
                summary={overlaySummary}
                hasScada={correlation?.has_scada_data ?? false}
              />
            </div>
            <div className="pointer-events-auto">
              <SelectionToolToggle
                mode={selectionMode}
                onChange={setSelectionMode}
              />
            </div>
          </div>
        ) : null}

        {/* Below `lg`: the same four controls behind one 44px pill.
            🔴 z-30, NOT the z-10 the desktop column uses. LassoOverlay is
            `absolute inset-0 z-20` and SiteMap's root has `z-index: auto`, so
            the overlay does not sit in a nested stacking context — it covers
            anything at z-10 in this pane. The "Exit lasso" affordance below is
            the whole point of this cluster and it would have been rendered,
            visible, and completely unclickable underneath the capture surface.
            (Playwright caught it: "svg … intercepts pointer events".)
            ⚠️ The desktop column has the SAME defect today — while lasso is
            armed its Pan button is under the overlay too, so the only way out
            is to finish drawing a loop. Left at z-10 here so this change stays
            visually and behaviourally inert at `lg`; worth its own fix. */}
        {tab === 'map' ? (
          <div className="pointer-events-none absolute right-4 top-4 z-30 hidden justify-end max-lg:flex">
            <MapControlsSheet
              baseLayer={baseLayer}
              onBaseLayerChange={setBaseLayer}
              thermalAvailable={!!thermalTileUrl}
              rgbAvailable={!!rgbTileUrl}
              productionOverlayOn={productionOverlayOn}
              onProductionOverlayToggle={() => setProductionOverlayOn((v) => !v)}
              overlaySummary={overlaySummary}
              hasScada={correlation?.has_scada_data ?? false}
              selectionMode={selectionMode}
              onSelectionModeChange={setSelectionMode}
            />
          </div>
        ) : null}

        {/* 🔴 A FAILED FETCH IS NOT AN EMPTY SITE. `defects` falls back to []
            on error, so a 401 after session expiry, a 403 or a 500 rendered
            the reassuring "No defects yet" card below — telling an O&M crew
            there is nothing to fix when the truth is that we do not know. */}
        {tab === 'map' && defectsError ? (
          <div className="pointer-events-none absolute inset-0 z-0 flex items-center justify-center">
            <div
              data-testid="defects-load-error"
              className="pointer-events-auto max-w-md rounded-md border border-destructive/30 bg-background/95 p-4 text-center text-sm text-destructive shadow-sm backdrop-blur"
            >
              <p className="font-medium">Defects couldn&apos;t be loaded.</p>
              <p className="mt-1 text-xs">
                This is not the same as having none — do not treat this site as
                clear. Try reloading; if it keeps failing, contact your
                inspection coordinator.
              </p>
            </div>
          </div>
        ) : null}

        {/* Empty-state overlay on the map tab when no defects exist */}
        {tab === 'map' && !defectsError && defects.length === 0 ? (
          <div className="pointer-events-none absolute inset-0 z-0 flex items-center justify-center">
            <div className="pointer-events-auto max-w-md rounded-md border border-border/60 bg-background/90 p-4 text-center text-sm shadow-sm backdrop-blur">
              <p className="font-medium">No defects yet for this site.</p>
              <p className="mt-1 text-xs text-muted-foreground">
                {process.env.NODE_ENV !== 'production' ? (
                  <>
                    Run <code>terranova-ingest</code> against a Terra output
                    folder or wait for the next inspection.
                  </>
                ) : (
                  <>
                    Defects will appear here once your inspection coordinator
                    processes a flight for this site.
                  </>
                )}
              </p>
            </div>
          </div>
        ) : null}
      </div>

      {selectedDefect ? (
        <DefectSlideOver
          defect={selectedDefect}
          siteId={siteId}
          onClose={() => setSelectedId(null)}
          onNavigate={navigateDefect}
        />
      ) : null}

      {/* Bulk actions toolbar — only when 2+ defects are shift-click selected. */}
      {selectedDefects.length > 1 ? (
        <BulkActionsToolbar
          siteId={siteId}
          selected={selectedDefects}
          onClear={() => setSelectedIds(new Set())}
        />
      ) : null}
    </div>
  );
}

function TabButton({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      className={cn(
        // 44px tall below `lg` — the most-used control on the page, and a 26px
        // tap target before this. Written as `max-lg:` so nothing new applies at
        // `lg`; the `lg:min-h-0` spelling measurably changed desktop
        // (min-height: auto -> 0px).
        'flex items-center gap-1 rounded px-2 py-1 text-xs font-medium transition-colors max-lg:min-h-11 max-lg:px-3',
        active
          ? 'bg-background text-foreground shadow-sm'
          : 'text-muted-foreground hover:text-foreground',
      )}
      aria-pressed={active}
    >
      {children}
    </button>
  );
}

function SelectionToolToggle({
  mode,
  onChange,
}: {
  mode: 'pan' | 'lasso';
  onChange: (m: 'pan' | 'lasso') => void;
}) {
  return (
    <div className="flex items-center gap-1 rounded-md border border-border/60 bg-background/80 p-1 backdrop-blur shadow-sm">
      <button
        onClick={() => onChange('pan')}
        className={cn(
          'flex items-center gap-1 rounded px-2 py-1 text-[11px] font-medium',
          mode === 'pan'
            ? 'bg-primary text-primary-foreground'
            : 'text-muted-foreground hover:text-foreground',
        )}
        aria-pressed={mode === 'pan'}
        title="Pan / click (default)"
      >
        <MousePointer2 className="h-3 w-3" />
        Pan
      </button>
      <button
        onClick={() => onChange('lasso')}
        className={cn(
          'flex items-center gap-1 rounded px-2 py-1 text-[11px] font-medium',
          mode === 'lasso'
            ? 'bg-primary text-primary-foreground'
            : 'text-muted-foreground hover:text-foreground',
        )}
        aria-pressed={mode === 'lasso'}
        title="Lasso — drag to multi-select"
      >
        <Lasso className="h-3 w-3" />
        Lasso
      </button>
    </div>
  );
}

function toggleSet<T>(
  setter: (updater: (prev: Set<T>) => Set<T>) => void,
  value: T,
): void {
  setter((prev) => {
    const next = new Set(prev);
    if (next.has(value)) next.delete(value);
    else next.add(value);
    return next;
  });
}

/**
 * A substation reached the solar surface — send it where it belongs.
 *
 * ⚠️ Redirects rather than simply refusing, because this is reachable from
 * legitimate navigation (the dashboard's "needs attention" list links every
 * site to `/sites/{id}` regardless of vertical). Stranding the user on a dead
 * end would push them back to guessing URLs.
 *
 * ⚠️ It also STATES the reason instead of silently bouncing. A redirect nobody
 * can see is how "why did that page look different?" becomes unanswerable, and
 * the whole point here is that classification must be visible.
 */
function WrongVerticalNotice({ siteId, siteName }: { siteId: string; siteName: string }) {
  const router = useRouter();

  useEffect(() => {
    router.replace(`/substations/${siteId}`);
  }, [router, siteId]);

  return (
    <div className="flex h-full items-center justify-center p-6">
      <div
        data-testid="wrong-vertical-notice"
        className="max-w-md rounded-md border border-border bg-muted/30 p-4 text-center text-sm"
      >
        <p className="font-medium">{siteName} is a substation.</p>
        <p className="mt-1 text-xs text-muted-foreground">
          Substation findings carry NERC CIP handling requirements, so they are
          shown on the substation view. Taking you there now.
        </p>
        <Link
          href={`/substations/${siteId}`}
          className="mt-3 inline-block text-xs font-medium text-primary underline"
        >
          Open substation view
        </Link>
      </div>
    </div>
  );
}
