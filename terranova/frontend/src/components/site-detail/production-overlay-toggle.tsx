'use client';

import { Activity } from 'lucide-react';

import { cn, formatCurrency } from '@/lib/utils';

export interface OverlaySummaryRow {
  label: string;
  pct: number;
  loss: number;
}

interface Props {
  on: boolean;
  onToggle: () => void;
  summary: OverlaySummaryRow[] | null;
  hasScada: boolean;
  /**
   * `panel` — the floating map-overlay box used at `lg` and above. Unchanged.
   * `plain` — a 44px row for the mobile options sheet.
   *
   * Lifted out of the site-detail page so both breakpoints render the SAME
   * empty-state wording. "No underperforming assets" and "no SCADA uploaded"
   * mean very different things to an O&M crew, and a second hand-copied
   * version of that branch is exactly how one of them quietly becomes wrong.
   */
  variant?: 'panel' | 'plain';
}

function SummaryBody({
  on,
  summary,
  hasScada,
  className,
}: {
  on: boolean;
  summary: OverlaySummaryRow[] | null;
  hasScada: boolean;
  className?: string;
}) {
  if (!on) return null;
  if (summary && summary.length > 0) {
    return (
      <ul className={cn('space-y-1 text-[11px]', className)}>
        {summary.slice(0, 6).map((s) => (
          <li key={s.label} className="flex items-center justify-between gap-2">
            <span className="truncate">{s.label}</span>
            <span className="font-mono text-severity-5">−{s.pct.toFixed(1)}%</span>
            <span className="font-mono text-muted-foreground">
              {formatCurrency(s.loss)}/yr
            </span>
          </li>
        ))}
      </ul>
    );
  }
  return (
    <p className={cn('text-[10px] text-muted-foreground', className)}>
      {hasScada
        ? 'No underperforming assets in the 30-day window.'
        : 'No SCADA data uploaded yet — switch to the Correlation tab to load.'}
    </p>
  );
}

export function ProductionOverlayToggle({
  on,
  onToggle,
  summary,
  hasScada,
  variant = 'panel',
}: Props) {
  if (variant === 'plain') {
    return (
      <div>
        <button
          onClick={onToggle}
          className="flex min-h-11 w-full items-center justify-between gap-3 rounded-md border border-border px-3 text-sm font-medium"
          aria-pressed={on}
        >
          <span className="flex items-center gap-2">
            <Activity className="h-4 w-4" />
            Production overlay
          </span>
          <span
            className={cn(
              'rounded px-2 py-0.5 text-[11px] font-semibold',
              on
                ? 'bg-primary text-primary-foreground'
                : 'bg-muted text-muted-foreground',
            )}
          >
            {on ? 'ON' : 'OFF'}
          </span>
        </button>
        <SummaryBody
          on={on}
          summary={summary}
          hasScada={hasScada}
          className="mt-2 px-1"
        />
      </div>
    );
  }

  return (
    <div className="rounded-md border border-border/60 bg-background/80 p-2 backdrop-blur shadow-sm">
      <button
        onClick={onToggle}
        className="flex w-full items-center justify-between gap-2 text-xs font-medium"
        aria-pressed={on}
      >
        <span className="flex items-center gap-1">
          <Activity className="h-3 w-3" />
          Production overlay
        </span>
        <span
          className={cn(
            'rounded px-1.5 py-0.5 text-[10px]',
            on
              ? 'bg-primary text-primary-foreground'
              : 'bg-muted text-muted-foreground',
          )}
        >
          {on ? 'ON' : 'OFF'}
        </span>
      </button>
      <SummaryBody
        on={on}
        summary={summary}
        hasScada={hasScada}
        className="mt-2 border-t border-border/40 pt-2"
      />
    </div>
  );
}
