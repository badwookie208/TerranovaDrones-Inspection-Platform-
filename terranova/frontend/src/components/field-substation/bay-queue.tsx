'use client';

import { cn } from '@/lib/utils';
import type { BayAsset, SubstationDefect } from '@/hooks/use-substations';

/**
 * Field-tablet bay queue (G1.ε). List of bays sorted by max-severity
 * descending. Tap a bay row to expand its defects in the right panel.
 *
 * The max-severity computation happens client-side so this component
 * is stateless w.r.t. the sort; the page-level `sortBaysBySeverity`
 * decides ordering and this component just renders.
 */
export function BayQueue({
  bays,
  defects,
  selectedBayId,
  onSelect,
}: {
  bays: readonly BayAsset[];
  defects: readonly SubstationDefect[];
  selectedBayId: string | null;
  onSelect: (id: string) => void;
}) {
  const countsByBay = new Map<string, { count: number; max: number }>();
  for (const d of defects) {
    if (d.asset_id === null) continue;
    const prev = countsByBay.get(d.asset_id) ?? { count: 0, max: 0 };
    countsByBay.set(d.asset_id, {
      count: prev.count + 1,
      max: Math.max(prev.max, d.severity),
    });
  }

  if (bays.length === 0) {
    return (
      <aside
        className="border-r border-border bg-card p-4 text-sm lg:overflow-y-auto"
        aria-label="Bay queue"
      >
        <p className="text-muted-foreground">
          No bays scaffolded for this substation yet. Ask your inspection
          coordinator to create the bay assets before walking.
        </p>
      </aside>
    );
  }

  return (
    <aside
      className="border-r border-border bg-card lg:overflow-y-auto"
      aria-label="Bay queue"
    >
      <ul className="divide-y divide-border">
        {bays.map((bay) => {
          const stats = countsByBay.get(bay.id) ?? { count: 0, max: 0 };
          const selected = bay.id === selectedBayId;
          return (
            <li key={bay.id}>
              <button
                type="button"
                onClick={() => onSelect(bay.id)}
                className={cn(
                  'flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition',
                  selected
                    ? 'bg-primary/10 text-foreground'
                    : 'hover:bg-secondary/50 text-foreground',
                )}
              >
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-medium">
                    {bay.external_id ?? bay.name ?? '(unnamed bay)'}
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {stats.count === 0
                      ? 'No defects'
                      : `${stats.count} defect${stats.count === 1 ? '' : 's'}`}
                  </div>
                </div>
                {stats.count > 0 ? <SeverityBadge severity={stats.max} /> : null}
              </button>
            </li>
          );
        })}
      </ul>
    </aside>
  );
}

const SEVERITY_LABELS: Record<number, string> = {
  1: 'INFO',
  2: 'LOW',
  3: 'MED',
  4: 'HIGH',
  5: 'CRIT',
};

const SEVERITY_COLORS: Record<number, string> = {
  1: 'bg-blue-100 text-blue-900',
  2: 'bg-slate-100 text-slate-900',
  3: 'bg-amber-100 text-amber-900',
  4: 'bg-orange-100 text-orange-900',
  5: 'bg-red-100 text-red-900',
};

function SeverityBadge({ severity }: { severity: number }) {
  const label = SEVERITY_LABELS[severity] ?? `s${severity}`;
  const color = SEVERITY_COLORS[severity] ?? 'bg-muted';
  return (
    <span
      className={cn(
        'inline-flex shrink-0 items-center rounded-md px-2 py-0.5 text-xs font-medium',
        color,
      )}
    >
      {label}
    </span>
  );
}
