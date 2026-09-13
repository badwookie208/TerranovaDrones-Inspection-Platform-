'use client';

import { CheckCircle2, Download, ShieldCheck, X } from 'lucide-react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { useBulkDefectMutation } from '@/hooks/use-bulk-defects';
import type { DefectRead } from '@/hooks/use-site-detail';
import { canEditData, useCurrentUser } from '@/hooks/use-current-user';
import { track } from '@/lib/analytics';
import { csvCurrencyCell, lossCoverageNote, summarizeDefectLoss } from '@/lib/loss';
import { formatCurrency } from '@/lib/utils';

interface Props {
  siteId: string;
  selected: DefectRead[];
  onClear: () => void;
}

export function BulkActionsToolbar({ siteId, selected, onClear }: Props) {
  const mutation = useBulkDefectMutation(siteId);
  const { data: me } = useCurrentUser();
  // Bulk status changes are data writes (admin/analyst/staff). Viewers keep
  // selection + CSV export (read/consume actions).
  const canWrite = canEditData(me);

  // Sum only what is costed, and keep the coverage so the pill can say so.
  // `?? 0` here made an uncosted defect indistinguishable from a free one.
  const loss = summarizeDefectLoss(selected);

  const apply = (status: string, label: string) => () => {
    const ids = selected.map((d) => d.id);
    mutation.mutate(
      { defectIds: ids, patch: { status } },
      {
        onSuccess: (r) => {
          track('defects_bulk_status_changed', {
            count: ids.length,
            to: status,
          });
          const parts: string[] = [];
          if (r.succeeded) parts.push(`${r.succeeded} updated`);
          if (r.queued) parts.push(`${r.queued} queued (offline)`);
          if (r.failed) parts.push(`${r.failed} failed`);
          toast.success(`${label}: ${parts.join(' · ') || 'no-op'}`);
          if (r.failed === 0) onClear();
        },
        onError: (e) => toast.error((e as Error).message),
      },
    );
  };

  const exportCsv = () => {
    const headers = [
      'Defect ID',
      'Severity',
      'Status',
      'Affected modules',
      'Annual loss USD',
      'Recommended action',
      'Notes',
    ];
    const rows = [
      headers,
      ...selected.map((d) => [
        d.id,
        String(d.severity),
        d.status,
        String(d.affected_module_count),
        csvCurrencyCell(d.estimated_annual_loss_usd),
        d.recommended_action ?? '',
        d.notes ?? '',
      ]),
    ];
    const csv = rows
      .map((r) =>
        r.map((v) => `"${String(v ?? '').replace(/"/g, '""')}"`).join(','),
      )
      .join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `work-order-bulk-${selected.length}-defects.csv`;
    link.click();
    URL.revokeObjectURL(url);
    track('defects_bulk_exported', { count: selected.length });
    toast.success(`Exported ${selected.length} defects to CSV`);
  };

  return (
    <div
      className="pointer-events-auto fixed bottom-4 left-1/2 z-30 flex -translate-x-1/2 items-center gap-2 rounded-full border border-border bg-background/95 px-3 py-2 shadow-2xl backdrop-blur"
      role="toolbar"
      aria-label="Bulk actions"
    >
      <span className="px-2 text-xs font-semibold">
        {selected.length} selected
      </span>
      <span
        className="text-xs text-muted-foreground"
        title={lossCoverageNote(loss, 'selected')}
      >
        ({formatCurrency(loss.total)} annual loss
        {loss.costed < loss.considered ? `, ${loss.costed}/${loss.considered} costed` : ''})
      </span>
      <div className="mx-1 h-5 w-px bg-border" aria-hidden />
      {canWrite ? (
        <>
          <Button
            size="sm"
            variant="outline"
            onClick={apply('acknowledged', 'Acknowledged')}
            disabled={mutation.isPending}
          >
            <ShieldCheck className="h-4 w-4" />
            Acknowledge
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={apply('resolved', 'Resolved')}
            disabled={mutation.isPending}
          >
            <CheckCircle2 className="h-4 w-4" />
            Resolve
          </Button>
        </>
      ) : null}
      <Button size="sm" variant="outline" onClick={exportCsv}>
        <Download className="h-4 w-4" />
        Export CSV
      </Button>
      <div className="mx-1 h-5 w-px bg-border" aria-hidden />
      <Button
        size="sm"
        variant="ghost"
        onClick={onClear}
        aria-label="Clear selection"
      >
        <X className="h-4 w-4" />
      </Button>
    </div>
  );
}
