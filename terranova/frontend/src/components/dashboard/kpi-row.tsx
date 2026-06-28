'use client';

import { AlertTriangle, ClipboardCheck, DollarSign, Sun } from 'lucide-react';

import { Card, CardContent, CardHeader } from '@/components/ui/card';
import { formatCurrency, formatNumber } from '@/lib/utils';
import type { PortfolioDashboard } from '@/hooks/use-dashboard';

interface Props {
  data?: PortfolioDashboard;
  isLoading: boolean;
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
          hint="Open defects · est. recoverable"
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
    </div>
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
