'use client';

import { Camera, Navigation, Save, ShieldCheck, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';

import { notifyWriteResult } from '@/lib/offline-write-feedback';

import { ImageSwiper } from '@/components/field/image-swiper';
import { VoiceInputButton } from '@/components/field/voice-input';
import { Button } from '@/components/ui/button';
import { SeverityBadge } from '@/components/ui/severity-badge';
import { useDefectPhotoUploadMutation } from '@/hooks/use-defect-photo';
import {
  useAssetPathQuery,
  useDefectMutation,
  type DefectRead,
} from '@/hooks/use-site-detail';
import { cn, formatCurrency } from '@/lib/utils';
import { toPublicUrl } from '@/lib/storage-url';

interface Props {
  defect: DefectRead | null;
  siteId: string;
  onClose: () => void;
}

/** Non-modal bottom sheet for the mobile field view. The map underneath
 * stays interactive. Slides up when a defect is selected; tap the dim handle
 * or X to dismiss. */
export function FieldBottomSheet({ defect, siteId, onClose }: Props) {
  const open = defect !== null;
  const { data: pathData } = useAssetPathQuery(defect?.id ?? null);
  const mutation = useDefectMutation(siteId);
  const photoMutation = useDefectPhotoUploadMutation(defect?.id ?? '', siteId);
  const [notes, setNotes] = useState('');
  const [confirming, setConfirming] = useState(false);
  const cameraRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setNotes(defect?.notes ?? '');
    setConfirming(false);
  }, [defect?.id, defect?.notes]);

  if (!defect) return null;

  const directions = () => {
    const loc = defect.location;
    if (!loc) {
      toast.error('No GPS coordinate on this defect.');
      return;
    }
    const url = `https://www.google.com/maps/dir/?api=1&destination=${loc.lat},${loc.lng}`;
    window.open(url, '_blank', 'noopener,noreferrer');
  };

  const markInspected = () => {
    if (!confirming) {
      setConfirming(true);
      setTimeout(() => setConfirming(false), 4000);
      return;
    }
    mutation.mutate(
      { defectId: defect.id, patch: { status: 'acknowledged' } },
      {
        onSuccess: (result) => {
          notifyWriteResult(result, 'Marked as inspected');
          setConfirming(false);
        },
        onError: (e) => toast.error((e as Error).message),
      },
    );
  };

  const saveNotes = () => {
    mutation.mutate(
      { defectId: defect.id, patch: { notes } },
      {
        onSuccess: (result) => notifyWriteResult(result, 'Notes saved'),
        onError: (e) => toast.error((e as Error).message),
      },
    );
  };

  const onPhoto = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      // A queued photo is an ArrayBuffer in IndexedDB, not an upload. Saying
      // "Photo uploaded" over that is the same lie the status toasts told.
      const result = await photoMutation.mutateAsync(file);
      notifyWriteResult(result as { queuedOffline?: true }, 'Photo uploaded to defect');
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      if (cameraRef.current) cameraRef.current.value = '';
    }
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
    <div
      className={cn(
        'fixed inset-x-0 bottom-0 z-30 max-h-[78dvh] overflow-y-auto rounded-t-2xl border-t border-border bg-background shadow-2xl transition-transform duration-200 ease-out',
        open ? 'translate-y-0' : 'translate-y-full',
      )}
      role="dialog"
      aria-modal="false"
      aria-labelledby="field-sheet-title"
    >
      {/* Drag handle / close strip */}
      <div className="sticky top-0 z-10 flex items-center justify-between border-b border-border bg-background px-4 py-2">
        <div
          className="mx-auto h-1 w-12 rounded-full bg-muted-foreground/30"
          aria-hidden
        />
        <Button
          size="icon"
          variant="ghost"
          onClick={onClose}
          className="absolute right-2 top-1 h-9 w-9"
          aria-label="Close panel"
        >
          <X className="h-5 w-5" />
        </Button>
      </div>

      <div className="space-y-4 px-4 pb-6 pt-2">
        <div className="flex items-start gap-3">
          <SeverityBadge level={defect.severity} />
          <div className="min-w-0 flex-1">
            <h2 id="field-sheet-title" className="truncate text-base font-semibold">
              {defect.recommended_action ?? '(no recommended action)'}
            </h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {pathData?.crumbs.length
                ? pathData.crumbs
                    .map((c) => c.external_id ?? c.name ?? c.id.slice(0, 6))
                    .join(' › ')
                : 'Unmapped'}
            </p>
          </div>
        </div>

        <ImageSwiper slides={swiperSlides} />

        <div className="grid grid-cols-2 gap-2 text-xs">
          <div className="rounded-md bg-muted/40 p-2">
            <p className="text-[10px] uppercase tracking-wider text-muted-foreground">
              Affected modules
            </p>
            <p className="font-mono text-sm">{defect.affected_module_count}</p>
          </div>
          <div className="rounded-md bg-muted/40 p-2">
            <p className="text-[10px] uppercase tracking-wider text-muted-foreground">
              Est. annual loss
            </p>
            <p className="font-mono text-sm font-semibold">
              {formatCurrency(defect.estimated_annual_loss_usd)}
            </p>
          </div>
          <div className="rounded-md bg-muted/40 p-2">
            <p className="text-[10px] uppercase tracking-wider text-muted-foreground">
              Status
            </p>
            <p className="font-mono text-sm capitalize">
              {defect.status.replace('_', ' ')}
            </p>
          </div>
          <div className="rounded-md bg-muted/40 p-2">
            <p className="text-[10px] uppercase tracking-wider text-muted-foreground">
              Δ°C
            </p>
            <p className="font-mono text-sm">
              {defect.delta_temp_c == null ? '—' : defect.delta_temp_c.toFixed(1)}
            </p>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <Button
            size="lg"
            variant="default"
            onClick={directions}
            className="h-12"
          >
            <Navigation className="h-5 w-5" />
            Directions
          </Button>
          <Button
            size="lg"
            variant={confirming ? 'destructive' : 'outline'}
            onClick={markInspected}
            disabled={mutation.isPending || defect.status === 'acknowledged'}
            className="h-12"
          >
            <ShieldCheck className="h-5 w-5" />
            {defect.status === 'acknowledged'
              ? 'Inspected ✓'
              : confirming
                ? 'Tap again to confirm'
                : 'Mark inspected'}
          </Button>
        </div>

        <div>
          <label
            htmlFor="field-notes"
            className="mb-1 block text-[10px] uppercase tracking-wider text-muted-foreground"
          >
            Notes
          </label>
          <textarea
            id="field-notes"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="What did you see, what did you fix…"
            rows={3}
            className="w-full rounded-md border border-input bg-background px-3 py-2 text-base"
          />
          <div className="mt-2 grid grid-cols-2 gap-2">
            <VoiceInputButton
              onAppend={(t) =>
                setNotes((prev) => (prev ? `${prev} ${t}` : t))
              }
            />
            <Button
              size="lg"
              onClick={saveNotes}
              disabled={mutation.isPending || notes === (defect.notes ?? '')}
              className="h-12"
            >
              <Save className="h-5 w-5" />
              Save
            </Button>
          </div>
        </div>

        <div>
          <input
            ref={cameraRef}
            type="file"
            accept="image/*"
            capture="environment"
            onChange={onPhoto}
            className="hidden"
          />
          <Button
            size="lg"
            variant="secondary"
            onClick={() => cameraRef.current?.click()}
            disabled={photoMutation.isPending}
            className="h-12 w-full"
          >
            <Camera className="h-5 w-5" />
            {photoMutation.isPending ? 'Uploading…' : 'Take photo'}
          </Button>
        </div>
      </div>
    </div>
  );
}
