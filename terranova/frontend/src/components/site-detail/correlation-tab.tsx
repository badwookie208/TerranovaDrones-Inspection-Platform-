'use client';

import { Activity, AlertTriangle, Clock, Download } from 'lucide-react';
import { toast } from 'sonner';

import { ProductionSparkline } from '@/components/site-detail/production-sparkline';
import { ScadaUploadButton } from '@/components/site-detail/scada-upload-button';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { SeverityBadge } from '@/components/ui/severity-badge';
import {
  useCorrelationQuery,
  type AssetCorrelation,
} from '@/hooks/use-correlation';
import { cn, formatCurrency, formatNumber } from '@/lib/utils';

interface Props {
  siteId: string;
  onSelectDefect: (id: string) => void;
}

export function CorrelationTab({ siteId, onSelectDefect }: Props) {
  const { data, isLoading, error } = useCorrelationQuery(siteId);

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="mx-auto max-w-5xl space-y-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-xl font-semibold">Production correlation</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Drone-detected defects matched against{' '}
              {data?.window_days ?? 30}-day SCADA aggregates. Top of list is
              the highest financial impact.
            </p>
          </div>
          <ScadaUploadButton siteId={siteId} variant="outline" size="sm" />
        </div>

        {isLoading ? (
          <div className="space-y-3">
            {[1, 2, 3].map((i) => (
              <div
                key={i}
                className="h-32 animate-pulse rounded-lg border border-border bg-card/50"
              />
            ))}
          </div>
        ) : error ? (
          <Card className="border-destructive/30 bg-destructive/5">
            <CardContent className="p-4 text-sm text-destructive">
              Couldn&apos;t load correlation: {(error as Error).message}
            </CardContent>
          </Card>
        ) : !data?.has_scada_data ? (
          <EmptyState siteId={siteId} />
        ) : data.assets.length === 0 ? (
          <Card>
            <CardContent className="p-8 text-center text-sm text-muted-foreground">
              SCADA data is loaded but no inverter assets matched. Check that
              your site&apos;s inverter <code>external_id</code> values match the
              <code> inverter_id </code> column in your CSV.
            </CardContent>
          </Card>
        ) : (
          <ul className="space-y-4" role="list">
            {data.assets.map((row) => (
              <CorrelationRow
                key={row.asset_id}
                row={row}
                onSelectDefect={onSelectDefect}
              />
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}


function CorrelationRow({
  row,
  onSelectDefect,
}: {
  row: AssetCorrelation;
  onSelectDefect: (id: string) => void;
}) {
  const underperformanceClass =
    row.underperformance_pct >= 10
      ? 'text-severity-5'
      : row.underperformance_pct >= 5
        ? 'text-severity-4'
        : row.underperformance_pct >= 3
          ? 'text-severity-3'
          : 'text-severity-2';

  const handleExport = () => {
    const lines: string[][] = [
      ['Field', 'Value'],
      ['Asset', row.asset_external_id ?? row.asset_name ?? row.asset_id],
      ['Days observed', String(row.days_observed)],
      ['Avg kW output', row.avg_kw_output.toFixed(2)],
      ['Avg expected kW', row.avg_expected_kw?.toFixed(2) ?? '—'],
      ['Underperformance %', row.underperformance_pct.toFixed(2)],
      ['Underperformance kW', row.underperformance_kw.toFixed(2)],
      ['Finding priority', String(row.finding_priority)],
      ['Finding confidence', row.finding_confidence],
      ['Finding summary', row.finding_summary],
      ['Recommended action', row.recommended_action],
      ['Estimated annual loss USD', row.estimated_annual_loss_usd.toFixed(2)],
      [
        'Payback (months)',
        row.payback_months_estimate?.toString() ?? '—',
      ],
      [
        'Linked defects',
        row.linked_defects.map((d) => `${d.defect_code} sev${d.severity}`).join('; '),
      ],
    ];
    const csv = lines
      .map((r) => r.map((v) => `"${(v ?? '').replace(/"/g, '""')}"`).join(','))
      .join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `work-order-${row.asset_external_id ?? row.asset_id.slice(0, 8)}.csv`;
    link.click();
    URL.revokeObjectURL(url);
    toast.success('Work order exported');
  };

  return (
    <li>
      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0 pb-3">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <Activity
                className={cn('h-4 w-4', underperformanceClass)}
                aria-hidden
              />
              <CardTitle className="text-base">
                {row.asset_external_id ?? row.asset_name ?? row.asset_id.slice(0, 8)}
              </CardTitle>
              <span className={cn('text-xs font-semibold', underperformanceClass)}>
                −{row.underperformance_pct.toFixed(1)}%
              </span>
              <span className="text-xs text-muted-foreground">
                ({row.underperformance_kw.toFixed(1)} kW)
              </span>
            </div>
            <CardDescription className="mt-1 text-xs">
              Priority {row.finding_priority} · confidence {row.finding_confidence}
              {' · '}
              {row.days_observed}d observed
            </CardDescription>
          </div>
          <div className="text-right">
            <p className="font-mono text-sm font-semibold">
              {formatCurrency(row.estimated_annual_loss_usd)}
            </p>
            <p className="text-[11px] uppercase tracking-wider text-muted-foreground">
              annual loss
            </p>
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-[auto_1fr]">
            <ProductionSparkline series={row.daily_series} />
            <div className="space-y-1 text-xs">
              <p className="text-foreground">{row.finding_summary}</p>
              <p className="text-muted-foreground">{row.recommended_action}</p>
              {row.notes.length > 0 ? (
                <ul className="mt-1 ml-4 list-disc text-[11px] text-muted-foreground">
                  {row.notes.map((n) => (
                    <li key={n}>{n}</li>
                  ))}
                </ul>
              ) : null}
            </div>
          </div>

          {row.linked_defects.length > 0 ? (
            <div>
              <p className="mb-2 text-[10px] uppercase tracking-wider text-muted-foreground">
                Linked defects ({row.linked_defects.length})
              </p>
              <div className="flex flex-wrap gap-2">
                {row.linked_defects.slice(0, 12).map((d) => (
                  <button
                    key={d.defect_id}
                    onClick={() => onSelectDefect(d.defect_id)}
                    className="flex items-center gap-2 rounded-md border border-border bg-card px-2 py-1 text-xs hover:bg-muted/40"
                  >
                    {d.thermal_image_url ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={d.thermal_image_url}
                        alt=""
                        className="h-6 w-6 rounded object-cover"
                      />
                    ) : (
                      <span className="flex h-6 w-6 items-center justify-center rounded bg-muted">
                        <AlertTriangle className="h-3 w-3 text-muted-foreground" />
                      </span>
                    )}
                    <SeverityBadge level={d.severity} />
                    <span className="text-muted-foreground">{d.defect_code}</span>
                    <span className="font-mono">
                      {formatNumber(d.affected_modules)}m
                    </span>
                  </button>
                ))}
                {row.linked_defects.length > 12 ? (
                  <span className="self-center text-xs text-muted-foreground">
                    +{row.linked_defects.length - 12} more
                  </span>
                ) : null}
              </div>
            </div>
          ) : (
            <p className="text-xs text-muted-foreground italic">
              No drone-detected defects linked to this asset.
            </p>
          )}

          <div className="flex items-center justify-between border-t border-border pt-3 text-xs">
            <div className="flex items-center gap-3 text-muted-foreground">
              {row.payback_months_estimate ? (
                <span className="flex items-center gap-1">
                  <Clock className="h-3 w-3" />
                  Payback ~{row.payback_months_estimate}mo
                </span>
              ) : null}
              {row.truck_roll_justified ? (
                <span className="text-foreground">Truck roll justified</span>
              ) : (
                <span>Truck roll not justified</span>
              )}
            </div>
            <Button variant="outline" size="sm" onClick={handleExport}>
              <Download className="h-3 w-3" />
              Export work order
            </Button>
          </div>
        </CardContent>
      </Card>
    </li>
  );
}


function EmptyState({ siteId }: { siteId: string }) {
  return (
    <Card className="border-dashed">
      <CardContent className="space-y-3 p-8 text-center">
        <p className="text-sm font-medium">No SCADA data ingested yet.</p>
        <p className="mx-auto max-w-md text-xs text-muted-foreground">
          Upload an inverter / string-level production export to see
          underperformance correlated with drone-detected defects. Supports
          AlsoEnergy, PowerTrack, and any CSV with timestamp / asset id / kW
          columns.
        </p>
        <div className="pt-2">
          <ScadaUploadButton siteId={siteId} />
        </div>
      </CardContent>
    </Card>
  );
}
