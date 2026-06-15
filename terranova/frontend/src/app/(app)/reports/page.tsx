'use client';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { InspectionReportsCard } from '@/components/reports/inspection-reports-card';
import { useAllInspectionsQuery } from '@/hooks/use-reports';

export default function ReportsPage() {
  const { data: inspections = [], isLoading, error } = useAllInspectionsQuery();

  const sorted = [...inspections].sort(
    (a, b) =>
      new Date(b.inspection_date).getTime() -
      new Date(a.inspection_date).getTime(),
  );

  return (
    <PageShell>
      <PageHeader
        title="Reports"
        description="Generate immutable PDF reports per inspection. Each generation creates a new version."
      />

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
        <div className="rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">
          {(error as Error).message}
        </div>
      ) : sorted.length === 0 ? (
        <ReportsEmptyState />
      ) : (
        <ul className="space-y-4" role="list">
          {sorted.map((insp) => (
            <li key={insp.id}>
              <InspectionReportsCard inspection={insp} />
            </li>
          ))}
        </ul>
      )}
    </PageShell>
  );
}

/**
 * Empty-state card rendered when no inspections (and therefore no
 * reports) exist. Branches on NODE_ENV: dev quotes the seed CLI;
 * prod frames it from the customer's vantage point. Same pattern as
 * `InspectionsEmptyState` + `DashboardLoadError` + `ReportEmbedFallback`
 * — every customer-facing fallback in this app should gate
 * developer-vocabulary copy behind NODE_ENV. Resolved 2026-06-15
 * frontend-rendered polish cycle.
 */
function ReportsEmptyState() {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div className="rounded-lg border border-dashed border-border bg-card/40 p-12 text-center text-sm text-muted-foreground">
      {isDev ? (
        <>
          No inspections yet. Run the demo seed and then{' '}
          <code>terranova-ingest</code> to land an inspection.
        </>
      ) : (
        <>
          No reports available yet. Reports are generated automatically once
          your inspection coordinator processes a flight; they&apos;ll appear
          here as they land.
        </>
      )}
    </div>
  );
}
