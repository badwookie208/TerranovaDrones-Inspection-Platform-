'use client';

import { useState } from 'react';
import { ChevronLeft, ChevronRight, Search, SlidersHorizontal } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { SeverityBadge } from '@/components/ui/severity-badge';
import { cn, formatCurrency } from '@/lib/utils';
import type { DefectRead } from '@/hooks/use-site-detail';
import { countUnplaced } from '@/lib/defect-location';

interface Props {
  defects: DefectRead[];
  /** Total visible defect count for this site, from the backend — may be
   * larger than `defects.length` when filters are active, or (only in a
   * pathological/truncated case) larger than what actually loaded. */
  totalCount?: number;
  /** True only if the client hit its safety cap before loading every page
   * of defects. Surfaces truncation instead of silently under-reporting. */
  truncated?: boolean;
  selectedId: string | null;
  onSelect: (id: string) => void;
  search: string;
  onSearchChange: (s: string) => void;
  severityFilter: Set<number>;
  onSeverityToggle: (level: number) => void;
  statusFilter: Set<string>;
  onStatusToggle: (status: string) => void;
  collapsed: boolean;
  onToggleCollapsed: () => void;
}

const STATUSES = ['new', 'acknowledged', 'work_ordered', 'in_progress', 'resolved'] as const;
const SEVERITIES = [5, 4, 3, 2, 1] as const;

export function DefectListRail({
  defects,
  totalCount,
  truncated = false,
  selectedId,
  onSelect,
  search,
  onSearchChange,
  severityFilter,
  onSeverityToggle,
  statusFilter,
  onStatusToggle,
  collapsed,
  onToggleCollapsed,
}: Props) {
  // Below `lg` only. The rail is capped at 45vh (~380px on a 390x844 phone) and
  // the filter block — search + 5 severity chips + 5 status chips — costs ~150px
  // of it at desktop's 18px chip height. Growing those chips to a real 44px
  // target costs ~230px and leaves room for roughly one and a half defects,
  // which is not a defect LIST. So on a phone the chips fold away by default and
  // the list gets the whole rail; opened, they can afford to be 44px.
  //
  // At `lg` the block is `lg:block` unconditionally, so this state is inert and
  // the desktop rail is exactly what it was.
  const [filtersOpen, setFiltersOpen] = useState(false);

  if (collapsed) {
    // Collapsed: a thin vertical strip beside the map on desktop, a short
    // horizontal bar above it when stacked. `w-10 h-full` would otherwise be a
    // 40px column running the whole page height on a phone.
    return (
      <div className="flex h-10 w-full shrink-0 flex-row items-center border-b border-border bg-card max-lg:h-11 lg:h-full lg:w-10 lg:flex-col lg:border-b-0 lg:border-r">
        <Button
          variant="ghost"
          size="icon"
          onClick={onToggleCollapsed}
          aria-label="Expand defect list"
          // This is the ONLY way back to the list, so it gets a full 44px on a
          // phone. `mt-2` was offsetting it inside a 40px bar; it belongs to the
          // desktop column layout, not the stacked one.
          className="mt-2 max-lg:mt-0 max-lg:h-11 max-lg:w-11"
        >
          <ChevronRight className="h-4 w-4" />
        </Button>
        <div className="mt-4 text-[10px] [writing-mode:vertical-rl] text-muted-foreground max-lg:ml-2 max-lg:mt-0 max-lg:[writing-mode:horizontal-tb]">
          {defects.length} defects
        </div>
      </div>
    );
  }

  // `totalCount` is the backend-reported visible-defect count for the site;
  // `defects.length` here is the *filtered* list. Show "N of M" whenever
  // they diverge (active filters, or — if the safety cap in
  // useSiteDefectsQuery ever trips — genuine truncation) so a count never
  // silently misrepresents what actually exists for the site.
  const showOfTotal =
    typeof totalCount === 'number' && totalCount !== defects.length;

  // 🔑 Counts filters that are currently EXCLUDING something, not filters that
  // are "set". On first load that is 1, because `resolved` is deselected by
  // default — and a folded-away filter block that did not say so would be a
  // control hiding rows while claiming nothing was applied. Same failure shape
  // as a count that under-reports without saying it under-reported.
  const hidingCount =
    SEVERITIES.length -
    severityFilter.size +
    (STATUSES.length - statusFilter.size);

  // 🔴 HOW MANY OF THE LISTED DEFECTS THE MAP CANNOT DRAW. `site-map.tsx`
  // plots `defects.filter((d) => d.location !== null)` — a defect with no
  // coordinate is dropped from the map and nothing says so, which is
  // indistinguishable from a broken map.
  //
  // ⛔ Counted over the SAME filtered list the rail renders, so the badge and
  // the count beside it always describe one population. Counting over the
  // unfiltered set would make "3 · 2 not on map" possible while only one
  // filtered row lacks a location.
  const unplacedCount = countUnplaced(defects);

  // Stacked below `lg`: full width, capped at 45vh so the map keeps usable
  // height. The border moves to the bottom edge, since the rail then sits ABOVE
  // the map rather than beside it.
  return (
    <div className="flex h-[45vh] w-full shrink-0 flex-col border-b border-border bg-card lg:h-full lg:w-80 lg:border-b-0 lg:border-r">
      <div className="flex items-center justify-between border-b border-border px-3 py-2">
        <span className="text-sm font-medium" data-testid="defect-rail-count">
          Defects ·{' '}
          <span className="text-muted-foreground">
            {showOfTotal ? `${defects.length} of ${totalCount}` : defects.length}
          </span>
          {/*
            🔴 THE MAP SILENTLY DROPS WHAT IT CANNOT PLACE. `site-map.tsx`
            plots `defects.filter((d) => d.location !== null)`, so a defect
            with no coordinate vanishes from the map with nothing said — the
            reader sees "Defects · 3" beside an empty map and cannot tell a
            broken map from data that has no positions.

            That case is not hypothetical: block 072's two dead LBDs arrive as
            20 findings that all print "(unaddressed)".

            Counted and named, never a silent shrink — the same rule the
            screening export's withholds follow.
          */}
          {unplacedCount > 0 && (
            <span
              className="ml-1 text-xs font-normal text-amber-600 dark:text-amber-500"
              data-testid="defect-rail-unplaced"
              title={
                `${unplacedCount} of these ${unplacedCount === 1 ? 'has' : 'have'} no ` +
                'coordinate, so they are listed here but cannot be drawn on the map.'
              }
            >
              · {unplacedCount} not on map
            </span>
          )}
        </span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setFiltersOpen((v) => !v)}
            aria-expanded={filtersOpen}
            aria-controls="defect-rail-filters"
            aria-label={
              hidingCount === 0
                ? `${filtersOpen ? 'Hide' : 'Show'} filters — no filters are hiding results`
                : `${filtersOpen ? 'Hide' : 'Show'} filters — ${hidingCount} ${
                    hidingCount === 1 ? 'filter is' : 'filters are'
                  } hiding results`
            }
            data-testid="defect-rail-filters-toggle"
            className={cn(
              'hidden min-h-11 items-center gap-1.5 rounded-md border px-3 text-xs font-medium max-lg:flex',
              filtersOpen
                ? 'border-primary bg-primary text-primary-foreground'
                : 'border-border text-foreground',
            )}
          >
            <SlidersHorizontal className="h-4 w-4" />
            Filters
            {hidingCount > 0 ? (
              <span
                className={cn(
                  'rounded-full px-1.5 text-[10px] font-semibold',
                  filtersOpen
                    ? 'bg-primary-foreground text-primary'
                    : 'bg-muted text-muted-foreground',
                )}
                aria-hidden
              >
                {hidingCount}
              </span>
            ) : null}
          </button>
          <Button
            variant="ghost"
            size="icon"
            onClick={onToggleCollapsed}
            aria-label="Collapse defect list"
            className="max-lg:h-11 max-lg:w-11"
          >
            <ChevronLeft className="h-4 w-4" />
          </Button>
        </div>
      </div>

      {truncated ? (
        <p
          data-testid="defect-truncated-warning"
          className="border-b border-border bg-amber-50 px-3 py-2 text-[11px] text-amber-800"
        >
          Showing {defects.length} of {totalCount} defects — this site has
          more defects than could be loaded. Contact support.
        </p>
      ) : null}

      <div className="border-b border-border px-3 py-3 space-y-3">
        {/* Search stays out of the disclosure at every width: it is the fastest
            route to a known defect and hiding it behind a tap would be a
            regression, not a simplification. */}
        <div className="relative">
          <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search action / notes…"
            className="pl-7 h-8 text-xs max-lg:h-11 max-lg:text-[13px]"
            aria-label="Search defects"
          />
        </div>

        <div
          id="defect-rail-filters"
          className={cn('space-y-3', !filtersOpen && 'max-lg:hidden')}
        >
          <div>
            <p className="mb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
              Severity
            </p>
            <div className="flex flex-wrap gap-1 max-lg:gap-2">
              {SEVERITIES.map((s) => (
                <button
                  key={s}
                  onClick={() => onSeverityToggle(s)}
                  className={cn(
                    // 🔑 `max-lg:`, NOT `lg:`. Overriding in the OTHER
                    // direction looked equivalent and was not: `lg:text-[11px]`
                    // sets font-size only, so the 20px line-height from a `text-sm`
                    // base survived into desktop and grew the chip 22.5px → 26px,
                    // and `lg:min-h-0` computes `0px` where the original was
                    // `auto`. Scoping to below-`lg` means no new rule exists at
                    // `lg` at all, which is the only version of "unchanged" that
                    // does not need to be argued.
                    'rounded-full border px-2 py-0.5 text-[11px] max-lg:inline-flex max-lg:min-h-11 max-lg:min-w-11 max-lg:items-center max-lg:justify-center max-lg:px-3 max-lg:text-[13px]',
                    severityFilter.has(s)
                      ? 'border-primary bg-primary text-primary-foreground'
                      : 'border-border text-muted-foreground hover:border-foreground/30',
                  )}
                  aria-pressed={severityFilter.has(s)}
                >
                  {s}
                </button>
              ))}
            </div>
          </div>

          <div>
            <p className="mb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
              Status
            </p>
            <div className="flex flex-wrap gap-1 max-lg:gap-2">
              {STATUSES.map((st) => (
                <button
                  key={st}
                  onClick={() => onStatusToggle(st)}
                  className={cn(
                    'rounded-full border px-2 py-0.5 text-[11px] capitalize max-lg:inline-flex max-lg:min-h-11 max-lg:items-center max-lg:justify-center max-lg:px-3 max-lg:text-[13px]',
                    statusFilter.has(st)
                      ? 'border-primary bg-primary text-primary-foreground'
                      : 'border-border text-muted-foreground hover:border-foreground/30',
                  )}
                  aria-pressed={statusFilter.has(st)}
                >
                  {st.replace('_', ' ')}
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      <ul className="flex-1 overflow-y-auto" role="list">
        {defects.length === 0 ? (
          <li className="p-6 text-center text-xs text-muted-foreground">
            No defects match the current filters.
          </li>
        ) : (
          defects.map((d) => (
            <li key={d.id}>
              <button
                data-testid="defect-row"
                onClick={() => onSelect(d.id)}
                className={cn(
                  'flex w-full items-start gap-3 border-b border-border/50 px-3 py-3 text-left transition-colors hover:bg-muted/40',
                  selectedId === d.id && 'bg-primary/10 hover:bg-primary/15',
                )}
              >
                <SeverityBadge level={d.severity} />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium">
                    {d.recommended_action ?? '(no recommended action)'}
                  </p>
                  <p className="mt-1 truncate text-[11px] text-muted-foreground">
                    {d.affected_module_count} module
                    {d.affected_module_count === 1 ? '' : 's'} · status:{' '}
                    {d.status.replace('_', ' ')}
                  </p>
                  <p className="mt-1 text-[11px] font-mono text-foreground">
                    {formatCurrency(d.estimated_annual_loss_usd)}/yr
                  </p>
                </div>
              </button>
            </li>
          ))
        )}
      </ul>
    </div>
  );
}
