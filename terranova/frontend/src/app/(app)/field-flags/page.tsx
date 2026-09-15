'use client';

import Link from 'next/link';
import { ExternalLink } from 'lucide-react';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { SeverityBadge } from '@/components/ui/severity-badge';
import { canEditData, useCurrentUser } from '@/hooks/use-current-user';
import {
  useFieldAssessmentWriteMutation,
  usePendingFieldAssessmentsQuery,
} from '@/hooks/use-field-assessments';
import type { DefectRead } from '@/hooks/use-site-detail';
import { assessmentLabel, confirmConsequence } from '@/lib/field-assessment';

/**
 * The office review queue for "field proposes, office confirms".
 *
 * Every finding a technician flagged from the phone that nobody has answered.
 * This page IS the notification: there is no staff notification kind and the
 * platform sends no email, so the nav badge and this list are how the office
 * learns a flag exists.
 *
 * "Office" here is whoever the backend lets answer: a platform-staff user or
 * the org's own admin / analyst (`require_staff_or_role`, #863). For a
 * customer org that is the customer's own people ruling on their technician's
 * flags — the contract's decision, restated so it is not a surprise.
 */
export default function FieldReviewPage() {
  const { data: me } = useCurrentUser();
  const office = canEditData(me);
  const { data, isLoading, error } = usePendingFieldAssessmentsQuery(office);
  const write = useFieldAssessmentWriteMutation();

  const decide = (defect: DefectRead, review: 'confirmed' | 'rejected') =>
    write.mutate({ defectId: defect.id, body: { field_assessment_review: review } });

  return (
    <PageShell>
      <PageHeader
        title="Field review"
        description="What technicians flagged from the field, awaiting your answer. Confirming moves the finding; rejecting leaves it as it is. A dismissed finding leaves the dashboard but still prints on the customer's punch list today."
      />

      {me && !office ? (
        <div
          data-testid="field-flags-forbidden"
          className="rounded-md border border-border bg-card/40 p-6 text-sm text-muted-foreground"
        >
          Only an admin or analyst can answer a field flag.
        </div>
      ) : isLoading || !me ? (
        <ul className="space-y-3">
          {[1, 2, 3].map((i) => (
            <li key={i} className="h-20 animate-pulse rounded-lg bg-muted" />
          ))}
        </ul>
      ) : error ? (
        <div
          data-testid="field-flags-error"
          className="rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive"
        >
          {(error as Error).message}
        </div>
      ) : !data || data.items.length === 0 ? (
        <div
          data-testid="field-flags-empty"
          className="rounded-lg border border-dashed border-border bg-card/40 p-12 text-center text-sm text-muted-foreground"
        >
          Nothing waiting. When a technician flags a finding from the phone, it appears here.
        </div>
      ) : (
        <div className="space-y-3">
          <p className="text-sm text-muted-foreground" data-testid="field-flags-count">
            {data.total} {data.total === 1 ? 'flag' : 'flags'} waiting
            {data.total > data.items.length
              ? ` — showing the ${data.items.length} most severe; the rest are still waiting`
              : ''}
          </p>
          <ul className="space-y-3" data-testid="field-flags-list">
            {data.items.map((d) => {
              const consequence = confirmConsequence(d.field_assessment);
              return (
                <li
                  key={d.id}
                  data-testid="field-flag-row"
                  className="rounded-lg border border-border bg-card p-4"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <SeverityBadge level={d.severity} />
                        <Badge variant="default">{assessmentLabel(d.field_assessment)}</Badge>
                        <span className="font-mono text-xs text-muted-foreground">
                          {d.id.slice(0, 8)}
                        </span>
                        <span className="text-xs text-muted-foreground">
                          · status {d.status.replace(/_/g, ' ')}
                        </span>
                      </div>
                      <p className="text-sm">
                        {d.recommended_action ?? '(no recommended action)'}
                      </p>
                      {d.field_assessment_reason ? (
                        <blockquote className="border-l-2 border-border pl-3 text-sm italic text-muted-foreground">
                          “{d.field_assessment_reason}”
                        </blockquote>
                      ) : null}
                      <p className="text-xs text-muted-foreground">
                        Flagged{' '}
                        {d.field_assessment_at
                          ? new Date(d.field_assessment_at).toLocaleString()
                          : '(time unknown)'}
                        {' by technician '}
                        <span className="font-mono">
                          {d.field_assessment_by ? d.field_assessment_by.slice(0, 8) : '(unknown)'}
                        </span>
                        {' · '}
                        <Link
                          href={`/defects/${d.id}`}
                          className="inline-flex items-center gap-1 underline-offset-2 hover:underline"
                        >
                          Open the finding
                          <ExternalLink className="h-3 w-3" />
                        </Link>
                        {' · '}
                        <Link
                          href={`/inspections/${d.inspection_id}`}
                          className="inline-flex items-center gap-1 underline-offset-2 hover:underline"
                        >
                          Its inspection
                          <ExternalLink className="h-3 w-3" />
                        </Link>
                      </p>
                    </div>
                    <div className="flex shrink-0 flex-col gap-2">
                      <Button
                        size="sm"
                        onClick={() => decide(d, 'confirmed')}
                        disabled={write.isPending}
                        data-testid="field-flag-confirm"
                      >
                        Confirm · moves it to {consequence}
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => decide(d, 'rejected')}
                        disabled={write.isPending}
                        data-testid="field-flag-reject"
                      >
                        Reject · the finding is real
                      </Button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </PageShell>
  );
}
