'use client';

import Link from 'next/link';
import { ArrowRight, CheckCircle2, Filter, Sparkles } from 'lucide-react';
import { useMemo, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { cn, formatCurrency, formatDate, formatNumber } from '@/lib/utils';
import type { SiteAttention } from '@/hooks/use-dashboard';

interface Props {
  items: SiteAttention[] | undefined;
  totalSites: number | undefined;
  isLoading: boolean;
  className?: string;
}

type Chip = 'all' | 'critical' | 'new';

export function NeedsAttentionPanel({ items, totalSites, isLoading, className }: Props) {
  const [chip, setChip] = useState<Chip>('all');
  const [search, setSearch] = useState('');

  const filtered = useMemo(() => {
    if (!items) return [];
    const q = search.toLowerCase().trim();
    return items.filter((item) => {
      if (chip === 'critical' && item.open_critical_count === 0) return false;
      if (chip === 'new' && item.new_defects_since === 0) return false;
      if (q && !item.site_name.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [items, chip, search]);

  return (
    <Card className={className}>
      <CardHeader className="border-b border-border">
        <div className="flex items-start justify-between gap-4">
          <div>
            <CardTitle className="text-lg">Needs attention</CardTitle>
            <CardDescription>
              Sites ranked by estimated annual loss from open defects.
            </CardDescription>
          </div>
          <Filter className="h-4 w-4 text-muted-foreground" aria-hidden />
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <ChipButton active={chip === 'all'} onClick={() => setChip('all')}>
            All
          </ChipButton>
          <ChipButton
            active={chip === 'critical'}
            onClick={() => setChip('critical')}
          >
            Critical only
          </ChipButton>
          <ChipButton active={chip === 'new'} onClick={() => setChip('new')}>
            New this week
          </ChipButton>
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by site name…"
            className="ml-auto max-w-xs"
            aria-label="Search sites"
          />
        </div>
      </CardHeader>

      <CardContent className="p-0">
        {isLoading ? (
          <SkeletonRows />
        ) : filtered.length === 0 ? (
          items && items.length === 0 ? (
            totalSites === 0 ? (
              <EmptyZeroSites />
            ) : (
              <EmptyAllClean />
            )
          ) : (
            <EmptyFiltered />
          )
        ) : (
          <ul className="divide-y divide-border" role="list">
            {filtered.map((item) => (
              <SiteRow key={item.site_id} item={item} />
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function ChipButton({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      className={cn(
        'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
        active
          ? 'border-primary bg-primary text-primary-foreground'
          : 'border-border text-muted-foreground hover:border-foreground/30 hover:text-foreground',
      )}
      aria-pressed={active}
    >
      {children}
    </button>
  );
}

function SiteRow({ item }: { item: SiteAttention }) {
  return (
    <li className="flex items-center gap-4 px-6 py-4 hover:bg-muted/30 transition-colors">
      <div className="min-w-0 flex-1">
        <Link
          href={`/sites/${item.site_id}`}
          className="block truncate font-medium text-foreground hover:underline"
        >
          {item.site_name}
        </Link>
        <p className="mt-0.5 text-xs text-muted-foreground">
          {formatNumber(item.capacity_mw)} MW
          {item.last_inspection_date
            ? ` · Last inspected ${formatDate(item.last_inspection_date)}`
            : ' · No inspections yet'}
        </p>
      </div>

      <div className="flex w-20 flex-col items-end">
        <span className="text-xs uppercase tracking-wider text-muted-foreground">
          New
        </span>
        <span className="font-mono text-sm font-medium">
          {item.new_defects_since}
        </span>
      </div>

      <div className="flex w-24 flex-col items-end">
        <span className="text-xs uppercase tracking-wider text-muted-foreground">
          Critical
        </span>
        <span
          className={cn(
            'font-mono text-sm font-medium',
            item.open_critical_count > 0 && 'text-severity-5',
          )}
        >
          {item.open_critical_count}
        </span>
      </div>

      <div className="flex w-32 flex-col items-end">
        <span className="text-xs uppercase tracking-wider text-muted-foreground">
          Annual loss
        </span>
        <span className="font-mono text-sm font-semibold">
          {formatCurrency(item.estimated_annual_loss_usd)}
        </span>
      </div>

      <Button asChild size="sm" variant="ghost" className="ml-2">
        <Link
          href={`/sites/${item.site_id}`}
          aria-label={`View site ${item.site_name}`}
        >
          View
          <ArrowRight className="h-4 w-4" />
        </Link>
      </Button>
    </li>
  );
}

// 🔴 THIS PANEL CLAIMED MORE THAN THE QUERY BEHIND IT CHECKED.
//
// It read "All sites in good condition." under a green tick whenever the
// backend returned an empty list — and the backend's inclusion test was
// `annual_loss > 0 OR new_defects > 0`, with `open_critical_count` computed,
// returned, rendered in the row, and left out of that test. A site with
// twelve open critical defects, none carrying a cost estimate and none raised
// in the last seven days, satisfied neither clause and vanished under this
// message.
//
// The backend now includes any site with open criticals. The copy is narrowed
// to match what is actually established: no site met the attention criteria,
// which is a statement about this list rather than about the sites.
function EmptyAllClean() {
  return (
    <div className="flex flex-col items-center justify-center gap-3 p-12 text-center">
      <CheckCircle2 className="h-10 w-10 text-severity-2" />
      <div>
        <p className="font-medium">No sites need attention right now.</p>
        <p className="mt-1 text-xs text-muted-foreground">
          No open critical defects, no new defects this week, and no estimated
          loss on record. Browse{' '}
          <Link href="/sites" className="underline hover:text-foreground">
            all sites
          </Link>{' '}
          for last-inspection dates.
        </p>
      </div>
    </div>
  );
}

function EmptyZeroSites() {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div
      className="flex flex-col items-center justify-center gap-3 p-12 text-center"
      data-testid="dashboard-zero-sites"
    >
      <Sparkles className="h-10 w-10 text-primary" />
      <div>
        <p className="font-medium">Welcome to Terranova.</p>
        {isDev ? (
          <p className="mt-1 text-xs text-muted-foreground">
            No sites for this org yet. Run{' '}
            <code>python -m app.scripts.seed_dev</code> on the backend to
            seed the demo dataset.
          </p>
        ) : (
          <>
            <p className="mt-1 text-xs text-muted-foreground">
              Your inspection coordinator hasn&apos;t onboarded sites for your
              account yet. Once they do, you&apos;ll see your portfolio&apos;s
              defects ranked by financial impact here.
            </p>
            <Button asChild variant="outline" size="sm" className="mt-4">
              <Link href="/help">
                Contact your inspection coordinator
                <ArrowRight className="h-3 w-3" />
              </Link>
            </Button>
          </>
        )}
      </div>
    </div>
  );
}

function EmptyFiltered() {
  return (
    <div className="p-12 text-center text-sm text-muted-foreground">
      No sites match the current filters.
    </div>
  );
}

function SkeletonRows() {
  return (
    <ul className="divide-y divide-border">
      {[1, 2, 3, 4].map((i) => (
        <li key={i} className="flex h-16 items-center gap-4 px-6">
          <div className="flex-1">
            <div className="h-3 w-40 animate-pulse rounded bg-muted" />
            <div className="mt-2 h-2 w-24 animate-pulse rounded bg-muted" />
          </div>
          <div className="h-3 w-12 animate-pulse rounded bg-muted" />
          <div className="h-3 w-12 animate-pulse rounded bg-muted" />
          <div className="h-3 w-20 animate-pulse rounded bg-muted" />
        </li>
      ))}
    </ul>
  );
}
