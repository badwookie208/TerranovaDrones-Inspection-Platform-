'use client';

import Link from 'next/link';
import { useParams } from 'next/navigation';
import { ArrowLeft, ClipboardList, ExternalLink } from 'lucide-react';

import { DataCard } from '@/components/data-card';
import { InspectionReportsCard } from '@/components/reports/inspection-reports-card';
import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { SeverityBadge } from '@/components/ui/severity-badge';
import { useInspectionQuery } from '@/hooks/use-inspections';
import { useSiteDefectsQuery } from '@/hooks/use-site-detail';
import { useSiteQuery } from '@/hooks/use-sites';
import { formatCurrency, formatDate, formatNumber } from '@/lib/utils';
import { toPublicUrl } from '@/lib/storage-url';

export default function InspectionDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { data: inspection, isLoading } = useInspectionQuery(id);
  const { data: site } = useSiteQuery(inspection?.site_id);
  const { data: defects = [] } = useSiteDefectsQuery(inspection?.site_id);

  const inspectionDefects = defects.filter(
    (d) => d.inspection_id === id,
  );
  const criticalDefects = inspectionDefects.filter((d) => d.severity >= 4);
  const totalAnnualLoss = inspectionDefects.reduce(
    (sum, d) => sum + (d.estimated_annual_loss_usd ?? 0),
    0,
  );

  if (isLoading || !inspection) {
    return (
      <PageShell>
        <div className="h-12 animate-pulse rounded bg-muted" />
      </PageShell>
    );
  }

  return (
    <PageShell>
      <Button asChild variant="ghost" size="sm" className="-ml-3 -mb-3">
        <Link href="/inspections">
          <ArrowLeft className="h-4 w-4" />
          All inspections
        </Link>
      </Button>

      <PageHeader
        title={`Inspection · ${formatDate(inspection.inspection_date)}`}
        description={
          site
            ? `${site.name} · ${inspection.drone_model ?? 'unknown drone'} · ${inspection.pilot_name ?? 'unknown pilot'}`
            : 'Loading…'
        }
        actions={
          site ? (
            <Button asChild variant="outline" size="sm">
              <Link href={`/sites/${site.id}`}>
                Open site
                <ExternalLink className="h-3 w-3" />
              </Link>
            </Button>
          ) : null
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <DataCard
          label="Status"
          value={inspection.status.replace('_', ' ')}
        />
        <DataCard label="Defects" value={formatNumber(inspectionDefects.length)} />
        <DataCard
          label="Critical"
          value={formatNumber(criticalDefects.length)}
          hint="Severity 4–5"
        />
        <DataCard
          label="Annual loss"
          value={formatCurrency(totalAnnualLoss)}
          hint="Est. across this flight"
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-lg">Flight details</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2">
              <dt className="text-muted-foreground">Thermal sensor</dt>
              <dd>{inspection.thermal_sensor ?? '—'}</dd>
              <dt className="text-muted-foreground">RGB sensor</dt>
              <dd>{inspection.rgb_sensor ?? '—'}</dd>
              <dt className="text-muted-foreground">Altitude (AGL)</dt>
              <dd>{inspection.flight_altitude_m ?? '—'} m</dd>
              <dt className="text-muted-foreground">GSD</dt>
              <dd>{inspection.gsd_cm ?? '—'} cm/px</dd>
              <dt className="text-muted-foreground">Ambient temp</dt>
              <dd>{inspection.ambient_temp_c ?? '—'} °C</dd>
              <dt className="text-muted-foreground">Irradiance</dt>
              <dd>{inspection.irradiance_w_m2 ?? '—'} W/m²</dd>
              <dt className="text-muted-foreground">Wind</dt>
              <dd>{inspection.wind_speed_ms ?? '—'} m/s</dd>
              <dt className="text-muted-foreground">Sky</dt>
              <dd>{inspection.sky_conditions ?? '—'}</dd>
            </dl>
            {(inspection.orthomosaic_thermal_url ||
              inspection.orthomosaic_rgb_url) && (
              <div className="pt-2">
                <p className="mb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
                  Orthomosaics
                </p>
                <ul className="space-y-1 text-xs">
                  {inspection.orthomosaic_thermal_url ? (
                    <li>
                      <span className="text-muted-foreground">Thermal:</span>{' '}
                      <a
                        href={
                          toPublicUrl(inspection.orthomosaic_thermal_url) ?? '#'
                        }
                        target="_blank"
                        rel="noopener noreferrer"
                        className="font-mono break-all hover:underline"
                      >
                        {inspection.orthomosaic_thermal_url}
                      </a>
                    </li>
                  ) : null}
                  {inspection.orthomosaic_rgb_url ? (
                    <li>
                      <span className="text-muted-foreground">RGB:</span>{' '}
                      <a
                        href={
                          toPublicUrl(inspection.orthomosaic_rgb_url) ?? '#'
                        }
                        target="_blank"
                        rel="noopener noreferrer"
                        className="font-mono break-all hover:underline"
                      >
                        {inspection.orthomosaic_rgb_url}
                      </a>
                    </li>
                  ) : null}
                </ul>
              </div>
            )}
          </CardContent>
        </Card>

        <InspectionReportsCard
          inspection={{
            id: inspection.id,
            site_id: inspection.site_id,
            inspection_date: inspection.inspection_date,
            status: inspection.status,
            drone_model: inspection.drone_model,
            pilot_name: inspection.pilot_name,
          }}
        />
      </div>

      <Card>
        <CardHeader className="border-b">
          <div className="flex items-center justify-between">
            <CardTitle className="text-lg flex items-center gap-2">
              <ClipboardList className="h-4 w-4" />
              Defects from this flight
            </CardTitle>
            <span className="text-xs text-muted-foreground">
              {inspectionDefects.length} total · {criticalDefects.length}{' '}
              critical
            </span>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {inspectionDefects.length === 0 ? (
            <p className="p-6 text-center text-sm text-muted-foreground">
              No defects detected on this flight.
            </p>
          ) : (
            <ul className="divide-y divide-border/60">
              {[...inspectionDefects]
                .sort((a, b) => b.severity - a.severity)
                .slice(0, 50)
                .map((d) => (
                  <li
                    key={d.id}
                    className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-muted/30"
                  >
                    <div className="flex items-center gap-3 min-w-0 flex-1">
                      <SeverityBadge level={d.severity} />
                      <Link
                        href={`/defects/${d.id}`}
                        className="truncate text-sm font-medium hover:underline"
                      >
                        {d.recommended_action ?? '(no recommended action)'}
                      </Link>
                    </div>
                    <div className="flex items-center gap-4 text-xs">
                      <span className="text-muted-foreground">
                        {d.affected_module_count}m
                      </span>
                      <span className="font-mono">
                        {formatCurrency(d.estimated_annual_loss_usd)}
                      </span>
                      <span className="capitalize text-muted-foreground">
                        {d.status.replace('_', ' ')}
                      </span>
                    </div>
                  </li>
                ))}
            </ul>
          )}
          {inspectionDefects.length > 50 ? (
            <p className="border-t p-3 text-center text-xs text-muted-foreground">
              Showing top 50 by severity.{' '}
              <Link
                href={`/sites/${inspection.site_id}`}
                className="underline hover:text-foreground"
              >
                Open the site map for the full list and the slide-over view.
              </Link>
            </p>
          ) : null}
        </CardContent>
      </Card>
    </PageShell>
  );
}
