/** Year-over-year trend panel for a single site (G5).
 *
 * Mirrors the operator-side PDF panel (PRs #89-91 + #93):
 *   - Delta cards (latest vs previous): defect count, $/yr, critical count.
 *   - Inline SVG sparkline of defect count over time (3+ runs only).
 *   - Historical table: one row per processed inspection.
 *
 * NODE_ENV-gated empty + error states per the customer-frontend pattern
 * (see #156 + #168).
 */
'use client';

import { TrendingDown, TrendingUp, Minus } from 'lucide-react';

import { useSiteYoyQuery, type YoYDelta, type YoYInspectionPoint } from '@/hooks/use-site-yoy';
import { cn, formatCurrency, formatDate, formatNumber } from '@/lib/utils';

import { YoySparkline } from './yoy-sparkline';

interface Props {
  siteId: string;
}

export function YoyPanel({ siteId }: Props) {
  const { data, isLoading, error } = useSiteYoyQuery(siteId);

  if (isLoading) return <LoadingState />;
  if (error) return <LoadError />;
  if (!data) return null;
  if (data.inspections.length === 0) return <EmptyState />;
  const first = data.inspections[0];
  if (data.inspections.length === 1 && first) {
    return <FirstInspectionState point={first} />;
  }

  return (
    <div
      className="mx-auto max-w-4xl space-y-6 p-6"
      data-testid="yoy-panel"
    >
      <header>
        <h2 className="text-lg font-semibold">Year-over-year trend</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Latest inspection compared to the previous one. Trend over all
          processed inspections.
        </p>
      </header>

      {data.delta ? <DeltaCards delta={data.delta} /> : null}

      <SparklineCard inspections={data.inspections} />

      <HistoryTable inspections={data.inspections} />
    </div>
  );
}

function DeltaCards({ delta }: { delta: YoYDelta }) {
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
      <DeltaCard
        label="Defects"
        change={delta.defect_count_change}
        pctChange={delta.defect_count_pct_change}
        worseIsHigher
        formatter={(v) => formatNumber(v)}
      />
      <DeltaCard
        label="Annual loss"
        change={delta.estimated_annual_loss_change_usd}
        pctChange={delta.estimated_annual_loss_pct_change}
        worseIsHigher
        formatter={(v) => formatCurrency(v)}
      />
      <DeltaCard
        label="Critical defects (sev ≥ 4)"
        change={delta.critical_count_change}
        pctChange={null}
        worseIsHigher
        formatter={(v) => formatNumber(v)}
      />
    </div>
  );
}

function DeltaCard({
  label,
  change,
  pctChange,
  worseIsHigher,
  formatter,
}: {
  label: string;
  change: number;
  pctChange: number | null;
  worseIsHigher: boolean;
  formatter: (v: number) => string;
}) {
  const isZero = change === 0;
  const isWorse = worseIsHigher ? change > 0 : change < 0;
  const Icon = isZero ? Minus : isWorse ? TrendingUp : TrendingDown;
  const colorClass = isZero
    ? 'text-muted-foreground'
    : isWorse
      ? 'text-severity-5'
      : 'text-emerald-600 dark:text-emerald-400';

  const sign = change > 0 ? '+' : '';
  return (
    <div
      className="rounded-lg border border-border bg-card p-4 shadow-sm"
      data-testid={`yoy-delta-card-${label.toLowerCase().replace(/\s+/g, '-').replace(/[^a-z-]/g, '')}`}
    >
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <div className={cn('mt-1 flex items-baseline gap-2', colorClass)}>
        <Icon className="h-4 w-4 shrink-0" aria-hidden />
        <span className="text-2xl font-semibold">
          {sign}
          {formatter(change)}
        </span>
        {pctChange !== null ? (
          <span className="text-xs">
            ({sign}
            {pctChange.toFixed(1)}%)
          </span>
        ) : null}
      </div>
      <p className="mt-1 text-[11px] text-muted-foreground">vs previous inspection</p>
    </div>
  );
}

function SparklineCard({
  inspections,
}: {
  inspections: YoYInspectionPoint[];
}) {
  const series = inspections.map((p) => ({
    value: p.defect_count,
    label: formatDate(p.inspection_date),
  }));
  return (
    <div className="rounded-lg border border-border bg-card p-4 shadow-sm">
      <div className="flex items-center justify-between">
        <p className="text-xs font-medium text-muted-foreground">
          Defect count over time
        </p>
        <p className="text-[11px] text-muted-foreground">
          {inspections.length} inspection{inspections.length === 1 ? '' : 's'}
        </p>
      </div>
      <div className="mt-3 flex justify-center">
        <YoySparkline
          series={series}
          ariaLabel="Defect count per processed inspection over time"
        />
      </div>
    </div>
  );
}

function HistoryTable({
  inspections,
}: {
  inspections: YoYInspectionPoint[];
}) {
  // Reverse so the most-recent appears first in the table (easier to scan).
  const rows = [...inspections].reverse();
  return (
    <div className="rounded-lg border border-border bg-card shadow-sm">
      <table className="w-full text-sm" data-testid="yoy-history-table">
        <thead className="border-b border-border bg-muted/30 text-xs uppercase text-muted-foreground">
          <tr>
            <th className="px-4 py-2 text-left font-medium">Inspection date</th>
            <th className="px-4 py-2 text-right font-medium">Defects</th>
            <th className="px-4 py-2 text-right font-medium">Critical (≥ sev 4)</th>
            <th className="px-4 py-2 text-right font-medium">Annual loss</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((p) => (
            <tr key={p.inspection_id} className="border-b border-border/50 last:border-0">
              <td className="px-4 py-2">{formatDate(p.inspection_date)}</td>
              <td className="px-4 py-2 text-right tabular-nums">
                {formatNumber(p.defect_count)}
              </td>
              <td className="px-4 py-2 text-right tabular-nums">
                {formatNumber(p.critical_count)}
              </td>
              <td className="px-4 py-2 text-right tabular-nums">
                {formatCurrency(p.estimated_annual_loss_usd)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function LoadingState() {
  return (
    <div
      className="flex items-center justify-center p-12 text-sm text-muted-foreground"
      data-testid="yoy-loading"
    >
      Loading trend…
    </div>
  );
}

function LoadError() {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div
      className="m-6 rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive"
      data-testid="yoy-error"
    >
      {isDev
        ? 'Failed to load YoY trend. Check the backend is running and AUTH_DEV_BYPASS is on.'
        : "We couldn't load the trend for this site. Please try again, or contact your inspection coordinator if this persists."}
    </div>
  );
}

function EmptyState() {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div
      className="m-6 rounded-lg border border-dashed border-border bg-card/40 p-12 text-center text-sm text-muted-foreground"
      data-testid="yoy-empty"
    >
      {isDev ? (
        <>
          No processed inspections yet. Seed one via the ingestion pipeline
          to populate this view.
        </>
      ) : (
        <>
          No processed inspections yet for this site. The trend will appear
          here once your inspection coordinator processes the first flight.
        </>
      )}
    </div>
  );
}

function FirstInspectionState({ point }: { point: YoYInspectionPoint }) {
  return (
    <div
      className="m-6 rounded-lg border border-border bg-card/40 p-8 text-center"
      data-testid="yoy-first-inspection"
    >
      <p className="text-sm font-medium">First inspection at this site</p>
      <p className="mt-1 text-xs text-muted-foreground">
        Trend comparisons appear after the second inspection. Baseline so far:
      </p>
      <div className="mt-4 grid grid-cols-3 gap-4 text-left">
        <BaselineCell label="Defects" value={formatNumber(point.defect_count)} />
        <BaselineCell
          label="Critical (≥ sev 4)"
          value={formatNumber(point.critical_count)}
        />
        <BaselineCell
          label="Annual loss"
          value={formatCurrency(point.estimated_annual_loss_usd)}
        />
      </div>
      <p className="mt-4 text-[11px] text-muted-foreground">
        Inspected {formatDate(point.inspection_date)}
      </p>
    </div>
  );
}

function BaselineCell({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-md border border-border bg-card p-3 shadow-sm">
      <p className="text-[11px] text-muted-foreground">{label}</p>
      <p className="mt-1 text-lg font-semibold tabular-nums">{value}</p>
    </div>
  );
}
