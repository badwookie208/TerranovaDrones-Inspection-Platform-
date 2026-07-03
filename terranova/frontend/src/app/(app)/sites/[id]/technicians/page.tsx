'use client';

import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useMemo, useState } from 'react';
import { ArrowLeft } from 'lucide-react';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { useCurrentUser } from '@/hooks/use-current-user';
import { useSiteQuery } from '@/hooks/use-sites';
import {
  useAssignTechnicianMutation,
  useOrgFieldTechsQuery,
  useSiteTechniciansQuery,
  useUnassignTechnicianMutation,
} from '@/hooks/use-technicians';

export default function SiteTechniciansPage() {
  const { id: siteId } = useParams<{ id: string }>();
  const { data: me } = useCurrentUser();
  const { data: site } = useSiteQuery(siteId);
  const { data: assigned = [] } = useSiteTechniciansQuery(siteId);
  const { data: fieldTechs = [] } = useOrgFieldTechsQuery();
  const assign = useAssignTechnicianMutation(siteId);
  const unassign = useUnassignTechnicianMutation(siteId);
  const [pick, setPick] = useState('');

  const assignedIds = useMemo(
    () => new Set(assigned.map((t) => t.id)),
    [assigned],
  );
  const available = fieldTechs.filter((t) => !assignedIds.has(t.id));

  if (me && me.role !== 'admin') {
    return (
      <PageShell>
        <p className="text-sm text-muted-foreground" data-testid="admin-only">
          Only admins can manage site technicians.
        </p>
      </PageShell>
    );
  }

  return (
    <PageShell>
      <Button asChild variant="ghost" size="sm" className="-ml-3 -mb-3">
        <Link href={`/sites/${siteId}`}>
          <ArrowLeft className="h-4 w-4" />
          Back to site
        </Link>
      </Button>

      <PageHeader
        title="Technicians"
        description={
          site ? `Field technicians assigned to ${site.name}` : 'Loading…'
        }
      />

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">Assign a technician</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-2 sm:flex-row">
          <select
            value={pick}
            onChange={(e) => setPick(e.target.value)}
            data-testid="tech-picker"
            className="h-9 flex-1 rounded-md border border-input bg-background px-3 text-sm"
          >
            <option value="">Select a field technician…</option>
            {available.map((t) => (
              <option key={t.id} value={t.id}>
                {t.full_name ?? t.email}
              </option>
            ))}
          </select>
          <Button
            disabled={!pick || assign.isPending}
            onClick={() => {
              if (pick) assign.mutate(pick);
              setPick('');
            }}
            data-testid="assign-btn"
          >
            Assign
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">Assigned ({assigned.length})</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {assigned.length === 0 ? (
            <p className="p-6 text-center text-sm text-muted-foreground">
              No technicians assigned to this site yet.
            </p>
          ) : (
            <ul className="divide-y divide-border/60">
              {assigned.map((t) => (
                <li
                  key={t.id}
                  data-testid="assigned-tech"
                  className="flex items-center justify-between gap-3 px-4 py-3"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">
                      {t.full_name ?? t.email}
                    </p>
                    <p className="truncate text-xs text-muted-foreground">
                      {t.email}
                    </p>
                  </div>
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={unassign.isPending}
                    onClick={() => unassign.mutate(t.id)}
                    data-testid={`remove-${t.id}`}
                  >
                    Remove
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </PageShell>
  );
}
