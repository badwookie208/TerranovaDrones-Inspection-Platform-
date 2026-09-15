'use client';

import { Flag } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { useFieldAssessmentWriteMutation } from '@/hooks/use-field-assessments';
import type { DefectRead } from '@/hooks/use-site-detail';
import {
  assessmentLabel,
  assessmentState,
  canClearAssessment,
  confirmConsequence,
} from '@/lib/field-assessment';
import { cn } from '@/lib/utils';

/**
 * The office's half of "field proposes, office confirms", on the defect page.
 *
 * Rendered only when a technician has flagged the finding. Shows what they
 * said and why, and — for an office role — the two answers. Confirming says
 * what it will do to the status before the click; a confirmed "not a defect"
 * retires the finding, and that should not be a surprise.
 */
export function FieldAssessmentCard({
  defect,
  canDecide,
}: {
  defect: DefectRead;
  canDecide: boolean;
}) {
  const write = useFieldAssessmentWriteMutation();
  const state = assessmentState(defect);
  if (state === 'none') return null;

  const label = assessmentLabel(defect.field_assessment);
  const consequence = confirmConsequence(defect.field_assessment);

  // Toasts and refresh live in the hook, so they fire even if this card
  // unmounts before the server answers.
  const send = (body: Parameters<typeof write.mutate>[0]['body']) =>
    write.mutate({ defectId: defect.id, body });

  return (
    <Card data-testid="field-assessment-card" data-state={state}>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <Flag className="h-4 w-4" />
          Field assessment
          <Badge
            variant={state === 'pending' ? 'default' : state === 'rejected' ? 'destructive' : 'secondary'}
            className="ml-1"
          >
            {state === 'pending'
              ? 'Awaiting the office'
              : state === 'confirmed'
                ? 'Confirmed'
                : 'Rejected'}
          </Badge>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <p>
          Technician{' '}
          <span className="font-mono text-xs">
            {defect.field_assessment_by ? defect.field_assessment_by.slice(0, 8) : '(unknown)'}
          </span>{' '}
          flagged this as <strong>{label}</strong>
          {defect.field_assessment_at ? (
            <span className="text-muted-foreground">
              {' '}
              on {new Date(defect.field_assessment_at).toLocaleString()}
            </span>
          ) : null}
          .
        </p>
        {defect.field_assessment_reason ? (
          <blockquote className="border-l-2 border-border pl-3 italic text-muted-foreground">
            “{defect.field_assessment_reason}”
          </blockquote>
        ) : null}

        {state === 'confirmed' ? (
          <p className="text-muted-foreground">
            The office confirmed it
            {defect.field_assessment_reviewed_at
              ? ` on ${new Date(defect.field_assessment_reviewed_at).toLocaleString()}`
              : ''}
            ; the finding was moved to <strong>{consequence}</strong>.
          </p>
        ) : null}
        {state === 'rejected' ? (
          <p className="text-muted-foreground">
            The office rejected it
            {defect.field_assessment_reviewed_at
              ? ` on ${new Date(defect.field_assessment_reviewed_at).toLocaleString()}`
              : ''}
            ; the finding stands and the technician can still resolve it.
          </p>
        ) : null}

        {canDecide && state === 'pending' ? (
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <Button
              size="sm"
              onClick={() => send({ field_assessment_review: 'confirmed' })}
              disabled={write.isPending}
              data-testid="field-assessment-confirm"
            >
              Confirm · moves it to {consequence}
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => send({ field_assessment_review: 'rejected' })}
              disabled={write.isPending}
              data-testid="field-assessment-reject"
            >
              Reject · the finding is real
            </Button>
          </div>
        ) : null}
        {canDecide && state === 'pending' && consequence === 'dismissed' ? (
          <p className="text-xs text-muted-foreground">
            A dismissed finding leaves the dashboard but still prints on the customer&apos;s
            punch list today.
          </p>
        ) : null}

        {canDecide && canClearAssessment(defect) ? (
          <div className={cn('pt-1')}>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => send({ field_assessment: null })}
              disabled={write.isPending}
              data-testid="field-assessment-clear"
            >
              Clear the flag so the technician can flag again
            </Button>
          </div>
        ) : null}
        {canDecide && state === 'confirmed' && !canClearAssessment(defect) ? (
          <p className="text-xs text-muted-foreground">
            To clear this flag, first change the status (the Status control in Details) so the
            finding is no longer {consequence}.
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
