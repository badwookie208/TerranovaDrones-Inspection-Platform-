'use client';

import Link from 'next/link';
import { useMemo, useState } from 'react';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useInspectionsListQuery } from '@/hooks/use-inspections';
import { useSitesQuery } from '@/hooks/use-sites';
import { cn, formatDate, formatNumber } from '@/lib/utils';

export default function InspectionsListPage() {
  const { data: inspections = [], isLoading, error } = useInspectionsListQuery();
  const { data: sitesData } = useSitesQuery();
  const sitesById = useMemo(() => {
    const map = new Map<string, string>();
    (sitesData?.items ?? []).forEach((s) => map.set(s.id, s.name));
    return map;
  }, [sitesData]);

  const [search, setSearch] = useState('');
  // Lifecycle filter: commissioning (IEC 62446-1 acceptance) vs routine O&M.
  const [typeFilter, setTypeFilter] = useState<'all' | 'routine' | 'post_commissioning'>(
    'all',
  );

  const filtered = useMemo(() => {
    const q = search.toLowerCase().trim();
    let list = [...inspections].sort(
      (a, b) =>
        new Date(b.inspection_date).getTime() -
        new Date(a.inspection_date).getTime(),
    );
    if (typeFilter !== 'all') {
      list = list.filter((i) => i.inspection_type === typeFilter);
    }
    if (!q) return list;
    return list.filter((i) => {
      const siteName = sitesById.get(i.site_id) ?? '';
      return (
        siteName.toLowerCase().includes(q) ||
        i.status.toLowerCase().includes(q) ||
        (i.drone_model ?? '').toLowerCase().includes(q) ||
        (i.pilot_name ?? '').toLowerCase().includes(q)
      );
    });
  }, [inspections, search, sitesById, typeFilter]);

  const TYPE_FILTERS: Array<{ value: typeof typeFilter; label: string }> = [
    { value: 'all', label: 'All' },
    { value: 'routine', label: 'Routine' },
    { value: 'post_commissioning', label: 'Commissioning' },
  ];

  return (
    <PageShell>
      <PageHeader
        title="Inspections"
        description="Every drone flight, its processing status, and a roll-up of defects + reports."
      />

      <div className="flex flex-wrap items-center gap-2">
        <Input
          placeholder="Filter by site, status, drone, pilot…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="max-w-sm"
        />
        <div className="flex gap-1" role="tablist" aria-label="Filter by type">
          {TYPE_FILTERS.map((f) => (
            <button
              key={f.value}
              type="button"
              role="tab"
              aria-selected={typeFilter === f.value}
              onClick={() => setTypeFilter(f.value)}
              className={cn(
                'rounded-full border px-3 py-1 text-xs transition-colors',
                typeFilter === f.value
                  ? 'border-primary bg-primary text-primary-foreground'
                  : 'border-border text-muted-foreground hover:bg-secondary/60',
              )}
            >
              {f.label}
            </button>
          ))}
        </div>
        <span className="text-xs text-muted-foreground">
          {filtered.length}
          {inspections.length !== filtered.length ? ` of ${inspections.length}` : ''}
        </span>
      </div>

      {isLoading ? (
        <div className="space-y-2">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-12 animate-pulse rounded bg-muted" />
          ))}
        </div>
      ) : error ? (
        <div className="rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">
          {(error as Error).message}
        </div>
      ) : filtered.length === 0 ? (
        <InspectionsEmptyState />
      ) : (
        <div className="rounded-lg border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Date</TableHead>
                <TableHead>Site</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Drone / Pilot</TableHead>
                <TableHead className="text-right">Defects</TableHead>
                <TableHead className="text-right">Critical</TableHead>
                <TableHead className="text-right">Reports</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filtered.map((i) => {
                const siteName = sitesById.get(i.site_id) ?? i.site_id.slice(0, 8);
                return (
                  <TableRow key={i.id}>
                    <TableCell>
                      <Link
                        href={`/inspections/${i.id}`}
                        className="font-medium hover:underline"
                      >
                        {formatDate(i.inspection_date)}
                      </Link>
                    </TableCell>
                    <TableCell>
                      <Link
                        href={`/sites/${i.site_id}`}
                        className="text-muted-foreground hover:underline"
                      >
                        {siteName}
                      </Link>
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap items-center gap-1">
                        <StatusBadge status={i.status} />
                        {i.inspection_type === 'post_commissioning' ? (
                          <Badge
                            variant="outline"
                            className="text-[10px] uppercase tracking-wider"
                            data-testid={`commissioning-badge-${i.id}`}
                          >
                            Commissioning
                          </Badge>
                        ) : null}
                      </div>
                    </TableCell>
                    <TableCell className="text-muted-foreground text-xs">
                      <div>{i.drone_model ?? '—'}</div>
                      <div className="opacity-70">{i.pilot_name ?? '—'}</div>
                    </TableCell>
                    <TableCell className="text-right font-mono text-sm">
                      {formatNumber(i.defect_count)}
                    </TableCell>
                    <TableCell
                      className={cn(
                        'text-right font-mono text-sm',
                        (i.critical_defect_count ?? 0) > 0 && 'text-severity-5 font-semibold',
                      )}
                    >
                      {formatNumber(i.critical_defect_count)}
                    </TableCell>
                    <TableCell className="text-right font-mono text-sm">
                      {formatNumber(i.report_count)}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}
    </PageShell>
  );
}

/**
 * Empty-state card rendered when the customer has zero inspections
 * recorded. Branches on NODE_ENV: dev path quotes the seed CLI for
 * local-dev convenience; prod path frames the empty state from the
 * customer's vantage point ("your inspection coordinator will surface
 * them here"). Resolved 2026-06-15 frontend-rendered polish cycle —
 * pre-polish the dev hint shipped to customers.
 */
function InspectionsEmptyState() {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div className="rounded-lg border border-dashed border-border bg-card/40 p-12 text-center text-sm text-muted-foreground">
      {isDev ? (
        <>
          No inspections yet. Run <code>python -m app.scripts.seed_dev</code>{' '}
          to seed the demo dataset, or use <code>terranova-ingest</code>.
        </>
      ) : (
        <>
          No inspections recorded yet. Your inspection coordinator will
          surface them here as flights complete and process. Check{' '}
          <a href="/help" className="underline">
            Help
          </a>{' '}
          if you expected to see data already.
        </>
      )}
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
  const variant: 'default' | 'secondary' | 'destructive' | 'outline' =
    status === 'processed' || status === 'delivered'
      ? 'default'
      : status === 'failed'
        ? 'destructive'
        : 'secondary';
  return (
    <Badge variant={variant} className="text-[10px] uppercase tracking-wider">
      {status.replace('_', ' ')}
    </Badge>
  );
}
