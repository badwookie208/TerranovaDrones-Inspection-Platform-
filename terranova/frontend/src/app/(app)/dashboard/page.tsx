'use client';

import { useEffect, useRef, useState } from 'react';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { KpiRow } from '@/components/dashboard/kpi-row';
import { LastVisitBanner } from '@/components/dashboard/last-visit-banner';
import { NeedsAttentionPanel } from '@/components/dashboard/needs-attention';
import { RecentActivityFeed } from '@/components/dashboard/recent-activity';
import { useDashboardQuery } from '@/hooks/use-dashboard';
import { track } from '@/lib/analytics';

const LAST_VISIT_KEY = 'terranova:last_dashboard_visit';
const SEVEN_DAYS_MS = 7 * 24 * 60 * 60 * 1000;

/**
 * Error banner rendered when the portfolio query fails. Branches on
 * NODE_ENV so a real customer doesn't see developer-facing language
 * about backends. Same pattern as `ReportEmbedFallback` shipped in
 * #148 — kept inline rather than extracted because there's only one
 * caller and the prod copy is dashboard-specific. Resolved
 * 2026-06-15 frontend-rendered polish cycle.
 */
function DashboardLoadError({ error }: { error: Error }) {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div className="rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">
      {isDev ? (
        <>
          Couldn&apos;t load the portfolio. Check that the backend is running and
          that you&apos;re signed in. {error.message}
        </>
      ) : (
        <>
          We couldn&apos;t load your portfolio. Please try again, or contact
          your inspection coordinator if this persists.
        </>
      )}
    </div>
  );
}

export default function DashboardPage() {
  // Resolve the previous visit timestamp once, on mount, before stamping the new one.
  // Using a ref so the value is stable across renders within this mount.
  const previousVisit = useRef<Date | null>(null);
  const [resolved, setResolved] = useState(false);

  useEffect(() => {
    const raw = localStorage.getItem(LAST_VISIT_KEY);
    if (raw) {
      const parsed = new Date(raw);
      if (!Number.isNaN(parsed.getTime())) {
        previousVisit.current = parsed;
      }
    }
    localStorage.setItem(LAST_VISIT_KEY, new Date().toISOString());
    setResolved(true);
    track('dashboard_viewed');
  }, []);

  const sinceIso = previousVisit.current?.toISOString() ?? null;
  const { data, isLoading, error } = useDashboardQuery(resolved ? sinceIso : null);

  const showWelcomeBack =
    !!previousVisit.current &&
    Date.now() - previousVisit.current.getTime() > SEVEN_DAYS_MS;

  return (
    <PageShell>
      <PageHeader
        title="Portfolio overview"
        description="Findings ranked by financial impact. Highest-recovery items first."
      />

      <KpiRow data={data} isLoading={isLoading} />

      {error ? <DashboardLoadError error={error as Error} /> : null}

      <div className="grid gap-6 lg:grid-cols-3">
        <NeedsAttentionPanel
          items={data?.needs_attention}
          totalSites={data?.total_sites}
          isLoading={isLoading}
          className="lg:col-span-2"
        />
        <RecentActivityFeed
          items={data?.recent_activity}
          totalSites={data?.total_sites}
          isLoading={isLoading}
        />
      </div>

      {showWelcomeBack && previousVisit.current ? (
        <LastVisitBanner lastVisit={previousVisit.current} data={data} />
      ) : null}
    </PageShell>
  );
}
