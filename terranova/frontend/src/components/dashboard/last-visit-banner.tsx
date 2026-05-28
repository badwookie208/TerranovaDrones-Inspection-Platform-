'use client';

import { Clock } from 'lucide-react';

import { Card, CardContent } from '@/components/ui/card';
import { formatDate } from '@/lib/utils';
import type { PortfolioDashboard } from '@/hooks/use-dashboard';

interface Props {
  lastVisit: Date;
  data?: PortfolioDashboard;
}

export function LastVisitBanner({ lastVisit, data }: Props) {
  const newInspections =
    data?.recent_activity.filter((a) => a.kind === 'inspection_completed').length ?? 0;
  const newCritical =
    data?.recent_activity.filter(
      (a) => a.kind === 'critical_defect_detected',
    ).length ?? 0;
  const newReports =
    data?.recent_activity.filter((a) => a.kind === 'report_generated').length ?? 0;

  return (
    <Card className="border-primary/30 bg-primary/5">
      <CardContent className="flex items-center gap-4 p-4">
        <Clock className="h-5 w-5 text-primary" aria-hidden />
        <div className="flex-1 text-sm">
          <p className="font-medium">
            Welcome back. You were last here on {formatDate(lastVisit)}.
          </p>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Since then: {newInspections} new inspection{newInspections === 1 ? '' : 's'},{' '}
            {newCritical} critical defect{newCritical === 1 ? '' : 's'} detected,{' '}
            {newReports} new report{newReports === 1 ? '' : 's'}.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}
