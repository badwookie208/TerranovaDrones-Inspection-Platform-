'use client';

import { ChevronLeft, ChevronRight, Search } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { SeverityBadge } from '@/components/ui/severity-badge';
import { cn, formatCurrency } from '@/lib/utils';
import type { DefectRead } from '@/hooks/use-site-detail';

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
  if (collapsed) {
    // Collapsed: a thin vertical strip beside the map on desktop, a short
    // horizontal bar above it when stacked. `w-10 h-full` would otherwise be a
    // 40px column running the whole page height on a phone.
    return (
      <div className="flex h-10 w-full shrink-0 flex-row items-center border-b border-border bg-card lg:h-full lg:w-10 lg:flex-col lg:border-b-0 lg:border-r">
        <Button
          variant="ghost"
          size="icon"
          onClick={onToggleCollapsed}
          aria-label="Expand defect list"
          className="mt-2"
        >
          <ChevronRight className="h-4 w-4" />
        </Button>
        <div className="mt-4 text-[10px] [writing-mode:vertical-rl] text-muted-foreground">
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
        </span>
        <Button
          variant="ghost"
          size="icon"
          onClick={onToggleCollapsed}
          aria-label="Collapse defect list"
        >
          <ChevronLeft className="h-4 w-4" />
        </Button>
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
        <div className="relative">
          <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search action / notes…"
            className="pl-7 h-8 text-xs"
            aria-label="Search defects"
          />
        </div>

        <div>
          <p className="mb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
            Severity
          </p>
          <div className="flex flex-wrap gap-1">
            {[5, 4, 3, 2, 1].map((s) => (
              <button
                key={s}
                onClick={() => onSeverityToggle(s)}
                className={cn(
                  'rounded-full border px-2 py-0.5 text-[11px]',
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
          <div className="flex flex-wrap gap-1">
            {STATUSES.map((st) => (
              <button
                key={st}
                onClick={() => onStatusToggle(st)}
                className={cn(
                  'rounded-full border px-2 py-0.5 text-[11px] capitalize',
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

      <ul className="flex-1 overflow-y-auto" role="list">
        {defects.length === 0 ? (
          <li className="p-6 text-center text-xs text-muted-foreground">
            No defects match the current filters.
          </li>
        ) : (
          defects.map((d) => (
            <li key={d.id}>
              <button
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
