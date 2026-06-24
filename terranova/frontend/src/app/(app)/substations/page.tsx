'use client';

import Link from 'next/link';
import { useMemo, useState } from 'react';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Input } from '@/components/ui/input';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useSubstationsListQuery } from '@/hooks/use-substations';
import type { SiteRead } from '@/hooks/use-sites';

/**
 * Substations list — parallel to /sites but vertical-filtered to
 * `substation` and surfacing NERC CIP classification as a primary
 * column. Solar sites have their own surface at /sites (per the G1.γ.2
 * sites-overlap decision).
 */
export default function SubstationsPage() {
  const { data = [], isLoading, error } = useSubstationsListQuery();
  const [search, setSearch] = useState('');

  const filtered = useMemo(() => {
    const q = search.toLowerCase().trim();
    return q
      ? data.filter(
          (s) =>
            s.name.toLowerCase().includes(q) ||
            (s.location_text ?? '').toLowerCase().includes(q),
        )
      : data;
  }, [data, search]);

  return (
    <PageShell>
      <PageHeader
        title="Substations"
        description="Substation inspections in your portfolio. Bay-level defect findings + NERC CIP classification per site."
      />

      <div className="flex items-center gap-2">
        <Input
          placeholder="Filter by name or location…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="max-w-sm"
        />
        <span className="text-xs text-muted-foreground">
          {filtered.length} of {data.length}
        </span>
      </div>

      {isLoading ? (
        <SubstationsSkeleton />
      ) : error ? (
        <ErrorState />
      ) : filtered.length === 0 ? (
        <EmptyState />
      ) : (
        <div className="rounded-lg border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Location</TableHead>
                <TableHead>NERC CIP</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filtered.map((s: SiteRead) => (
                <TableRow key={s.id}>
                  <TableCell>
                    <Link
                      href={`/substations/${s.id}`}
                      className="font-medium hover:underline"
                    >
                      {s.name}
                    </Link>
                  </TableCell>
                  <TableCell className="text-muted-foreground">
                    {s.location_text ?? '—'}
                  </TableCell>
                  <TableCell>
                    <NercCipBadge value={s.nerc_cip_classification} />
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

function SubstationsSkeleton() {
  return (
    <div className="rounded-lg border bg-card">
      {[1, 2, 3].map((i) => (
        <div
          key={i}
          className="flex h-14 animate-pulse items-center gap-6 border-b border-border px-4 last:border-b-0"
        >
          <div className="h-3 w-40 rounded bg-muted" />
          <div className="h-3 w-24 rounded bg-muted" />
          <div className="h-3 w-12 rounded bg-muted" />
        </div>
      ))}
    </div>
  );
}

function ErrorState() {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div className="rounded-lg border border-destructive/30 bg-destructive/5 p-6 text-sm text-destructive">
      {isDev ? (
        <p>
          Couldn&apos;t load substations. Check that the backend is running and
          that you&apos;re signed in.
        </p>
      ) : (
        <p>
          We couldn&apos;t load your substations. Please try again, or contact
          your inspection coordinator if this persists.
        </p>
      )}
    </div>
  );
}

function EmptyState() {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div className="rounded-lg border border-dashed border-border bg-card/40 p-12 text-center">
      <p className="text-sm font-medium">No substations yet.</p>
      {isDev ? (
        <p className="mt-2 text-xs text-muted-foreground">
          Create a substation site via{' '}
          <code>POST /api/v1/sites</code> with{' '}
          <code>vertical=&quot;substation&quot;</code> + a NERC CIP
          classification, or run a seed script.
        </p>
      ) : (
        <p className="mt-2 text-xs text-muted-foreground">
          Substations will appear here as your inspection coordinator
          adds them to your portfolio.
        </p>
      )}
    </div>
  );
}
