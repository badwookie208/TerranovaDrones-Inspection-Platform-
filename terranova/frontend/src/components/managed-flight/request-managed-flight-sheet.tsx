'use client';

import { useEffect, useState } from 'react';
import { toast } from 'sonner';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import { Textarea } from '@/components/ui/textarea';
import {
  credentialLabel,
  useAvailablePilotsQuery,
  useManagedFlightRequestMutation,
} from '@/hooks/use-pilots';

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  inspectionId: string;
  site: {
    centroid: { lat: number; lng: number } | null;
    vertical: string;
  } | null;
}

/**
 * Pilot-picker for requesting a platform pilot (managed flight) on an
 * inspection. Lists pilots whose service radius reaches the site (nearest
 * first) and posts a dispatch request for the chosen one. Admin-only — the
 * caller gates the trigger on `role === 'admin'`.
 */
export function RequestManagedFlightSheet({
  open,
  onOpenChange,
  inspectionId,
  site,
}: Props) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [notes, setNotes] = useState('');

  const centroid = site?.centroid ?? null;
  const acceptsSubstation = site?.vertical === 'substation';
  const {
    data: pilots = [],
    isLoading,
    isError,
  } = useAvailablePilotsQuery(centroid, acceptsSubstation, open);
  const mutation = useManagedFlightRequestMutation(inspectionId);

  // Reset selection each time the sheet reopens.
  useEffect(() => {
    if (open) {
      setSelectedId(null);
      setNotes('');
    }
  }, [open]);

  const handleSubmit = () => {
    if (!selectedId) return;
    mutation.mutate(
      { pilot_id: selectedId, notes: notes.trim() || undefined },
      {
        onSuccess: () => {
          toast.success('Managed-flight request sent — the pilot has been notified.');
          onOpenChange(false);
        },
        onError: (e) => {
          toast.error(`Request failed: ${(e as Error).message}`);
        },
      },
    );
  };

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" data-testid="request-managed-flight-sheet">
        <SheetHeader>
          <SheetTitle>Request a managed flight</SheetTitle>
          <SheetDescription>
            Pick a platform pilot to fly this inspection. Pilots are shown
            nearest first; the one you choose is notified by email.
          </SheetDescription>
        </SheetHeader>

        <div className="mt-6 space-y-4">
          {!centroid ? (
            <p
              className="text-sm text-muted-foreground"
              data-testid="request-flight-no-centroid"
            >
              This site has no location set. Add a centroid on the site page so
              we can find pilots who serve the area.
            </p>
          ) : isLoading ? (
            <p className="text-sm text-muted-foreground">
              Finding pilots near this site…
            </p>
          ) : isError ? (
            <p className="text-sm text-destructive">
              Couldn’t load available pilots. Try again.
            </p>
          ) : pilots.length === 0 ? (
            <p
              className="text-sm text-muted-foreground"
              data-testid="request-flight-empty"
            >
              No pilots currently serve this area. Our network is expanding —
              check back soon.
            </p>
          ) : (
            <ul className="divide-y divide-border/60 rounded-md border">
              {pilots.map((pilot) => {
                const selected = pilot.id === selectedId;
                return (
                  <li key={pilot.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedId(pilot.id)}
                      aria-pressed={selected}
                      data-testid={`pilot-option-${pilot.id}`}
                      className={`flex w-full items-start justify-between gap-3 px-4 py-3 text-left hover:bg-muted/30 ${
                        selected ? 'bg-muted/50' : ''
                      }`}
                    >
                      <div className="space-y-1">
                        <div className="font-medium">{pilot.name}</div>
                        <div className="text-xs text-muted-foreground">
                          {credentialLabel(pilot.credential_level)}
                        </div>
                        {pilot.accepts_substation ? (
                          <Badge variant="secondary">Substation-cleared</Badge>
                        ) : null}
                      </div>
                      <div className="whitespace-nowrap text-sm text-muted-foreground">
                        {Math.round(pilot.distance_km)} km away
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}

          {pilots.length > 0 && centroid ? (
            <Textarea
              placeholder="Notes for the pilot (optional) — access, timing, site contact…"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              data-testid="request-flight-notes"
              rows={3}
            />
          ) : null}

          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="ghost"
              onClick={() => onOpenChange(false)}
              disabled={mutation.isPending}
            >
              Cancel
            </Button>
            <Button
              type="button"
              onClick={handleSubmit}
              disabled={!selectedId || mutation.isPending}
              data-testid="request-flight-submit"
            >
              {mutation.isPending ? 'Sending…' : 'Send request'}
            </Button>
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}
