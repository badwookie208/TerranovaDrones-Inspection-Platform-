'use client';

import { useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';

import { StaffForbidden } from '@/components/admin/staff-forbidden';
import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Badge } from '@/components/ui/badge';
import { useCurrentUser } from '@/hooks/use-current-user';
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
import {
  type Lead,
  type LeadStatus,
  useLeadsQuery,
  useTriageLeadMutation,
} from '@/hooks/use-leads';

const STATUSES: LeadStatus[] = [
  'new',
  'contacted',
  'qualified',
  'converted',
  'declined',
];

const STATUS_VARIANT: Record<
  LeadStatus,
  'default' | 'secondary' | 'destructive' | 'outline'
> = {
  new: 'default',
  contacted: 'secondary',
  qualified: 'secondary',
  converted: 'default',
  declined: 'outline',
};

function fmtDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleDateString('en-US', {
        month: 'short',
        day: 'numeric',
        year: 'numeric',
      });
}

export default function AdminLeadsPage() {
  const [filter, setFilter] = useState<LeadStatus | 'all'>('all');
  const { data: me, isLoading: meLoading } = useCurrentUser();
  const { data, isLoading } = useLeadsQuery(filter);
  const triage = useTriageLeadMutation();

  // Local per-row note edits, keyed by lead id. Undefined = not yet edited
  // (falls back to the server value in the input).
  const [notes, setNotes] = useState<Record<number, string>>({});

  const leads = data?.items ?? [];

  const onStatus = async (id: number, status: LeadStatus) => {
    try {
      await triage.mutateAsync({ id, status });
      toast.success('Lead updated.');
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  const onSaveNote = async (lead: Lead) => {
    const note = notes[lead.id] ?? lead.reviewer_note ?? '';
    try {
      await triage.mutateAsync({ id: lead.id, reviewer_note: note });
      toast.success('Note saved.');
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  // Non-staff who navigate directly here get a friendly panel, not an empty
  // table (the sidebar hides the entry, but there's no route-level guard).
  if (!meLoading && me && !me.is_platform_staff) return <StaffForbidden />;

  return (
    <PageShell>
      <PageHeader
        title="Leads"
        description="Inbound 'Request an inspection' submissions. Triage each one — Terranova staff only."
      />

      <div className="flex items-center gap-2">
        <label htmlFor="lead-filter" className="text-sm text-muted-foreground">
          Filter
        </label>
        <select
          id="lead-filter"
          data-testid="lead-status-filter"
          className="rounded-md border border-input bg-background px-2 py-1 text-sm"
          value={filter}
          onChange={(e) => setFilter(e.target.value as LeadStatus | 'all')}
        >
          <option value="all">All</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </div>

      <div
        className="rounded-md border border-border"
        data-testid="admin-leads-table"
      >
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Received</TableHead>
              <TableHead>Prospect</TableHead>
              <TableHead>Vertical</TableHead>
              <TableHead>Site</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Note</TableHead>
              <TableHead className="text-right">Onboard</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {leads.length > 0 ? (
              leads.map((lead) => (
                <TableRow key={lead.id} data-testid={`admin-lead-${lead.id}`}>
                  <TableCell className="whitespace-nowrap text-xs text-muted-foreground">
                    {fmtDate(lead.created_at)}
                  </TableCell>
                  <TableCell>
                    <div className="font-medium">{lead.name}</div>
                    <a
                      href={`mailto:${lead.email}`}
                      className="text-xs text-muted-foreground hover:text-foreground"
                    >
                      {lead.email}
                    </a>
                    <p className="mt-1 max-w-xs text-xs text-muted-foreground">
                      {lead.description}
                    </p>
                  </TableCell>
                  <TableCell className="text-sm">{lead.vertical}</TableCell>
                  <TableCell className="text-sm">
                    {lead.location}
                    {lead.capacity_mw != null && (
                      <span className="block text-xs text-muted-foreground">
                        {lead.capacity_mw} MW
                      </span>
                    )}
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-col items-start gap-1">
                      <Badge variant={STATUS_VARIANT[lead.status] ?? 'secondary'}>
                        {lead.status}
                      </Badge>
                      <select
                        className="rounded-md border border-input bg-background px-2 py-1 text-xs"
                        data-testid={`lead-status-${lead.id}`}
                        value={lead.status}
                        onChange={(e) =>
                          onStatus(lead.id, e.target.value as LeadStatus)
                        }
                      >
                        {STATUSES.map((s) => (
                          <option key={s} value={s}>
                            {s}
                          </option>
                        ))}
                      </select>
                    </div>
                  </TableCell>
                  <TableCell>
                    <div className="flex items-center gap-2">
                      <Input
                        className="h-8 w-40 text-xs"
                        data-testid={`lead-note-${lead.id}`}
                        placeholder="Add a note…"
                        value={notes[lead.id] ?? lead.reviewer_note ?? ''}
                        onChange={(e) =>
                          setNotes((n) => ({ ...n, [lead.id]: e.target.value }))
                        }
                      />
                      <Button
                        size="sm"
                        variant="outline"
                        data-testid={`lead-note-save-${lead.id}`}
                        disabled={triage.isPending}
                        onClick={() => onSaveNote(lead)}
                      >
                        Save
                      </Button>
                    </div>
                  </TableCell>
                  <TableCell className="text-right">
                    {lead.status === 'converted' ? (
                      <span
                        className="text-xs text-muted-foreground"
                        data-testid={`lead-converted-${lead.id}`}
                      >
                        Converted
                      </span>
                    ) : (
                      // Deep-link to the onboarding form with the prospect's
                      // details prefilled (staff still fills the company name);
                      // lead_id flows through so onboarding marks it converted.
                      <Button asChild size="sm" data-testid={`lead-convert-${lead.id}`}>
                        <Link
                          href={`/admin/onboarding?${new URLSearchParams({
                            email: lead.email,
                            name: lead.name,
                            lead_id: String(lead.id),
                          }).toString()}`}
                        >
                          Convert
                        </Link>
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))
            ) : (
              <TableRow>
                <TableCell
                  colSpan={7}
                  className="text-sm text-muted-foreground"
                  data-testid="admin-leads-empty"
                >
                  {isLoading ? 'Loading…' : 'No leads yet.'}
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </div>
    </PageShell>
  );
}
