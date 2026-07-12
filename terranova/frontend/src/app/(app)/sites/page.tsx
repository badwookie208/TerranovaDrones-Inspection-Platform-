'use client';

import Link from 'next/link';
import { Pencil, Plus, Trash2 } from 'lucide-react';
import { useMemo, useState } from 'react';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { SiteSheet } from '@/components/sites/create-site-sheet';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { canEditData, useCurrentUser } from '@/hooks/use-current-user';
import {
  useDeleteSiteMutation,
  useSitesQuery,
  type SiteRead,
} from '@/hooks/use-sites';
import { formatDate, formatNumber } from '@/lib/utils';

type SortKey = 'name' | 'capacity_mw' | 'module_count' | 'commissioned_date';

export default function SitesPage() {
  // Filter to solar only — substation sites have their own surface at
  // /substations (per the G1.γ.2 sites-overlap decision). Solar +
  // legacy verticals (oil_gas / agriculture stewardship mode) still
  // appear here.
  const { data, isLoading, error } = useSitesQuery({ vertical: 'solar' });
  const [search, setSearch] = useState('');
  const [sortKey, setSortKey] = useState<SortKey>('name');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc');
  const [createOpen, setCreateOpen] = useState(false);
  const [editSite, setEditSite] = useState<SiteRead | null>(null);
  const { data: me } = useCurrentUser();
  const isAdmin = me?.role === 'admin';
  // Create/edit are admin/analyst/staff (mirrors the backend
  // require_staff_or_role gate); delete stays admin-only.
  const canWrite = canEditData(me);
  const deleteMutation = useDeleteSiteMutation();

  const handleDelete = (s: SiteRead) => {
    if (
      !window.confirm(
        `Delete "${s.name}"? This permanently removes the site and its inspections/defects. This cannot be undone.`,
      )
    ) {
      return;
    }
    deleteMutation.mutate(s.id, {
      onError: (err) =>
        window.alert(
          err instanceof Error ? err.message : 'Failed to delete site.',
        ),
    });
  };

  const filtered = useMemo(() => {
    const items = data?.items ?? [];
    const q = search.toLowerCase().trim();
    const matched = q
      ? items.filter(
          (s) =>
            s.name.toLowerCase().includes(q) ||
            (s.location_text ?? '').toLowerCase().includes(q),
        )
      : items;
    const sorted = [...matched].sort((a, b) => {
      const av = a[sortKey];
      const bv = b[sortKey];
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      if (av < bv) return sortDir === 'asc' ? -1 : 1;
      if (av > bv) return sortDir === 'asc' ? 1 : -1;
      return 0;
    });
    return sorted;
  }, [data, search, sortKey, sortDir]);

  const toggleSort = (k: SortKey) => {
    if (k === sortKey) setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    else {
      setSortKey(k);
      setSortDir('asc');
    }
  };

  return (
    <PageShell>
      <PageHeader
        title="Sites"
        description="Solar plants and inspection sites in your portfolio."
        actions={
          canWrite ? (
            <Button
              data-testid="new-site-button"
              onClick={() => setCreateOpen(true)}
            >
              <Plus className="h-4 w-4" />
              New site
            </Button>
          ) : undefined
        }
      />

      <SiteSheet
        open={createOpen || editSite !== null}
        site={editSite}
        onOpenChange={(next) => {
          if (!next) {
            setCreateOpen(false);
            setEditSite(null);
          }
        }}
      />

      <div className="flex items-center gap-2">
        <Input
          placeholder="Filter by name or location…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="max-w-sm"
        />
        {data ? (
          <span className="text-xs text-muted-foreground">
            {filtered.length} of {data.total}
          </span>
        ) : null}
      </div>

      {isLoading ? (
        <SitesSkeleton />
      ) : error ? (
        <ErrorState message={(error as Error).message} />
      ) : filtered.length === 0 ? (
        <EmptyState />
      ) : (
        <div className="rounded-lg border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <SortableHead label="Name" onClick={() => toggleSort('name')} active={sortKey === 'name'} dir={sortDir} />
                <TableHead>Vertical</TableHead>
                <TableHead>Location</TableHead>
                <SortableHead label="Capacity (MW)" onClick={() => toggleSort('capacity_mw')} active={sortKey === 'capacity_mw'} dir={sortDir} />
                <SortableHead label="Modules" onClick={() => toggleSort('module_count')} active={sortKey === 'module_count'} dir={sortDir} />
                <SortableHead label="Commissioned" onClick={() => toggleSort('commissioned_date')} active={sortKey === 'commissioned_date'} dir={sortDir} />
                <TableHead className="w-0 text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filtered.map((s: SiteRead) => (
                <TableRow key={s.id}>
                  <TableCell>
                    <Link
                      href={`/sites/${s.id}`}
                      className="font-medium hover:underline"
                    >
                      {s.name}
                    </Link>
                  </TableCell>
                  <TableCell className="text-muted-foreground">{s.vertical}</TableCell>
                  <TableCell className="text-muted-foreground">
                    {siteLocation(s)}
                  </TableCell>
                  <TableCell>{formatNumber(s.capacity_mw)}</TableCell>
                  <TableCell>{formatNumber(s.module_count)}</TableCell>
                  <TableCell className="text-muted-foreground">
                    {formatDate(s.commissioned_date)}
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex justify-end gap-1">
                      {canWrite ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          data-testid={`edit-site-${s.id}`}
                          onClick={() => setEditSite(s)}
                          aria-label={`Edit ${s.name}`}
                        >
                          <Pencil className="h-4 w-4" />
                        </Button>
                      ) : null}
                      {isAdmin ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          data-testid={`delete-site-${s.id}`}
                          onClick={() => handleDelete(s)}
                          disabled={deleteMutation.isPending}
                          aria-label={`Delete ${s.name}`}
                        >
                          <Trash2 className="h-4 w-4 text-destructive" />
                        </Button>
                      ) : null}
                    </div>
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

function siteLocation(s: SiteRead): string {
  if (s.location_text) return s.location_text;
  if (s.centroid)
    return `${s.centroid.lat.toFixed(4)}, ${s.centroid.lng.toFixed(4)}`;
  return '—';
}

function SortableHead({
  label,
  onClick,
  active,
  dir,
}: {
  label: string;
  onClick: () => void;
  active: boolean;
  dir: 'asc' | 'desc';
}) {
  return (
    <TableHead>
      <button
        onClick={onClick}
        className="flex items-center gap-1 text-left font-medium text-muted-foreground hover:text-foreground"
      >
        {label}
        {active ? <span aria-hidden>{dir === 'asc' ? '▲' : '▼'}</span> : null}
      </button>
    </TableHead>
  );
}

function SitesSkeleton() {
  return (
    <div className="rounded-lg border bg-card">
      {[1, 2, 3].map((i) => (
        <div
          key={i}
          className="flex h-14 animate-pulse items-center gap-6 border-b border-border px-4 last:border-b-0"
        >
          <div className="h-3 w-40 rounded bg-muted" />
          <div className="h-3 w-16 rounded bg-muted" />
          <div className="h-3 w-24 rounded bg-muted" />
          <div className="h-3 w-12 rounded bg-muted" />
        </div>
      ))}
    </div>
  );
}

function ErrorState({ message }: { message: string }) {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div
      className="rounded-lg border border-destructive/30 bg-destructive/5 p-6 text-sm text-destructive"
      data-testid="sites-error"
    >
      <p className="font-medium">Couldn&apos;t load sites.</p>
      {isDev ? (
        <>
          <p className="mt-1 text-xs opacity-80">{message}</p>
          <p className="mt-2 text-xs text-muted-foreground">
            Check that the backend is running at{' '}
            <code>{process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000'}</code>{' '}
            and that <code>AUTH_DEV_BYPASS=true</code> is set on the backend
            (you&apos;re signed in as a dev user).
          </p>
        </>
      ) : (
        <p className="mt-2 text-xs text-muted-foreground">
          Please try again, or contact your inspection coordinator if this
          persists.
        </p>
      )}
    </div>
  );
}

function EmptyState() {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div
      className="rounded-lg border border-dashed border-border bg-card/40 p-12 text-center"
      data-testid="sites-empty"
    >
      <p className="text-sm font-medium">No sites yet.</p>
      <p className="mt-2 text-xs text-muted-foreground">
        {isDev ? (
          <>
            Run <code>python -m app.scripts.seed_dev</code> on the backend to
            seed the demo dataset.
          </>
        ) : (
          <>
            Sites will appear here as your inspection coordinator onboards them
            into the portfolio.
          </>
        )}
      </p>
    </div>
  );
}
