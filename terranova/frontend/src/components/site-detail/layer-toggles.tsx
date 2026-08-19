'use client';

import { Layers } from 'lucide-react';

import { cn } from '@/lib/utils';

export type BaseLayer = 'satellite' | 'thermal' | 'rgb';

export const BASE_LAYER_LABELS: Record<BaseLayer, string> = {
  satellite: 'Satellite',
  thermal: 'Thermal',
  rgb: 'RGB',
};

/** Kept as the original private name so the panel variant reads unchanged. */
const LABELS = BASE_LAYER_LABELS;

interface Props {
  active: BaseLayer;
  thermalAvailable: boolean;
  rgbAvailable: boolean;
  onChange: (layer: BaseLayer) => void;
  /**
   * `panel` — the floating map-overlay box used at `lg` and above. Unchanged.
   * `plain` — no box chrome, 44px targets, laid out three-up for the mobile
   * options sheet, where the surrounding sheet already supplies the surface.
   *
   * The two variants share ONE option list on purpose: which layers exist and
   * which are unavailable is the sort of fact that drifts the moment it is
   * written down twice.
   */
  variant?: 'panel' | 'plain';
}

export function LayerToggles({
  active,
  thermalAvailable,
  rgbAvailable,
  onChange,
  variant = 'panel',
}: Props) {
  const opts: Array<{ key: BaseLayer; disabled: boolean }> = [
    { key: 'satellite', disabled: false },
    { key: 'thermal', disabled: !thermalAvailable },
    { key: 'rgb', disabled: !rgbAvailable },
  ];

  if (variant === 'plain') {
    const unavailable = opts.filter((o) => o.disabled).map((o) => LABELS[o.key]);
    return (
      <div>
        <div className="grid grid-cols-3 gap-2">
          {opts.map(({ key, disabled }) => (
            <button
              key={key}
              disabled={disabled}
              onClick={() => onChange(key)}
              className={cn(
                'flex min-h-11 items-center justify-center rounded-md border px-3 text-sm font-medium transition-colors',
                active === key
                  ? 'border-primary bg-primary text-primary-foreground'
                  : 'border-border text-foreground',
                disabled && 'cursor-not-allowed opacity-40',
              )}
              aria-pressed={active === key}
            >
              {LABELS[key]}
            </button>
          ))}
        </div>
        {/* On touch there is no hover, so the `title` the panel variant relies
            on to explain a greyed-out layer can never be read. State it. */}
        {unavailable.length > 0 ? (
          <p className="mt-2 text-[11px] text-muted-foreground">
            {unavailable.join(' and ')} {unavailable.length > 1 ? 'are' : 'is'}{' '}
            unavailable — this site has no processed orthomosaic for{' '}
            {unavailable.length > 1 ? 'those layers' : 'that layer'} yet.
          </p>
        ) : null}
      </div>
    );
  }

  return (
    <div className="rounded-md border border-border/60 bg-background/80 p-2 backdrop-blur shadow-sm">
      <div className="mb-1 flex items-center gap-1 text-[10px] uppercase tracking-wider text-muted-foreground">
        <Layers className="h-3 w-3" />
        Base layer
      </div>
      <div className="flex flex-col gap-1">
        {opts.map(({ key, disabled }) => (
          <button
            key={key}
            disabled={disabled}
            onClick={() => onChange(key)}
            className={cn(
              'rounded px-2 py-1 text-left text-xs',
              active === key && 'bg-primary text-primary-foreground',
              active !== key && !disabled && 'hover:bg-muted',
              disabled && 'cursor-not-allowed opacity-40',
            )}
            title={
              disabled
                ? 'No orthomosaic available for this inspection'
                : undefined
            }
          >
            {LABELS[key]}
          </button>
        ))}
      </div>
    </div>
  );
}
