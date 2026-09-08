'use client';

import { AlertTriangle, ClipboardCheck, DollarSign, ShieldCheck, Sun } from 'lucide-react';

import { Card, CardContent, CardHeader } from '@/components/ui/card';
import { cn, formatCurrency, formatNumber } from '@/lib/utils';
import type { PortfolioDashboard } from '@/hooks/use-dashboard';

interface Props {
  data?: PortfolioDashboard;
  isLoading: boolean;
}

/**
 * Say WHICH of the three states the loss figure is in, rather than letting a
 * single number imply completeness.
 *
 * The card previously always read "Open defects · est. recoverable" over a
 * value the backend coalesced to 0.0 — so "no open defects" and "open defects,
 * none costed" both rendered a confident "$0". The backend now sends null for
 * the second; this explains it instead of leaving an unlabelled em dash.
 */
function lossHint(data: PortfolioDashboard): string {
  const { total_annual_loss_usd, loss_estimate_defect_count, open_defect_count } = data;
  if (total_annual_loss_usd == null) {
    return open_defect_count > 0
      ? `Not estimated · ${open_defect_count} open defect${open_defect_count === 1 ? '' : 's'}`
      : 'No open defects';
  }
  if (loss_estimate_defect_count < open_defect_count) {
    return `Est. recoverable · ${loss_estimate_defect_count} of ${open_defect_count} open defects costed`;
  }
  return 'Open defects · est. recoverable';
}

export function KpiRow({ data, isLoading }: Props) {
  if (isLoading || !data) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[1, 2, 3, 4].map((i) => (
          <KpiSkeleton key={i} />
        ))}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {data.total_sites === 0 ? <ZeroSitesBanner /> : null}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <DataCardWithIcon
          label="Sites monitored"
          value={formatNumber(data.total_sites)}
          icon={<Sun className="h-4 w-4" />}
        />
        <DataCardWithIcon
          label="Annual loss exposure"
          value={formatCurrency(data.total_annual_loss_usd)}
          icon={<DollarSign className="h-4 w-4" />}
          hint={lossHint(data)}
          emphasis
        />
        <DataCardWithIcon
          label="Open critical defects"
          value={formatNumber(data.open_critical_defects)}
          icon={<AlertTriangle className="h-4 w-4 text-severity-5" />}
          hint="Severity 4–5"
        />
        <DataCardWithIcon
          label="Inspections (30d)"
          value={formatNumber(data.inspections_last_30_days)}
          icon={<ClipboardCheck className="h-4 w-4" />}
        />
      </div>
      {/* Commissioning (IEC 62446-1) acceptance — only shown when the org has
          at least one commissioning flight. */}
      {(data.acceptance?.total ?? 0) > 0 ? (
        <AcceptanceCard acceptance={data.acceptance} />
      ) : null}
    </div>
  );
}

function AcceptanceCard({
  acceptance,
}: {
  acceptance: PortfolioDashboard['acceptance'];
}) {
  const { total, passed, conditional, failed } = acceptance;
  return (
    <Card data-testid="acceptance-kpi">
      <CardContent className="flex flex-wrap items-center gap-x-6 gap-y-2 py-4">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-primary" />
          <span className="text-sm font-medium">
            Commissioning acceptance · IEC 62446-1
          </span>
        </div>
        <span className="text-sm text-muted-foreground">
          {formatNumber(total)} flight{total === 1 ? '' : 's'}
        </span>
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
          <AcceptancePill label="Pass" count={passed} tone="pass" />
          <AcceptancePill label="Conditional" count={conditional} tone="conditional" />
          <AcceptancePill label="Fail" count={failed} tone="fail" />
        </div>
      </CardContent>
    </Card>
  );
}

function AcceptancePill({
  label,
  count,
  tone,
}: {
  label: string;
  count: number;
  tone: 'pass' | 'conditional' | 'fail';
}) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span
        className={cn(
          'h-2 w-2 rounded-full',
          tone === 'pass' && 'bg-green-500',
          tone === 'conditional' && 'bg-amber-500',
          tone === 'fail' && 'bg-severity-5',
        )}
      />
      <span className={cn(count > 0 && tone === 'fail' && 'font-semibold text-severity-5')}>
        {formatNumber(count)} {label}
      </span>
    </span>
  );
}

function ZeroSitesBanner() {
  return (
    <div
      data-testid="kpi-zero-sites-banner"
      className="rounded-md border border-primary/30 bg-primary/5 px-4 py-2 text-xs text-foreground/80"
    >
      Setup in progress — your inspection coordinator will start populating
      these once your portfolio is onboarded.
    </div>
  );
}

function DataCardWithIcon({
  label,
  value,
  icon,
  hint,
  emphasis,
}: {
  label: string;
  value: React.ReactNode;
  icon: React.ReactNode;
  hint?: string;
  emphasis?: boolean;
}) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
        <span className="text-xs uppercase tracking-wider text-muted-foreground">
          {label}
        </span>
        <span className="text-muted-foreground">{icon}</span>
      </CardHeader>
      <CardContent>
        <div
          className={
            emphasis
              ? 'text-3xl font-bold tracking-tight text-foreground'
              : 'text-3xl font-bold tracking-tight'
          }
        >
          {value}
        </div>
        {hint ? (
          <p className="mt-1 text-xs text-muted-foreground">{hint}</p>
        ) : null}
      </CardContent>
    </Card>
  );
}

function KpiSkeleton() {
  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="h-3 w-24 animate-pulse rounded bg-muted" />
      </CardHeader>
      <CardContent>
        <div className="h-8 w-32 animate-pulse rounded bg-muted" />
        <div className="mt-2 h-3 w-20 animate-pulse rounded bg-muted" />
      </CardContent>
    </Card>
  );
}
