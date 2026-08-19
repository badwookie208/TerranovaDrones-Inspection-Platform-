'use client';

import { useState } from 'react';
import { Layers, Lasso, MousePointer2 } from 'lucide-react';

import {
  BASE_LAYER_LABELS,
  LayerToggles,
  type BaseLayer,
} from '@/components/site-detail/layer-toggles';
import {
  ProductionOverlayToggle,
  type OverlaySummaryRow,
} from '@/components/site-detail/production-overlay-toggle';
import { SeverityLegend } from '@/components/site-detail/severity-legend';
import { Button } from '@/components/ui/button';
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetTitle,
} from '@/components/ui/sheet';
import { cn } from '@/lib/utils';

interface Props {
  baseLayer: BaseLayer;
  onBaseLayerChange: (layer: BaseLayer) => void;
  thermalAvailable: boolean;
  rgbAvailable: boolean;
  productionOverlayOn: boolean;
  onProductionOverlayToggle: () => void;
  overlaySummary: OverlaySummaryRow[] | null;
  hasScada: boolean;
  selectionMode: 'pan' | 'lasso';
  onSelectionModeChange: (mode: 'pan' | 'lasso') => void;
}

/**
 * The map control chrome below the `lg` breakpoint.
 *
 * 🔴 WHAT THIS REPLACES: four stacked translucent panels — base layer, severity
 * legend, production overlay, pan/lasso — pinned to the top-right of the map.
 * On a 390x844 phone the map pane is roughly 390x420, and those four panels
 * covered ~280px of its height down a ~130px-wide strip. Two thirds of the
 * imagery was hidden by the controls for looking at the imagery.
 *
 * Instead: ONE 44px pill, and everything else behind it in a bottom sheet.
 *
 * 🔑 The pill still REPORTS the state it hides — it names the active base layer
 * and carries a dot while the production overlay is on. Progressive disclosure
 * that hides the control AND its state is how "why is the map orange?" becomes
 * unanswerable; the user would have to open the sheet to find out what they are
 * already looking at.
 *
 * Bottom sheet rather than a dropdown anchored to the pill: the pill sits in the
 * upper-right of the map pane, the least thumb-reachable corner of a tall phone,
 * and a dropdown would open INTO the map. The sheet's rows also have room to be
 * 44px without the cramped 11px type the panels used.
 *
 * Above `lg` this renders nothing at all — the desktop column is untouched.
 */
export function MapControlsSheet({
  baseLayer,
  onBaseLayerChange,
  thermalAvailable,
  rgbAvailable,
  productionOverlayOn,
  onProductionOverlayToggle,
  overlaySummary,
  hasScada,
  selectionMode,
  onSelectionModeChange,
}: Props) {
  const [open, setOpen] = useState(false);

  const chooseMode = (mode: 'pan' | 'lasso') => {
    onSelectionModeChange(mode);
    // Lasso is a DRAG on the map. Leaving the sheet up would put a modal
    // overlay between the user and the surface they were just told to drag on,
    // so picking a tool dismisses the sheet.
    setOpen(false);
  };

  return (
    <div
      className="pointer-events-auto flex items-center gap-2 lg:hidden"
      data-testid="map-controls-mobile"
    >
      {/* Lasso disables panning, so while it is armed the map reads as frozen.
          Desktop never needs this because its Pan/Lasso pair is always on
          screen; here the pair lives inside the sheet, so the way OUT of the
          modal tool has to stay outside it. */}
      {selectionMode === 'lasso' ? (
        <button
          onClick={() => onSelectionModeChange('pan')}
          className="flex min-h-11 items-center gap-2 rounded-md border border-primary bg-primary px-3 text-xs font-medium text-primary-foreground shadow-sm"
        >
          <Lasso className="h-4 w-4" />
          Exit lasso
        </button>
      ) : null}

      <button
        onClick={() => setOpen(true)}
        data-testid="map-options-trigger"
        aria-label={`Map options — ${BASE_LAYER_LABELS[baseLayer]} base layer, production overlay ${
          productionOverlayOn ? 'on' : 'off'
        }`}
        className="flex min-h-11 items-center gap-2 rounded-md border border-border/60 bg-background/80 px-3 backdrop-blur shadow-sm"
      >
        <Layers className="h-4 w-4 shrink-0" />
        <span className="text-xs font-medium">{BASE_LAYER_LABELS[baseLayer]}</span>
        {productionOverlayOn ? (
          <span
            className="h-1.5 w-1.5 shrink-0 rounded-full bg-primary"
            aria-hidden
          />
        ) : null}
      </button>

      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent
          side="bottom"
          data-testid="map-options-sheet"
          // The primitive's built-in close affordance is a 16px glyph. Rather
          // than resize it globally — it is shared with four other sheets, all
          // of which have desktop callers — give it a 44px hit box here only.
          className="max-h-[85vh] overflow-y-auto rounded-t-lg p-4 [&>button]:flex [&>button]:h-11 [&>button]:w-11 [&>button]:items-center [&>button]:justify-center"
        >
          <SheetTitle className="text-base">Map options</SheetTitle>

          <div className="mt-4 space-y-5">
            <Section label="Base layer">
              <LayerToggles
                variant="plain"
                active={baseLayer}
                thermalAvailable={thermalAvailable}
                rgbAvailable={rgbAvailable}
                onChange={onBaseLayerChange}
              />
            </Section>

            <Section label="Overlays">
              <ProductionOverlayToggle
                variant="plain"
                on={productionOverlayOn}
                onToggle={onProductionOverlayToggle}
                summary={overlaySummary}
                hasScada={hasScada}
              />
            </Section>

            <Section label="Selection tool">
              <div className="grid grid-cols-2 gap-2">
                <ModeButton
                  active={selectionMode === 'pan'}
                  onClick={() => chooseMode('pan')}
                >
                  <MousePointer2 className="h-4 w-4" />
                  Pan
                </ModeButton>
                <ModeButton
                  active={selectionMode === 'lasso'}
                  onClick={() => chooseMode('lasso')}
                >
                  <Lasso className="h-4 w-4" />
                  Lasso
                </ModeButton>
              </div>
              <p className="mt-2 text-[11px] text-muted-foreground">
                Lasso: drag a loop on the map to select every defect inside it.
              </p>
            </Section>

            {/* Last, and deliberately so. Nothing below this line changes the
                map — it is the only part of the old control column that was
                reference material rather than a control, which is why it had no
                business permanently covering the imagery. */}
            <Section label="Severity">
              <SeverityLegend variant="plain" />
            </Section>
          </div>

          <SheetClose asChild>
            <Button variant="outline" className="mt-6 h-11 w-full">
              Done
            </Button>
          </SheetClose>
        </SheetContent>
      </Sheet>
    </div>
  );
}

function Section({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <section>
      <h3 className="mb-2 text-[10px] uppercase tracking-wider text-muted-foreground">
        {label}
      </h3>
      {children}
    </section>
  );
}

function ModeButton({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        'flex min-h-11 items-center justify-center gap-2 rounded-md border px-3 text-sm font-medium transition-colors',
        active
          ? 'border-primary bg-primary text-primary-foreground'
          : 'border-border text-foreground',
      )}
    >
      {children}
    </button>
  );
}
