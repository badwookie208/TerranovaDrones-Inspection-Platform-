'use client';

import Link from 'next/link';
import { useParams } from 'next/navigation';
import { ArrowLeft, Download, ExternalLink, Eye, EyeOff, MapPin } from 'lucide-react';
import { toast } from 'sonner';

import { notifyWriteResult } from '@/lib/offline-write-feedback';

import { FieldAssessmentCard } from '@/components/field-assessment-card';
import { ImageSwiper } from '@/components/field/image-swiper';
import { PageShell } from '@/components/page-shell';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { NercCipBadge } from '@/components/ui/nerc-cip-badge';
import { SeverityBadge } from '@/components/ui/severity-badge';
import { canEditData, useCurrentUser } from '@/hooks/use-current-user';
import { useDefectByIdQuery } from '@/hooks/use-inspections';
import {
  useAssetPathQuery,
  useDefectMutation,
  useSetDefectVisibilityMutation,
  type DefectRead,
} from '@/hooks/use-site-detail';
import { cn, formatCurrency } from '@/lib/utils';
import { toPublicUrl } from '@/lib/storage-url';

const STATUS_OPTIONS = [
  'new',
  'acknowledged',
  'work_ordered',
  'in_progress',
  'resolved',
  'dismissed',
] as const;

export default function DefectDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { data: defect, isLoading, error } = useDefectByIdQuery(id);
  const { data: pathData } = useAssetPathQuery(id);

  if (isLoading) {
    return (
      <PageShell>
        <div className="h-12 animate-pulse rounded bg-muted" />
      </PageShell>
    );
  }
  if (error || !defect) {
    return (
      <PageShell>
        <div className="rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">
          Defect not found or couldn&apos;t be loaded.
        </div>
      </PageShell>
    );
  }

  return <DefectDetailContent defect={defect as DefectRead} pathData={pathData} />;
}

function DefectDetailContent({
  defect,
  pathData,
}: {
  defect: DefectRead;
  pathData: ReturnType<typeof useAssetPathQuery>['data'];
}) {
  const mutation = useDefectMutation(undefined);
  const { data: me } = useCurrentUser();
  const isStaff = me?.is_platform_staff ?? false;
  const isHidden = defect.visible_to_customer === false;
  const visibility = useSetDefectVisibilityMutation(defect.id);

  const handleToggleVisibility = () => {
    visibility.mutate(isHidden, {
      onSuccess: () =>
        toast.success(
          isHidden ? 'Now visible to the customer' : 'Hidden from the customer',
        ),
      onError: (e) => toast.error((e as Error).message),
    });
  };

  const handleStatusChange = (newStatus: string) => {
    mutation.mutate(
      { defectId: defect.id, patch: { status: newStatus } },
      {
        onSuccess: (result) =>
          notifyWriteResult(result, `Status → ${newStatus.replace('_', ' ')}`),
        onError: (e) => toast.error((e as Error).message),
      },
    );
  };

  const handleExport = () => {
    const rows: string[][] = [
      ['Field', 'Value'],
      ['Defect ID', defect.id],
      // A work-order CSV is the one artefact here that leaves the platform
      // entirely — downloaded, emailed, opened in Excel. If the defect carries
      // a restriction marking, the file has to carry it too; the badge on
      // screen does not travel with the export. Omitted for solar, where the
      // field is genuinely not applicable rather than merely unset.
      ...(defect.nerc_cip_classification
        ? [['NERC CIP classification', defect.nerc_cip_classification]]
        : []),
      ['Severity', String(defect.severity)],
      ['Status', defect.status],
      ['Affected modules', String(defect.affected_module_count)],
      ['Delta T (°C)', defect.delta_temp_c?.toString() ?? ''],
      ['Annual loss (USD)', defect.estimated_annual_loss_usd?.toString() ?? ''],
      ['Power loss (kW)', defect.estimated_power_loss_kw?.toString() ?? ''],
      [
        'Asset path',
        pathData?.crumbs
          .map((c) => c.external_id ?? c.name ?? c.id)
          .join(' › ') ?? '',
      ],
      ['Recommended action', defect.recommended_action ?? ''],
      ['Notes', defect.notes ?? ''],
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
  };

  const fieldPhotos: string[] = (defect.correlation_notes ?? [])
    .filter(
      (n: unknown) =>
        typeof n === 'object' && n !== null && (n as { kind?: string }).kind === 'field_photo',
    )
    .map((n) => toPublicUrl((n as { url: string }).url))
    .filter((u): u is string => u !== null);
  const swiperSlides = [
    { label: 'Thermal', url: defect.thermal_image_url },
    { label: 'Visible', url: defect.rgb_image_url },
    ...fieldPhotos.map((url, i) => ({ label: `Field ${i + 1}`, url })),
  ];

  return (
    <PageShell>
      <Button asChild variant="ghost" size="sm" className="-ml-3 -mb-3">
        <Link href="/inspections">
          <ArrowLeft className="h-4 w-4" />
          Back to inspections
        </Link>
      </Button>

      <div className="flex items-start justify-between gap-4 border-b border-border pb-6">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <SeverityBadge level={defect.severity} />
            {/* Beside severity, not tucked into the Details card: this page
                shows imagery and GPS for the asset, so a restriction marking
                that a reader has to scroll to find is not doing its job. */}
            {defect.nerc_cip_classification ? (
              <NercCipBadge value={defect.nerc_cip_classification} />
            ) : null}
            <span className="font-mono text-xs text-muted-foreground">
              {defect.id.slice(0, 8)}
            </span>
            {isStaff && isHidden && (
              <Badge variant="outline" data-testid="defect-hidden-badge">
                Hidden from customer
              </Badge>
            )}
          </div>
          <h1 className="mt-2 text-2xl font-semibold tracking-tight">
            {defect.recommended_action ?? '(no recommended action)'}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {pathData?.crumbs.length
              ? pathData.crumbs
                  .map((c) => c.external_id ?? c.name ?? c.id.slice(0, 8))
                  .join(' › ')
              : 'Unmapped — no asset hierarchy resolved'}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {isStaff && (
            <Button
              onClick={handleToggleVisibility}
              variant="outline"
              size="sm"
              disabled={visibility.isPending}
              data-testid="defect-visibility-toggle"
            >
              {isHidden ? (
                <>
                  <Eye className="h-4 w-4" />
                  Show to customer
                </>
              ) : (
                <>
                  <EyeOff className="h-4 w-4" />
                  Hide from customer
                </>
              )}
            </Button>
          )}
          <Button onClick={handleExport} variant="outline" size="sm">
            <Download className="h-4 w-4" />
            Export work order
          </Button>
          <Button asChild size="sm">
            <Link
              href={`/inspections/${defect.inspection_id}`}
              aria-label="Open the parent inspection"
            >
              Open inspection
              <ExternalLink className="h-3 w-3" />
            </Link>
          </Button>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <ImageSwiper slides={swiperSlides} />
        </div>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Details</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <dl className="grid grid-cols-2 gap-x-3 gap-y-2">
              <dt className="text-muted-foreground">Severity</dt>
              <dd>{defect.severity} / 5</dd>
              <dt className="text-muted-foreground">Affected modules</dt>
              <dd>{defect.affected_module_count}</dd>
              <dt className="text-muted-foreground">Δ°C</dt>
              <dd>
                {defect.delta_temp_c == null
                  ? '—'
                  : defect.delta_temp_c.toFixed(1)}
              </dd>
              <dt className="text-muted-foreground">Confidence</dt>
              <dd>
                {defect.confidence == null
                  ? '—'
                  : `${Math.round(defect.confidence * 100)}%`}
              </dd>
              <dt className="text-muted-foreground">Est. power loss</dt>
              <dd>
                {defect.estimated_power_loss_kw == null
                  ? '—'
                  : `${defect.estimated_power_loss_kw.toFixed(2)} kW`}
              </dd>
              <dt className="text-muted-foreground">Est. annual loss</dt>
              <dd className={cn('font-mono font-semibold')}>
                {formatCurrency(defect.estimated_annual_loss_usd)}
              </dd>
              <dt className="text-muted-foreground">GPS</dt>
              <dd className="font-mono text-xs">
                {defect.location ? (
                  <a
                    href={`https://www.google.com/maps?q=${defect.location.lat},${defect.location.lng}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 hover:underline"
                  >
                    <MapPin className="h-3 w-3" />
                    {defect.location.lat.toFixed(5)},{' '}
                    {defect.location.lng.toFixed(5)}
                  </a>
                ) : (
                  '—'
                )}
              </dd>
            </dl>

            <div className="pt-2">
              <label
                htmlFor="defect-status"
                className="mb-1 block text-[10px] uppercase tracking-wider text-muted-foreground"
              >
                Status
              </label>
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
            </div>
          </CardContent>
        </Card>
      </div>

      <FieldAssessmentCard defect={defect} canDecide={canEditData(me)} />

      {defect.notes ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Notes</CardTitle>
          </CardHeader>
          <CardContent className="text-sm whitespace-pre-line">
            {defect.notes}
          </CardContent>
        </Card>
      ) : null}
    </PageShell>
  );
}
