'use client';

import { useParams } from 'next/navigation';
import { useMemo } from 'react';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useSiteQuery } from '@/hooks/use-sites';
import {
  useSubstationDefectsQuery,
  type SubstationDefect,
} from '@/hooks/use-substations';

/**
 * Substation detail page — flat defect list focused on bay-level
 * inspection findings + NERC CIP gating signal. Backend role-gates
 * defect visibility at read time (G1.γ.1) so viewers see only NULL
 * or 'public' classified defects, admins + analysts see everything.
 *
 * Different from /sites/[id] which is map+lasso focused for solar
 * polygon-and-marker workflow. Substation operators work bay-by-bay,
 * not polygon-by-polygon, so this layout omits the map surface.
 */
export default function SubstationDetailPage() {
  const { id } = useParams<{ id: string }>();
  const siteId = id;

  const { data: site, isLoading: siteLoading } = useSiteQuery(siteId);
  const {
    data: defects = [],
    isLoading: defectsLoading,
  } = useSubstationDefectsQuery(siteId);

  const sortedDefects = useMemo(
    () => [...defects].sort((a, b) => b.severity - a.severity),
    [defects],
  );

  return (
    <PageShell>
      <PageHeader
        title={site?.name ?? (siteLoading ? 'Loading…' : 'Substation')}
        description={site?.location_text ?? undefined}
      />

      {site ? (
        <div className="flex flex-wrap items-center gap-4 rounded-lg border bg-card p-4 text-sm">
          <div>
            <span className="text-xs uppercase tracking-wide text-muted-foreground">
              NERC CIP
            </span>
            <div className="mt-1">
              <NercCipBadge value={site.nerc_cip_classification} />
            </div>
          </div>
          <div className="ml-auto text-xs text-muted-foreground">
            {defects.length} defect{defects.length === 1 ? '' : 's'} visible
          </div>
        </div>
      ) : null}

      {defectsLoading ? (
        <DefectsSkeleton />
      ) : sortedDefects.length === 0 ? (
        <EmptyDefects />
      ) : (
        <div className="rounded-lg border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Severity</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>NERC CIP</TableHead>
                <TableHead>ΔT (°C)</TableHead>
                <TableHead>Confidence</TableHead>
                <TableHead>Recommended action</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {sortedDefects.map((d: SubstationDefect) => (
                <TableRow key={d.id}>
                  <TableCell>
                    <SeverityBadge severity={d.severity} />
                  </TableCell>
                  <TableCell className="text-muted-foreground">{d.status}</TableCell>
                  <TableCell>
                    <NercCipBadge value={d.nerc_cip_classification} />
                  </TableCell>
                  <TableCell>
                    {d.delta_temp_c != null ? d.delta_temp_c.toFixed(1) : '—'}
                  </TableCell>
                  <TableCell>
                    {d.confidence != null ? `${Math.round(d.confidence * 100)}%` : '—'}
                  </TableCell>
                  <TableCell className="text-muted-foreground">
                    {d.recommended_action ?? '—'}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </PageShell>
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
  1: 'bg-blue-100 text-blue-900 dark:bg-blue-900/30 dark:text-blue-200',
  2: 'bg-slate-100 text-slate-900 dark:bg-slate-900/30 dark:text-slate-200',
  3: 'bg-amber-100 text-amber-900 dark:bg-amber-900/30 dark:text-amber-200',
  4: 'bg-orange-100 text-orange-900 dark:bg-orange-900/30 dark:text-orange-200',
  5: 'bg-red-100 text-red-900 dark:bg-red-900/30 dark:text-red-200',
};

function SeverityBadge({ severity }: { severity: number }) {
  const label = SEVERITY_LABELS[severity] ?? `s${severity}`;
  const color = SEVERITY_COLORS[severity] ?? 'bg-muted';
  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium ${color}`}
    >
      {label}
    </span>
  );
}

function NercCipBadge({ value }: { value: string | null }) {
  if (value === null) {
    return <span className="text-xs text-muted-foreground">—</span>;
  }
  const colors: Record<string, string> = {
    public: 'bg-green-100 text-green-900 dark:bg-green-900/30 dark:text-green-200',
    BCSI: 'bg-amber-100 text-amber-900 dark:bg-amber-900/30 dark:text-amber-200',
    CEII: 'bg-amber-100 text-amber-900 dark:bg-amber-900/30 dark:text-amber-200',
    unknown: 'bg-muted text-muted-foreground',
  };
  const color = colors[value] ?? colors.unknown;
  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium ${color}`}
    >
      {value}
    </span>
  );
}

function DefectsSkeleton() {
  return (
    <div className="rounded-lg border bg-card">
      {[1, 2, 3].map((i) => (
        <div
          key={i}
          className="flex h-14 animate-pulse items-center gap-6 border-b border-border px-4 last:border-b-0"
        >
          <div className="h-3 w-12 rounded bg-muted" />
          <div className="h-3 w-16 rounded bg-muted" />
          <div className="h-3 w-12 rounded bg-muted" />
        </div>
      ))}
    </div>
  );
}

function EmptyDefects() {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div className="rounded-lg border border-dashed border-border bg-card/40 p-12 text-center">
      <p className="text-sm font-medium">No defects to show.</p>
      {isDev ? (
        <p className="mt-2 text-xs text-muted-foreground">
          The substation has either no inspections processed, or the
          backend role-gate is hiding all defects (viewers see only
          NULL/public classified).
        </p>
      ) : (
        <p className="mt-2 text-xs text-muted-foreground">
          As your inspection coordinator processes flights for this
          substation, defects will appear here.
        </p>
      )}
    </div>
  );
}
