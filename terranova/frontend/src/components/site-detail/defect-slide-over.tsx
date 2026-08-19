'use client';

import { Download, MessageSquarePlus, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { SeverityBadge } from '@/components/ui/severity-badge';
import { canEditData, useCurrentUser } from '@/hooks/use-current-user';
import { track } from '@/lib/analytics';
import { cn, formatCurrency } from '@/lib/utils';
import { useAssetPathQuery, useDefectMutation, type DefectRead } from '@/hooks/use-site-detail';
import { notifyWriteResult } from '@/lib/offline-write-feedback';

interface Props {
  defect: DefectRead;
  siteId: string;
  onClose: () => void;
  onNavigate?: (dir: 'next' | 'prev') => void;
}

const STATUS_OPTIONS = [
  'new',
  'acknowledged',
  'work_ordered',
  'in_progress',
  'resolved',
  'dismissed',
] as const;

export function DefectSlideOver({ defect, siteId, onClose, onNavigate }: Props) {
  const { data: pathData } = useAssetPathQuery(defect.id);
  const { data: me } = useCurrentUser();
  // Editing status/notes is a data write — admin/analyst/staff only (mirrors
  // the backend require_staff_or_role gate). Viewers see it read-only.
  const canWrite = canEditData(me);
  const mutation = useDefectMutation(siteId);
  const [notes, setNotes] = useState(defect.notes ?? '');

  // Reset the notes draft when navigating to a different defect.
  useEffect(() => {
    setNotes(defect.notes ?? '');
  }, [defect.id, defect.notes]);

  // Wire the page-level A/E keyboard shortcuts. The page dispatches a
  // CustomEvent('terranova:defect-shortcut') on keypress; we listen here so
  // the handler is bound to the currently-selected defect.
  useEffect(() => {
    const handle = (e: Event) => {
      const detail = (e as CustomEvent<{ kind: 'acknowledge' | 'export' }>).detail;
      if (!detail) return;
      if (detail.kind === 'acknowledge') {
        if (canWrite && defect.status !== 'acknowledged') {
          handleStatusChange('acknowledged');
        }
      } else if (detail.kind === 'export') {
        handleExport();
      }
    };
    window.addEventListener('terranova:defect-shortcut', handle);
    return () => window.removeEventListener('terranova:defect-shortcut', handle);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [defect.id, defect.status, pathData]);

  // A queued write is NOT a saved write — see notifyWriteResult.
  const handleStatusChange = (newStatus: string) => {
    mutation.mutate(
      { defectId: defect.id, patch: { status: newStatus } },
      {
        onSuccess: (result) => {
          track('defect_status_changed', {
            defect_id: defect.id,
            from: defect.status,
            to: newStatus,
            queued_offline: Boolean(result.queuedOffline),
          });
          notifyWriteResult(result, `Status → ${newStatus.replace('_', ' ')}`);
        },
        onError: (e) => toast.error(`Failed: ${(e as Error).message}`),
      },
    );
  };

  const handleSaveNotes = () => {
    mutation.mutate(
      { defectId: defect.id, patch: { notes } },
      {
        onSuccess: (result) => notifyWriteResult(result, 'Notes saved'),
        onError: (e) => toast.error(`Failed: ${(e as Error).message}`),
      },
    );
  };

  const handleExport = () => {
    const rows = [
      ['Field', 'Value'],
      ['Defect ID', defect.id],
      ['Severity', String(defect.severity)],
      ['Status', defect.status],
      ['Affected modules', String(defect.affected_module_count)],
      ['Delta T (°C)', defect.delta_temp_c?.toString() ?? ''],
      ['Annual loss (USD)', defect.estimated_annual_loss_usd?.toString() ?? ''],
      ['Recommended action', defect.recommended_action ?? ''],
      ['Notes', defect.notes ?? ''],
      [
        'Asset path',
        pathData?.crumbs
          .map((c) => c.external_id ?? c.name ?? c.id)
          .join(' › ') ?? '',
      ],
    ];
    const csv = rows
      .map((r) => r.map((v) => `"${(v ?? '').replace(/"/g, '""')}"`).join(','))
      .join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `work-order-${defect.id.slice(0, 8)}.csv`;
    link.click();
    URL.revokeObjectURL(url);
    toast.success('Work order exported');
  };

  // Below `lg` this is a full-screen overlay, not a third pane. Since the page
  // container became `flex-col` there, a 420px aside sat in a 390px column and
  // pushed the viewport sideways - and even at exactly 390 it would have left
  // no room for the map it annotates. Every rule is a `max-lg:` variant, so
  // nothing new applies at `lg` and the desktop pane is untouched.
  return (
    <aside
      className="flex h-full w-[420px] shrink-0 flex-col border-l border-border bg-card max-lg:fixed max-lg:inset-0 max-lg:z-40 max-lg:h-auto max-lg:w-full max-lg:border-l-0"
      aria-labelledby="defect-slide-title"
    >
      <header className="flex items-start justify-between gap-3 border-b border-border px-4 py-3">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <SeverityBadge level={defect.severity} />
            <span className="font-mono text-[11px] text-muted-foreground">
              {defect.id.slice(0, 8)}
            </span>
          </div>
          <h2 id="defect-slide-title" className="mt-1 truncate text-sm font-semibold">
            {defect.recommended_action ?? '(no recommended action)'}
          </h2>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {onNavigate ? (
            <>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => onNavigate('prev')}
                aria-label="Previous defect (K)"
                className="h-7 w-7 p-0"
              >
                ‹
              </Button>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => onNavigate('next')}
                aria-label="Next defect (J)"
                className="h-7 w-7 p-0"
              >
                ›
              </Button>
            </>
          ) : null}
          <Button
            size="sm"
            variant="ghost"
            onClick={onClose}
            aria-label="Close panel"
            className="h-7 w-7 p-0"
          >
            <X className="h-4 w-4" />
          </Button>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto px-4 py-4 space-y-5">
        {/* Image pair (placeholders if URLs are not set) */}
        <div className="grid grid-cols-2 gap-2">
          <ImageSlot label="Thermal" url={defect.thermal_image_url} />
          <ImageSlot label="Visible (RGB)" url={defect.rgb_image_url} />
        </div>

        {/* KV grid */}
        <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
          <KV label="Severity" value={`${defect.severity} / 5`} />
          <KV label="Affected modules" value={defect.affected_module_count} />
          <KV
            label="Delta T"
            value={defect.delta_temp_c == null ? '—' : `${defect.delta_temp_c}°C`}
          />
          <KV
            label="Confidence"
            value={
              defect.confidence == null
                ? '—'
                : `${Math.round(defect.confidence * 100)}%`
            }
          />
          <KV
            label="Est. power loss"
            value={
              defect.estimated_power_loss_kw == null
                ? '—'
                : `${defect.estimated_power_loss_kw.toFixed(2)} kW`
            }
          />
          <KV
            label="Est. annual loss"
            value={formatCurrency(defect.estimated_annual_loss_usd)}
            emphasis
          />
        </dl>

        {/* Asset path */}
        <div>
          <p className="mb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
            Asset hierarchy
          </p>
          {pathData?.crumbs.length ? (
            <p className="font-mono text-[11px] leading-snug">
              {pathData.crumbs
                .map((c) => c.external_id ?? c.name ?? c.id.slice(0, 8))
                .join(' › ')}
            </p>
          ) : (
            <p className="text-xs text-muted-foreground">
              Unmapped — the defect&apos;s location didn&apos;t fall inside any module
              geometry on this site.
            </p>
          )}
        </div>

        {/* Status */}
        <div>
          <label
            htmlFor="defect-status"
            className="mb-1 block text-[10px] uppercase tracking-wider text-muted-foreground"
          >
            Status
          </label>
          {canWrite ? (
            <select
              id="defect-status"
              value={defect.status}
              onChange={(e) => handleStatusChange(e.target.value)}
              disabled={mutation.isPending}
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm capitalize disabled:opacity-50"
            >
              {STATUS_OPTIONS.map((s) => (
                <option key={s} value={s}>
                  {s.replace('_', ' ')}
                </option>
              ))}
            </select>
          ) : (
            <p
              id="defect-status"
              className="rounded-md border border-input bg-muted/40 px-3 py-2 text-sm capitalize"
            >
              {defect.status.replace('_', ' ')}
            </p>
          )}
        </div>

        {/* Notes */}
        <div>
          <label
            htmlFor="defect-notes"
            className="mb-1 block text-[10px] uppercase tracking-wider text-muted-foreground"
          >
            Notes
          </label>
          {canWrite ? (
            <>
              <textarea
                id="defect-notes"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Operator notes, field tech findings, vendor RMA refs…"
                rows={4}
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              />
              <div className="mt-2 flex justify-end">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={handleSaveNotes}
                  disabled={mutation.isPending || notes === (defect.notes ?? '')}
                >
                  Save notes
                </Button>
              </div>
            </>
          ) : (
            <p
              id="defect-notes"
              className="min-h-[2.5rem] whitespace-pre-wrap rounded-md border border-input bg-muted/40 px-3 py-2 text-sm text-muted-foreground"
            >
              {defect.notes?.trim() ? defect.notes : 'No notes.'}
            </p>
          )}
        </div>
      </div>

      <footer className="flex shrink-0 gap-2 border-t border-border px-4 py-3">
        <Button onClick={handleExport} variant="default" className="flex-1">
          <Download className="h-4 w-4" />
          Export work order
        </Button>
        <Button
          variant="outline"
          className="flex-1"
          onClick={() =>
            toast.info('Ticketing integration coming soon — Maximo / ServiceNow.')
          }
        >
          <MessageSquarePlus className="h-4 w-4" />
          Create ticket
        </Button>
      </footer>
    </aside>
  );
}

function KV({
  label,
  value,
  emphasis,
}: {
  label: string;
  value: React.ReactNode;
  emphasis?: boolean;
}) {
  return (
    <>
      <dt className="text-muted-foreground">{label}</dt>
      <dd className={cn('font-mono', emphasis && 'font-semibold text-foreground')}>
        {value ?? '—'}
      </dd>
    </>
  );
}

function ImageSlot({ label, url }: { label: string; url: string | null }) {
  return (
    <figure className="space-y-1">
      <div className="aspect-square overflow-hidden rounded-md border border-border bg-muted/30">
        {url ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={url} alt={label} className="h-full w-full object-cover" />
        ) : (
          <div className="flex h-full w-full items-center justify-center text-[10px] text-muted-foreground">
            no image
          </div>
        )}
      </div>
      <figcaption className="text-[10px] text-muted-foreground">{label}</figcaption>
    </figure>
  );
}
